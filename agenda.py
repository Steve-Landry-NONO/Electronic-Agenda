"""Electronic Agenda: small, dependency-free single-user web application."""
from __future__ import annotations

import argparse
import hashlib
import hmac
import json
import logging
import os
import re
import secrets
import sqlite3
import time
from datetime import datetime, timedelta
from email.message import EmailMessage
from http.cookies import SimpleCookie
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from smtplib import SMTP
import ssl
from threading import Lock
from contextlib import contextmanager, closing
from urllib.parse import urlsplit
from zoneinfo import ZoneInfo

ROOT = Path(__file__).resolve().parent
DB_PATH = Path(os.environ.get('AGENDA_DB', str(ROOT / 'data' / 'agenda.sqlite3')))
TZ = ZoneInfo(os.environ.get('AGENDA_TIMEZONE', 'Europe/Paris'))
SECRET = os.environ.get('AGENDA_SECRET_KEY', '')
PASSWORD = os.environ.get('AGENDA_PASSWORD', '')
SESSION_AGE = 7 * 86400
LOG = logging.getLogger('electronic_agenda')
LOGIN_ATTEMPTS: dict[str, list[float]] = {}
LOGIN_LOCK = Lock()


def connect(path: Path | None = None):
    p = Path(path or DB_PATH)
    p.parent.mkdir(parents=True, exist_ok=True)
    db = sqlite3.connect(p, timeout=15)
    db.row_factory = sqlite3.Row
    db.execute('PRAGMA busy_timeout = 15000')
    db.execute('PRAGMA foreign_keys = ON')
    return db


@contextmanager
def db_session(path: Path | None = None):
    with closing(connect(path)) as db:
        with db:
            yield db


def init_db(path: Path | None = None):
    with db_session(path) as db:
        db.executescript('''
            CREATE TABLE IF NOT EXISTS appointments (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                starts_at TEXT NOT NULL, description TEXT NOT NULL,
                created_at TEXT NOT NULL DEFAULT (datetime('now'))
            );
            CREATE TABLE IF NOT EXISTS birthdays (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                month_day TEXT NOT NULL, name TEXT NOT NULL,
                created_at TEXT NOT NULL DEFAULT (datetime('now'))
            );
            CREATE TABLE IF NOT EXISTS notes (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                title TEXT NOT NULL, content TEXT NOT NULL,
                created_at TEXT NOT NULL DEFAULT (datetime('now'))
            );
            CREATE TABLE IF NOT EXISTS deliveries (
                reminder_key TEXT NOT NULL, channel TEXT NOT NULL,
                delivered_at TEXT NOT NULL DEFAULT (datetime('now')),
                PRIMARY KEY (reminder_key, channel)
            );
        ''')


def rows(db, table: str):
    order = {'appointments': 'starts_at, id', 'birthdays': 'month_day, id',
             'notes': 'created_at DESC, id DESC'}[table]
    return [dict(row) for row in db.execute(f'SELECT * FROM {table} ORDER BY {order}')]


def text_field(payload: dict, key: str) -> str:
    value = payload.get(key, '')
    if not isinstance(value, str):
        raise ValueError(f'Le champ {key} doit être du texte.')
    return value


def validate(table: str, payload: dict):
    if not isinstance(payload, dict):
        raise ValueError('Les données doivent être un objet JSON.')
    if table == 'appointments':
        starts = text_field(payload, 'starts_at')
        try:
            datetime.strptime(starts, '%Y-%m-%dT%H:%M')
        except ValueError as exc:
            raise ValueError('Date attendue : AAAA-MM-JJTHH:MM.') from exc
        if len(starts) != 16:
            raise ValueError('La date contient des caractères inattendus.')
        description = text_field(payload, 'description').strip()
        if not 1 <= len(description) <= 300:
            raise ValueError('La description doit contenir 1 à 300 caractères.')
        return {'starts_at': starts, 'description': description}
    if table == 'birthdays':
        day = text_field(payload, 'month_day')
        if not re.fullmatch(r'\d{2}-\d{2}', day):
            raise ValueError('Anniversaire attendu : MM-JJ.')
        try:
            datetime.strptime('2000-' + day, '%Y-%m-%d')
        except ValueError as exc:
            raise ValueError('Date anniversaire invalide.') from exc
        name = text_field(payload, 'name').strip()
        if not 1 <= len(name) <= 120:
            raise ValueError('Le nom doit contenir 1 à 120 caractères.')
        return {'month_day': day, 'name': name}
    if table == 'notes':
        title = text_field(payload, 'title').strip()
        content = text_field(payload, 'content').strip()
        if not 1 <= len(title) <= 150 or not 1 <= len(content) <= 10000:
            raise ValueError('Titre (1-150) et contenu (1-10000) obligatoires.')
        return {'title': title, 'content': content}
    raise ValueError('Type de ressource inconnu.')


def save_item(db, table: str, payload: dict, item_id: int | None = None):
    fields = validate(table, payload)
    cols = list(fields)
    if item_id is None:
        q = ','.join('?' for _ in cols)
        cur = db.execute(f"INSERT INTO {table} ({','.join(cols)}) VALUES ({q})", list(fields.values()))
        item_id = cur.lastrowid
    else:
        old = db.execute(f'SELECT * FROM {table} WHERE id=?', (item_id,)).fetchone()
        if old is None:
            raise LookupError('Élément introuvable.')
        pairs = ','.join(f'{col}=?' for col in cols)
        cur = db.execute(f'UPDATE {table} SET {pairs} WHERE id=?', [*fields.values(), item_id])
        if not cur.rowcount:
            raise LookupError('Élément introuvable.')
        date_key = {'appointments': 'starts_at', 'birthdays': 'month_day'}.get(table)
        if date_key and old[date_key] != fields[date_key]:
            reset_deliveries(db, table, item_id)
    return dict(db.execute(f'SELECT * FROM {table} WHERE id=?', (item_id,)).fetchone())


def reset_deliveries(db, table: str, item_id: int):
    if table != 'notes':
        prefix = 'appointment' if table == 'appointments' else 'birthday'
        db.execute('DELETE FROM deliveries WHERE reminder_key LIKE ?', (f'{prefix}:{item_id}:%',))


def delete_item(db, table: str, item_id: int):
    cur = db.execute(f'DELETE FROM {table} WHERE id=?', (item_id,))
    if not cur.rowcount:
        raise LookupError('Élément introuvable.')
    reset_deliveries(db, table, item_id)


def birthday_date(year: int, month_day: str):
    month, day = map(int, month_day.split('-'))
    # February 29 is celebrated on March 1 in non-leap years.
    if (month, day) == (2, 29):
        try:
            return datetime(year, 2, 29, 9, tzinfo=TZ)
        except ValueError:
            return datetime(year, 3, 1, 9, tzinfo=TZ)
    return datetime(year, month, day, 9, tzinfo=TZ)


def due_reminders(db, now: datetime | None = None):
    now = (now or datetime.now(TZ)).astimezone(TZ)
    due = []
    for row in db.execute('SELECT * FROM appointments'):
        at = datetime.strptime(row['starts_at'], '%Y-%m-%dT%H:%M').replace(tzinfo=TZ)
        delta = at.timestamp() - now.timestamp()
        if 3600 < delta <= 86400:
            offset = '24h'
        elif 0 <= delta <= 3600:
            offset = '1h'
        else:
            continue
        due.append({'key': f"appointment:{row['id']}:{offset}", 'title': 'Rappel de rendez-vous',
                    'message': f"{row['description']} · {at.strftime('%d/%m/%Y à %H:%M')} ({offset} avant)"})
    for row in db.execute('SELECT * FROM birthdays'):
        for year in (now.year, now.year + 1):
            at = birthday_date(year, row['month_day'])
            if now.date() == (at - timedelta(days=7)).date() and now.hour >= 9:
                offset = '7d'
            elif now.date() == at.date() and now.hour >= 9:
                offset = 'today'
            else:
                continue
            message = (f"L'anniversaire de {row['name']} est aujourd'hui !" if offset == 'today'
                       else f"L'anniversaire de {row['name']} est dans 7 jours.")
            due.append({'key': f"birthday:{row['id']}:{year}:{offset}",
                        'title': 'Rappel anniversaire', 'message': message})
            break
    return due


def delivered(db, key: str, channel: str):
    return db.execute('SELECT 1 FROM deliveries WHERE reminder_key=? AND channel=?',
                      (key, channel)).fetchone() is not None


def mark_delivered(db, key: str, channel: str):
    db.execute('INSERT OR IGNORE INTO deliveries(reminder_key,channel) VALUES (?,?)',
               (key, channel))


def send_email(reminder: dict):
    host = os.environ.get('SMTP_HOST', '')
    sender = os.environ.get('SMTP_FROM', '')
    password = os.environ.get('SMTP_PASSWORD', '')
    dest = os.environ.get('SMTP_TO', '')
    if not all((host, sender, password, dest)):
        return False
    msg = EmailMessage()
    msg['From'] = sender
    msg['To'] = dest
    msg['Subject'] = reminder['title']
    msg.set_content(reminder['message'])
    port = int(os.environ.get('SMTP_PORT', '587'))
    with SMTP(host, port, timeout=15) as smtp:
        smtp.starttls(context=ssl.create_default_context())
        smtp.login(sender, password)
        smtp.send_message(msg)
    return True


def email_once(db, now=None):
    sent = 0
    for reminder in due_reminders(db, now):
        if delivered(db, reminder['key'], 'email'):
            continue
        try:
            if send_email(reminder):
                mark_delivered(db, reminder['key'], 'email')
                db.commit()
                sent += 1
        except Exception:
            LOG.exception('Échec envoi email pour %s', reminder['key'])
    return sent


def sign_session(secret: str, timestamp: int | None = None):
    timestamp = timestamp or int(time.time())
    payload = f'{secrets.token_urlsafe(24)}.{timestamp}'
    signature = hmac.new(secret.encode(), payload.encode(), hashlib.sha256).hexdigest()
    return f'{payload}.{signature}'


def verify_session(secret: str, token: str):
    try:
        nonce, ts, sig = token.split('.')
        timestamp = int(ts)
        payload = f'{nonce}.{ts}'
        expected = hmac.new(secret.encode(), payload.encode(), hashlib.sha256).hexdigest()
        return bool(nonce) and 0 <= time.time() - timestamp <= SESSION_AGE and hmac.compare_digest(sig, expected)
    except (ValueError, TypeError):
        return False


def csrf_token(secret: str, session: str):
    return hmac.new(secret.encode(), ('csrf:' + session).encode(), hashlib.sha256).hexdigest()


class Handler(BaseHTTPRequestHandler):
    server_version = 'ElectronicAgenda/2'

    def send_json(self, status: int, payload: dict | list, cookie: str | None = None):
        data = json.dumps(payload, ensure_ascii=False).encode('utf-8')
        self.send_response(status)
        self.send_header('Content-Type', 'application/json; charset=utf-8')
        self.send_header('Content-Length', str(len(data)))
        self.send_header('Cache-Control', 'no-store')
        self.send_header('X-Content-Type-Options', 'nosniff')
        self.send_header('X-Frame-Options', 'DENY')
        self.send_header('Content-Security-Policy', "default-src 'self'; script-src 'self'; style-src 'self'; connect-src 'self'; img-src 'self' data:; object-src 'none'; base-uri 'none'")
        if cookie is not None:
            self.send_header('Set-Cookie', cookie)
        self.end_headers()
        self.wfile.write(data)

    def static_file(self, name):
        path = ROOT / 'web' / name
        if name not in {'index.html', 'app.js', 'style.css', 'favicon.svg'} or not path.is_file():
            self.send_error(404)
            return
        mimetype = {'index.html':'text/html', 'app.js':'text/javascript',
                    'style.css':'text/css', 'favicon.svg':'image/svg+xml'}[name]
        data = path.read_bytes()
        self.send_response(200)
        self.send_header('Content-Type', mimetype + '; charset=utf-8')
        self.send_header('Content-Length', str(len(data)))
        self.send_header('X-Content-Type-Options', 'nosniff')
        self.send_header('X-Frame-Options', 'DENY')
        self.send_header('Content-Security-Policy', "default-src 'self'; script-src 'self'; style-src 'self'; connect-src 'self'; img-src 'self' data:; object-src 'none'; base-uri 'none'")
        self.end_headers()
        self.wfile.write(data)

    def session(self):
        cookie = SimpleCookie()
        try:
            cookie.load(self.headers.get('Cookie', ''))
            token = cookie.get('agenda_session')
            if token and verify_session(SECRET, token.value):
                return token.value
        except Exception:
            pass
        return None

    def body_json(self):
        length = int(self.headers.get('Content-Length', 0))
        if length > 50000 or length < 1:
            raise ValueError('Corps de requête invalide ou trop volumineux.')
        value = json.loads(self.rfile.read(length))
        if not isinstance(value, dict):
            raise ValueError('La requête doit contenir un objet JSON.')
        return value

    def authenticated(self, mutate=False):
        session = self.session()
        if not session:
            self.send_json(401, {'error': 'Connexion requise.'})
            return False
        if mutate and not hmac.compare_digest(self.headers.get('X-CSRF-Token', '').encode('utf-8'), csrf_token(SECRET, session).encode('utf-8')):
            self.send_json(403, {'error': 'Jeton de sécurité invalide.'})
            return False
        return True

    def secure_cookie(self, token: str, max_age: int):
        secure = '; Secure' if os.environ.get('AGENDA_SECURE_COOKIE') == '1' else ''
        return f'agenda_session={token}; HttpOnly; SameSite=Lax; Path=/; Max-Age={max_age}{secure}'

    def do_GET(self):
        path = urlsplit(self.path).path
        if path in ('/', '/app.js', '/style.css', '/favicon.svg'):
            self.static_file('index.html' if path == '/' else path[1:])
            return
        if path == '/api/health':
            self.send_json(200, {'status': 'ok'})
            return
        if path == '/api/session':
            token = self.session()
            self.send_json(200, {'authenticated': bool(token), 'csrf': csrf_token(SECRET, token) if token else None})
            return
        if not self.authenticated():
            return
        if path == '/api/data':
            with db_session() as db:
                self.send_json(200, {table: rows(db, table) for table in ('appointments', 'birthdays', 'notes')})
            return
        if path == '/api/reminders':
            with db_session() as db:
                items = [r for r in due_reminders(db) if not delivered(db, r['key'], 'browser')]
            self.send_json(200, {'items': items})
            return
        self.send_json(404, {'error': 'Page introuvable.'})

    def do_POST(self):
        path = urlsplit(self.path).path
        if path == '/api/login':
            try:
                payload = self.body_json()
                candidate = payload.get('password', '')
                ip = self.client_address[0]
                with LOGIN_LOCK:
                    attempts = [t for t in LOGIN_ATTEMPTS.get(ip, []) if time.time() - t < 600]
                    LOGIN_ATTEMPTS[ip] = attempts
                    if len(attempts) >= 10:
                        self.send_json(429, {'error': 'Trop de tentatives. Réessayez plus tard.'})
                        return
                    if not isinstance(candidate, str) or not hmac.compare_digest(candidate.encode('utf-8'), PASSWORD.encode('utf-8')):
                        attempts.append(time.time())
                        self.send_json(401, {'error': 'Mot de passe incorrect.'})
                        return
                    LOGIN_ATTEMPTS.pop(ip, None)
                token = sign_session(SECRET)
                self.send_json(200, {'authenticated': True, 'csrf': csrf_token(SECRET, token)}, self.secure_cookie(token, SESSION_AGE))
            except (ValueError, TypeError, json.JSONDecodeError) as err:
                self.send_json(400, {'error': str(err)})
            return
        if not self.authenticated(mutate=True):
            return
        if path == '/api/logout':
            self.send_json(200, {'ok': True}, self.secure_cookie('', 0))
            return
        try:
            payload = self.body_json()
            if path == '/api/reminders/ack':
                requested = payload.get('keys', [])
                if not isinstance(requested, list) or len(requested) > 100:
                    raise ValueError('Liste de rappels invalide.')
                with db_session() as db:
                    valid = {r['key'] for r in due_reminders(db)}
                    for key in requested:
                        if isinstance(key, str) and key in valid:
                            mark_delivered(db, key, 'browser')
                self.send_json(200, {'ok': True})
                return
            table = path.removeprefix('/api/')
            if table not in ('appointments', 'birthdays', 'notes'):
                self.send_json(404, {'error': 'Ressource inconnue.'})
                return
            with db_session() as db:
                item = save_item(db, table, payload)
            self.send_json(201, item)
        except (ValueError, TypeError, json.JSONDecodeError) as err:
            self.send_json(400, {'error': str(err)})

    def do_PATCH(self):
        self.item_write('PATCH')

    def do_DELETE(self):
        self.item_write('DELETE')

    def item_write(self, method):
        if not self.authenticated(mutate=True):
            return
        match = re.fullmatch(r'/api/(appointments|birthdays|notes)/(\d+)', urlsplit(self.path).path)
        if not match:
            self.send_json(404, {'error': 'Ressource inconnue.'})
            return
        table, item_id = match.group(1), int(match.group(2))
        try:
            with db_session() as db:
                if method == 'DELETE':
                    delete_item(db, table, item_id)
                    result = {'ok': True}
                else:
                    result = save_item(db, table, self.body_json(), item_id)
            self.send_json(200, result)
        except LookupError as err:
            self.send_json(404, {'error': str(err)})
        except (ValueError, TypeError, json.JSONDecodeError) as err:
            self.send_json(400, {'error': str(err)})


def main():
    parser = argparse.ArgumentParser(description='Electronic Agenda · application web personnelle')
    parser.add_argument('mode', nargs='?', choices=['serve', 'worker', 'check'], default='serve')
    parser.add_argument('--host', default='127.0.0.1')
    parser.add_argument('--port', type=int, default=int(os.environ.get('PORT', '8000')))
    args = parser.parse_args()
    logging.basicConfig(level=logging.INFO, format='%(asctime)s %(levelname)s %(message)s')
    if args.mode == 'serve':
        if len(SECRET) < 32 or len(PASSWORD) < 12:
            parser.error('Définir AGENDA_SECRET_KEY (32+ caractères) et AGENDA_PASSWORD (12+ caractères).')
    init_db()
    if args.mode == 'check':
        with db_session() as db:
            print(f'Emails envoyés : {email_once(db)}')
    elif args.mode == 'worker':
        LOG.info('Worker emails démarré, vérification toutes les 60 secondes.')
        while True:
            with db_session() as db:
                email_once(db)
            time.sleep(60)
    else:
        server = ThreadingHTTPServer((args.host, args.port), Handler)
        LOG.info('Agenda ouvert sur http://%s:%s', args.host, args.port)
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            pass
        finally:
            server.server_close()


if __name__ == '__main__':
    main()
