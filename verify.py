"""A1-A7 acceptance checks. Uses isolated temporary SQLite databases."""
from concurrent.futures import ThreadPoolExecutor
import csv
import io
import json
from pathlib import Path
import tempfile
import threading
import time
import unittest
import urllib.request

from app import connect, create_app
from seed_large import seed
from waitress import create_server

E={'X-Actor-Token':'east-demo-token'}
W={'X-Actor-Token':'west-demo-token'}


class Acceptance(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory()
        self.path=str(Path(self.tmp.name)/'test.sqlite3')
        self.app=create_app(self.path)
        self.client=self.app.test_client()

    def tearDown(self):
        self.tmp.cleanup()

    def bulk(self,key='test',payload=None,headers=E):
        with self.app.test_client() as client:
            return client.post('/api/bulk-issue',json=payload or {'course_id':'east-safety'},headers={**headers,'Idempotency-Key':key})

    def scalar(self,sql):
        db=connect(self.path)
        try:
            return db.execute(sql).fetchone()[0]
        finally:
            db.close()

    def test_A1_tenant_isolation(self):
        east=self.client.get('/api/certificates',headers=E).json['items'][0]['id']
        before=self.scalar('SELECT COUNT(*) FROM audit')
        self.assertEqual(self.client.get(f'/api/certificates/{east}',headers=W).status_code,404)
        self.assertEqual(self.client.post(f'/api/certificates/{east}/revoke',headers=W).status_code,404)
        self.assertEqual(self.bulk(headers=W).status_code,404)
        self.assertEqual(self.scalar('SELECT COUNT(*) FROM audit'),before)
        self.assertEqual(self.scalar('SELECT COUNT(*) FROM operations'),0)
        self.assertEqual(self.client.get('/api/certificates?search=EAST',headers=W).json['total'],0)
        data=self.client.get('/api/export',headers=W).get_data(as_text=True)
        self.assertNotIn('EAST-',data)
        self.assertIn('WEST-DEMO',data)
        for endpoint in ['/api/certificates','/api/export','/api/courses']:
            self.assertEqual(self.client.get(endpoint+'?tenant_id=east',headers=W).status_code,404)
        self.assertEqual(self.client.get('/api/certificates').status_code,401)

    def test_A2_concurrent_and_restart_retry(self):
        with ThreadPoolExecutor(max_workers=8) as pool:
            responses=list(pool.map(lambda _:self.bulk(),range(8)))
        self.assertTrue(all(r.status_code==200 for r in responses))
        result=responses[0].json
        self.assertTrue(all(r.json==result for r in responses))
        self.assertEqual(self.bulk().json,result)
        restarted=create_app(self.path).test_client()
        self.assertEqual(restarted.post('/api/bulk-issue',headers={**E,'Idempotency-Key':'test'},json={'course_id':'east-safety'}).json,result)
        self.assertEqual(self.scalar("SELECT COUNT(*) FROM certificates WHERE tenant_id='east'"),2)
        self.assertEqual(self.scalar("SELECT COUNT(*) FROM audit WHERE tenant_id='east' AND action='ISSUED'"),2)
        self.assertEqual(self.scalar('SELECT COUNT(*) FROM operations'),1)
        # Different concurrent keys must also not duplicate the certificate.
        with ThreadPoolExecutor(max_workers=4) as pool:
            list(pool.map(lambda i:self.bulk(key=f'new-{i}'),range(4)))
        self.assertEqual(self.scalar("SELECT COUNT(*) FROM certificates WHERE tenant_id='east'"),2)

    def test_A3_key_payload_conflict(self):
        original=self.bulk().json
        self.assertEqual(self.bulk(payload={'course_id':'east-other'}).status_code,409)
        self.assertEqual(self.bulk(payload={'course_id':'east-safety','extra':True}).status_code,409)
        self.assertEqual(self.bulk().json,original)
        self.assertEqual(self.scalar('SELECT COUNT(*) FROM operations'),1)

    def test_A4_outcomes_and_failure_atomicity(self):
        outcomes={r['learner']:r for r in self.bulk().json['outcomes']}
        self.assertEqual(outcomes['Alex Lee']['outcome'],'issued')
        self.assertEqual(outcomes['Sam Chen']['reason'],'incomplete')
        self.assertEqual(outcomes['Jordan Park']['reason'],'already_certified')
        # Inject a real database constraint failure into audit insertion. The
        # savepoint must roll back the certificate too, recording failed outcome.
        db=connect(self.path)
        db.execute("INSERT INTO learners VALUES('east-fail','east','Failure Fixture')")
        db.execute("INSERT INTO enrollments VALUES('east','east-safety','east-fail',1)")
        db.executescript("""CREATE TRIGGER reject_fixture BEFORE INSERT ON audit
          WHEN NEW.certificate_id IN (SELECT id FROM certificates WHERE learner_id='east-fail')
          BEGIN SELECT RAISE(ABORT,'fixture'); END;""")
        db.close()
        result=self.bulk(key='failure').json
        self.assertEqual(next(r for r in result['outcomes'] if r['learner_id']=='east-fail')['outcome'],'failed')
        self.assertEqual(self.scalar("SELECT COUNT(*) FROM certificates WHERE learner_id='east-fail'"),0)

    def test_A5_timezone_and_calendar_date_sort(self):
        east=self.client.get('/api/certificates',headers=E).json['items'][0]
        west=self.client.get('/api/certificates',headers=W).json['items'][0]
        self.assertEqual(east['issue_local'],'2026-01-11 00:30')
        self.assertEqual(west['issue_local'],'2026-01-10 21:30')
        for headers,date in [(E,'2026-01-11'),(W,'2026-01-10')]:
            rows=list(csv.DictReader(io.StringIO(self.client.get('/api/export',headers=headers).get_data(as_text=True).lstrip('\ufeff'))))
            self.assertEqual(rows[0]['issue_date'],date)
        # Earlier UTC time inserted later, but same tenant-local date. Date sort
        # must tie-break by id rather than timestamp (both directions).
        self.bulk()
        db=connect(self.path)
        db.execute("UPDATE certificates SET issued_at='2026-01-10T13:00:00Z' WHERE learner_id='east-alex'")
        db.close()
        for direction in ['asc','desc']:
            rows=self.client.get('/api/certificates?sort=issue_date&direction='+direction,headers=E).json['items']
            self.assertEqual([r['learner_id'] for r in rows],['east-jordan','east-alex'])

    def test_A6_100k_http_stream_order_and_responsiveness(self):
        seed(self.path)
        server=create_server(self.app,host='127.0.0.1',port=0,threads=8)
        thread=threading.Thread(target=server.run,daemon=True)
        thread.start()
        url=f'http://127.0.0.1:{server.effective_port}'
        def get(path):
            return urllib.request.urlopen(urllib.request.Request(url+path,headers=E),timeout=60)
        try:
            endpoint='/api/export?search=Load&sort=learner&direction=asc'
            start=time.perf_counter()
            with get(endpoint) as response:
                prefix=response.read(1024)
                # The CSV response is still open when this independent request runs.
                list_start=time.perf_counter()
                with get('/api/certificates?search=Load') as listing:
                    self.assertEqual(json.load(listing)['total'],100000)
                list_time=time.perf_counter()-list_start
                first=prefix+response.read()
            first_time=time.perf_counter()-start
            start=time.perf_counter()
            with get(endpoint) as response:
                second=response.read()
            second_time=time.perf_counter()-start
            self.assertLess(first_time,60)
            self.assertLess(second_time,60)
            self.assertEqual(first,second)
            rows=list(csv.DictReader(io.StringIO(first.decode('utf-8-sig'))))
            self.assertEqual(len(rows),100000)
            self.assertEqual([r['serial_number'] for r in rows],[f'EAST-LOAD-{i:06d}' for i in range(100000)])
            self.assertTrue(all(r['issue_date']=='2026-01-11' for r in rows))
            print(f'\nA6: 100000 rows; exports {first_time:.3f}s / {second_time:.3f}s; concurrent list {list_time:.3f}s; {len(first)} bytes',flush=True)
        finally:
            server.close()
            thread.join(timeout=3)

    def test_A7_revoke_once(self):
        item=self.client.get('/api/certificates',headers=E).json['items'][0]
        endpoint=f"/api/certificates/{item['id']}/revoke"
        with ThreadPoolExecutor(max_workers=4) as pool:
            def revoke(_):
                with self.app.test_client() as c:
                    return c.post(endpoint,headers=E).status_code
            self.assertEqual(list(pool.map(revoke,range(4))),[200]*4)
        self.assertEqual(self.client.post(endpoint,headers=E).status_code,200)
        self.assertEqual(self.scalar("SELECT COUNT(*) FROM audit WHERE action='REVOKED'"),1)
        detail=self.client.get(f"/api/certificates/{item['id']}",headers=E).json
        self.assertEqual(detail['status'],'REVOKED')
        self.assertEqual(len(detail['audit']),2)


if __name__=='__main__':
    unittest.main(verbosity=2)
