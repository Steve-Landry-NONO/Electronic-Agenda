"""Optional end-to-end test: pip install playwright; playwright install chromium."""
import os
import tempfile
import threading
from datetime import datetime, timedelta
from http.server import ThreadingHTTPServer
from pathlib import Path

from playwright.sync_api import sync_playwright, expect
import agenda


def run():
    with tempfile.TemporaryDirectory() as tmp:
        agenda.DB_PATH = Path(tmp) / 'agenda.sqlite3'
        agenda.SECRET = 'test-secret-' * 5
        agenda.PASSWORD = 'test-password-123'
        agenda.init_db()
        server = ThreadingHTTPServer(('127.0.0.1', 0), agenda.Handler)
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            with sync_playwright() as p:
                browser = p.chromium.launch(executable_path=os.environ.get('CHROMIUM_PATH') or None,
                                            args=['--no-sandbox'])
                page = browser.new_page(viewport={'width': 1366, 'height': 900}, timezone_id='Europe/Paris')
                errors = []
                page.on('pageerror', lambda error: errors.append(str(error)))
                page.goto(f'http://127.0.0.1:{server.server_port}/')
                page.locator('#login-password').fill(agenda.PASSWORD)
                page.locator('#login-form button[type=submit]').click()
                expect(page.locator('#app-shell')).to_be_visible()
                future = datetime.now(agenda.TZ) + timedelta(minutes=20)
                page.locator('#add-primary').click()
                page.locator('#starts_at').fill(future.strftime('%Y-%m-%dT%H:%M'))
                page.locator('#description').fill('Rendez-vous de démonstration')
                page.get_by_role('button', name='Enregistrer').click()
                expect(page.locator('#stat-appointments')).to_have_text('1')
                expect(page.locator('#reminder-panel')).to_be_visible()
                page.locator('#reminder-panel').get_by_role('button', name='Lu').click()
                expect(page.locator('#reminder-panel')).to_be_hidden()
                page.reload()
                expect(page.locator('#stat-appointments')).to_have_text('1')
                expect(page.locator('#reminder-panel')).to_be_hidden()
                page.locator('[data-view=appointments]').click()
                page.locator('#appointment-list [data-edit]').click()
                page.locator('#description').fill('Rendez-vous modifié')
                page.get_by_role('button', name='Enregistrer').click()
                expect(page.locator('#appointment-list')).to_contain_text('Rendez-vous modifié')
                page.locator('[data-view=birthdays]').click()
                page.locator('[data-add=birthdays]').click()
                page.locator('#birth-day').fill('10')
                page.locator('#birth-month').select_option('01')
                page.locator('#name').fill('Camille')
                page.get_by_role('button', name='Enregistrer').click()
                expect(page.locator('#birthday-list')).to_contain_text('Camille')
                page.locator('[data-view=notes]').click()
                page.locator('[data-add=notes]').click()
                page.locator('#title').fill('Liste de courses')
                page.locator('#content').fill('Manioc, patates, haricots')
                page.get_by_role('button', name='Enregistrer').click()
                expect(page.locator('#notes-grid')).to_contain_text('Manioc')
                page.locator('#notes-grid [data-edit]').click()
                page.locator('#content').fill('Manioc et riz')
                page.get_by_role('button', name='Enregistrer').click()
                expect(page.locator('#notes-grid')).to_contain_text('Manioc et riz')
                page.locator('[data-view=dashboard]').click()
                page.locator('[data-month="1"]').click()
                page.locator('[data-calendar-day]').first.click()
                expect(page.locator('#editor')).to_be_visible()
                page.locator('#cancel-editor').click()
                page.set_viewport_size({'width':390,'height':844})
                assert page.evaluate('document.documentElement.scrollWidth <= innerWidth'), 'Mobile horizontal overflow'
                page.on('dialog', lambda dialog: dialog.accept())
                for view, selector in [('appointments','#appointment-list'),('birthdays','#birthday-list'),('notes','#notes-grid')]:
                    page.locator(f'[data-view={view}]').click()
                    page.locator(f'{selector} [data-delete]').click()
                    expect(page.locator(f'{selector} [data-delete]')).to_have_count(0)
                page.locator('#logout').click()
                expect(page.locator('#login-screen')).to_be_visible()
                assert not errors, errors
                browser.close()
        finally:
            server.shutdown()
            server.server_close()
            thread.join()
    print('Browser smoke test: PASS')


if __name__ == '__main__':
    run()
