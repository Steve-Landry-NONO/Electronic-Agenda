import json
import os
import tempfile
import threading
import unittest
from datetime import datetime
from http.server import ThreadingHTTPServer
from pathlib import Path
from urllib.error import HTTPError
from urllib.request import build_opener, HTTPCookieProcessor, Request
from http.cookiejar import CookieJar
from unittest.mock import patch
from zoneinfo import ZoneInfo

import agenda

TZ = ZoneInfo('Europe/Paris')


class StoreTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.path = Path(self.tmp.name) / 'agenda.sqlite3'
        agenda.init_db(self.path)
        self.db = agenda.connect(self.path)

    def tearDown(self):
        self.db.close()
        self.tmp.cleanup()

    def test_create_edit_delete_appointment(self):
        a = agenda.save_item(self.db, 'appointments', {'starts_at':'2027-01-03T11:30','description':'Réunion'})
        self.assertEqual(len(agenda.rows(self.db, 'appointments')), 1)
        a = agenda.save_item(self.db, 'appointments', {'starts_at':'2027-01-04T10:00','description':'Déplacée'},a['id'])
        self.assertEqual(a['description'],'Déplacée')
        agenda.delete_item(self.db,'appointments',a['id'])
        self.assertEqual(agenda.rows(self.db,'appointments'),[])

    def test_invalid_date_and_empty_note(self):
        with self.assertRaises(ValueError):
            agenda.save_item(self.db,'appointments',{'starts_at':'2027-02-30T12:00','description':'Test'})
        with self.assertRaises(ValueError):
            agenda.save_item(self.db,'notes',{'title':'Vide','content':' '})

    def test_persistence_after_reopen(self):
        for table, payload in (
            ('appointments', {'starts_at':'2027-01-03T11:30','description':'Réunion'}),
            ('birthdays', {'month_day':'01-10','name':'Camille'}),
            ('notes', {'title':'Liste','content':'Manioc'}),
        ):
            agenda.save_item(self.db, table, payload)
        self.db.commit()
        self.db.close()
        self.db = agenda.connect(self.path)
        for table in ('appointments','birthdays','notes'):
            self.assertEqual(len(agenda.rows(self.db,table)), 1)

    def test_non_text_fields_rejected(self):
        with self.assertRaises(ValueError):
            agenda.save_item(self.db,'notes',{'title':None,'content':'Texte'})

    def test_email_success_then_deduplication_by_channel(self):
        a = agenda.save_item(self.db,'appointments',{'starts_at':'2027-01-03T11:30','description':'Test'})
        now = datetime(2027,1,3,11,0,tzinfo=TZ)
        key = f"appointment:{a['id']}:1h"
        with patch.object(agenda,'send_email',return_value=True) as send:
            self.assertEqual(agenda.email_once(self.db,now),1)
            self.assertEqual(agenda.email_once(self.db,now),0)
            send.assert_called_once()
        self.assertFalse(agenda.delivered(self.db,key,'browser'))
        agenda.save_item(self.db,'appointments',{'starts_at':'2027-01-03T11:30','description':'Titre modifié'},a['id'])
        self.assertTrue(agenda.delivered(self.db,key,'email'))
        agenda.save_item(self.db,'appointments',{'starts_at':'2027-01-03T12:30','description':'Déplacée'},a['id'])
        self.assertFalse(agenda.delivered(self.db,key,'email'))

    def test_reminder_24_hours_and_past(self):
        agenda.save_item(self.db,'appointments',{'starts_at':'2027-01-03T11:30','description':'Test'})
        self.assertEqual(agenda.due_reminders(self.db,datetime(2027,1,2,11,30,tzinfo=TZ))[0]['key'].split(':')[-1],'24h')
        self.assertEqual(agenda.due_reminders(self.db,datetime(2027,1,3,11,31,tzinfo=TZ)),[])

    def test_birthdays_29_february(self):
        a = agenda.birthday_date(2027,'02-29')
        b = agenda.birthday_date(2028,'02-29')
        self.assertEqual((a.month,a.day),(3,1))
        self.assertEqual((b.month,b.day),(2,29))

    def test_reminders_timing_and_no_duplicates(self):
        a = agenda.save_item(self.db,'appointments',{'starts_at':'2027-01-03T11:30','description':'Test'})
        now = datetime(2027,1,3,11,0,tzinfo=TZ)
        due = agenda.due_reminders(self.db,now)
        self.assertEqual([x['key'] for x in due],[f"appointment:{a['id']}:1h"])
        agenda.mark_delivered(self.db,due[0]['key'],'email')
        self.assertTrue(agenda.delivered(self.db,due[0]['key'],'email'))
        agenda.mark_delivered(self.db,due[0]['key'],'email')
        self.assertEqual(self.db.execute('SELECT COUNT(*) FROM deliveries').fetchone()[0],1)

    def test_birthday_day_and_week_notifications(self):
        b=agenda.save_item(self.db,'birthdays',{'month_day':'01-10','name':'Camille'})
        before=agenda.due_reminders(self.db,datetime(2027,1,3,9,15,tzinfo=TZ))
        today=agenda.due_reminders(self.db,datetime(2027,1,10,9,15,tzinfo=TZ))
        self.assertEqual(before[0]['key'],f"birthday:{b['id']}:2027:7d")
        self.assertEqual(today[0]['key'],f"birthday:{b['id']}:2027:today")

    def test_session_validation(self):
        session=agenda.sign_session('really_long_secret_which_is_only_for_testing')
        self.assertTrue(agenda.verify_session('really_long_secret_which_is_only_for_testing', session))
        self.assertFalse(agenda.verify_session('another_key', session))
        self.assertFalse(agenda.verify_session('really_long_secret_which_is_only_for_testing',session+'bad'))

    def test_email_failure_is_not_acknowledged(self):
        agenda.save_item(self.db,'appointments',{'starts_at':'2027-01-03T11:30','description':'Test'})
        with patch.object(agenda,'send_email',side_effect=RuntimeError('SMTP unavailable')):
            with self.assertLogs('electronic_agenda',level='ERROR'):
                count=agenda.email_once(self.db,datetime(2027,1,3,11,0,tzinfo=TZ))
        self.assertEqual(count,0)
        self.assertEqual(self.db.execute('SELECT COUNT(*) FROM deliveries').fetchone()[0],0)


class HttpTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory()
        self.old_path=agenda.DB_PATH
        self.old_secret=agenda.SECRET
        self.old_password=agenda.PASSWORD
        agenda.DB_PATH=Path(self.tmp.name)/'db.sqlite3'
        agenda.SECRET='testsecret' * 8
        agenda.PASSWORD='LongPasswordForTests'
        agenda.init_db()
        self.server=ThreadingHTTPServer(('127.0.0.1',0),agenda.Handler)
        self.thread=threading.Thread(target=self.server.serve_forever,daemon=True)
        self.thread.start()
        self.base=f'http://127.0.0.1:{self.server.server_port}'
        self.opener=build_opener(HTTPCookieProcessor(CookieJar()))
        self.csrf=''

    def tearDown(self):
        self.server.shutdown(); self.server.server_close(); self.thread.join()
        agenda.DB_PATH=self.old_path; agenda.SECRET=self.old_secret; agenda.PASSWORD=self.old_password
        self.tmp.cleanup()

    def request(self,method,path,data=None,csrf=True):
        headers={}
        if data is not None:
            headers['Content-Type']='application/json'
        if csrf and self.csrf:
            headers['X-CSRF-Token']=self.csrf
        req=Request(self.base+path,data=json.dumps(data).encode() if data is not None else None,headers=headers,method=method)
        try:
            r=self.opener.open(req,timeout=4)
        except HTTPError as err:
            r=err
        with r:
            return r.status,json.loads(r.read())

    def test_login_crud_and_csrf(self):
        self.assertEqual(self.request('GET','/api/data')[0],401)
        self.assertEqual(self.request('POST','/api/login',{'password':'wrong'})[0],401)
        self.assertEqual(self.request('POST','/api/login',{'password':'mot-de-passé'})[0],401)
        code,login=self.request('POST','/api/login',{'password':'LongPasswordForTests'})
        self.assertEqual(code,200)
        self.csrf=login['csrf']
        self.assertEqual(self.request('POST','/api/notes',{'title':'Liste','content':'Manioc'},csrf=False)[0],403)
        code,item=self.request('POST','/api/notes',{'title':'Liste','content':'Manioc'})
        self.assertEqual(code,201)
        self.assertEqual(self.request('GET','/api/data')[1]['notes'][0]['title'],'Liste')
        code,item=self.request('PATCH',f"/api/notes/{item['id']}",{'title':'Courses','content':'Haricots'})
        self.assertEqual(item['title'],'Courses')
        self.assertEqual(self.request('DELETE',f"/api/notes/{item['id']}")[0],200)
        self.assertEqual(self.request('GET','/api/data')[1]['notes'],[])
        self.request('POST','/api/logout',{})
        self.assertEqual(self.request('GET','/api/data')[0],401)


if __name__ == '__main__':
    unittest.main()
