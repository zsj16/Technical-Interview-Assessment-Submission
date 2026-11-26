import csv
import io
import json
import os
import sqlite3
import uuid
from datetime import datetime, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

from flask import Flask, Response, abort, jsonify, request, send_from_directory

ROOT = Path(__file__).resolve().parent


def now():
    return datetime.now(timezone.utc).isoformat()


def local_time(timestamp, zone):
    return datetime.fromisoformat(timestamp.replace('Z', '+00:00')).astimezone(ZoneInfo(zone)).strftime('%Y-%m-%d %H:%M')


def connect(path):
    db = sqlite3.connect(path, timeout=30, isolation_level=None)
    db.row_factory = sqlite3.Row
    db.execute('PRAGMA foreign_keys=ON')
    db.create_function('local_date', 2, lambda ts, tz: local_time(ts, tz)[:10], deterministic=True)
    return db


def init_db(path):
    db = connect(path)
    db.execute('PRAGMA journal_mode=WAL')
    db.executescript('''
    CREATE TABLE IF NOT EXISTS tenants(id TEXT PRIMARY KEY, name TEXT, timezone TEXT NOT NULL);
    CREATE TABLE IF NOT EXISTS admins(token TEXT PRIMARY KEY, email TEXT, tenant_id TEXT REFERENCES tenants(id));
    CREATE TABLE IF NOT EXISTS courses(id TEXT PRIMARY KEY, tenant_id TEXT REFERENCES tenants(id), title TEXT, UNIQUE(tenant_id,id));
    CREATE TABLE IF NOT EXISTS learners(id TEXT PRIMARY KEY, tenant_id TEXT REFERENCES tenants(id), name TEXT, UNIQUE(tenant_id,id));
    CREATE TABLE IF NOT EXISTS enrollments(tenant_id TEXT, course_id TEXT, learner_id TEXT, completed INTEGER NOT NULL,
      PRIMARY KEY(tenant_id,course_id,learner_id),
      FOREIGN KEY(tenant_id,course_id) REFERENCES courses(tenant_id,id),
      FOREIGN KEY(tenant_id,learner_id) REFERENCES learners(tenant_id,id));
    CREATE TABLE IF NOT EXISTS certificates(id INTEGER PRIMARY KEY, tenant_id TEXT NOT NULL, course_id TEXT NOT NULL,
      learner_id TEXT NOT NULL, serial TEXT UNIQUE NOT NULL, issued_at TEXT NOT NULL, status TEXT NOT NULL CHECK(status IN ('ACTIVE','REVOKED')),
      UNIQUE(tenant_id,course_id,learner_id),
      FOREIGN KEY(tenant_id,course_id) REFERENCES courses(tenant_id,id),
      FOREIGN KEY(tenant_id,learner_id) REFERENCES learners(tenant_id,id));
    CREATE TABLE IF NOT EXISTS operations(tenant_id TEXT, key TEXT, payload TEXT NOT NULL, result TEXT NOT NULL,
      PRIMARY KEY(tenant_id,key));
    CREATE TABLE IF NOT EXISTS audit(id INTEGER PRIMARY KEY, tenant_id TEXT NOT NULL, certificate_id INTEGER REFERENCES certificates(id),
      action TEXT NOT NULL, actor TEXT NOT NULL, at TEXT NOT NULL, UNIQUE(certificate_id,action));
    CREATE INDEX IF NOT EXISTS cert_tenant ON certificates(tenant_id,id);
    ''')
    db.execute('BEGIN IMMEDIATE')
    try:
        for tenant, zone, token, email in [('east','Australia/Sydney','east-demo-token','alice@east.test'),('west','Australia/Perth','west-demo-token','bob@west.test')]:
            db.execute('INSERT OR IGNORE INTO tenants VALUES(?,?,?)', (tenant, tenant.title(), zone))
            db.execute('INSERT OR IGNORE INTO admins VALUES(?,?,?)', (token,email,tenant))
            db.execute('INSERT OR IGNORE INTO courses VALUES(?,?,?)', (tenant+'-safety',tenant,'Safety 101'))
            db.execute('INSERT OR IGNORE INTO courses VALUES(?,?,?)', (tenant+'-other',tenant,'First Aid'))
            for suffix, name, complete in [('alex','Alex Lee',1),('sam','Sam Chen',0),('jordan','Jordan Park',1)]:
                learner = tenant+'-'+suffix
                db.execute('INSERT OR IGNORE INTO learners VALUES(?,?,?)',(learner,tenant,name))
                db.execute('INSERT OR IGNORE INTO enrollments VALUES(?,?,?,?)',(tenant,tenant+'-safety',learner,complete))
            cur = db.execute("INSERT OR IGNORE INTO certificates(tenant_id,course_id,learner_id,serial,issued_at,status) VALUES(?,?,?,?,?,'ACTIVE')",(tenant,tenant+'-safety',tenant+'-jordan',tenant.upper()+'-DEMO','2026-01-10T13:30:00Z'))
            if cur.rowcount:
                db.execute('INSERT INTO audit(tenant_id,certificate_id,action,actor,at) VALUES(?,?,?,?,?)',(tenant,cur.lastrowid,'ISSUED',email,'2026-01-10T13:30:00Z'))
        db.commit()
    except Exception:
        db.rollback()
        raise
    finally:
        db.close()


def create_app(db_path=None):
    app = Flask(__name__, static_folder=str(ROOT/'static'))
    path = str(db_path or os.environ.get('DATABASE_PATH', ROOT/'demo.sqlite3'))
    init_db(path)
    app.config['DATABASE_PATH'] = path

    def actor(db):
        row = db.execute('SELECT a.*,t.timezone FROM admins a JOIN tenants t ON t.id=a.tenant_id WHERE token=?', (request.headers.get('X-Actor-Token',''),)).fetchone()
        if not row:
            abort(401, description='Select a valid demo actor.')
        if request.args.get('tenant_id', row['tenant_id']) != row['tenant_id']:
            abort(404)
        return row

    @app.errorhandler(400)
    @app.errorhandler(401)
    @app.errorhandler(404)
    @app.errorhandler(409)
    def error(e):
        return jsonify(error=e.description), e.code

    @app.errorhandler(sqlite3.OperationalError)
    def database_busy(e):
        app.logger.exception('Database operation failed')
        return jsonify(error='Database unavailable; retry with the same idempotency key.'),503

    @app.get('/')
    def home():
        return send_from_directory(ROOT/'static','index.html')

    @app.get('/api/courses')
    def courses():
        db = connect(path)
        try:
            a = actor(db)
            return jsonify([dict(r) for r in db.execute('SELECT id,title FROM courses WHERE tenant_id=? ORDER BY id',(a['tenant_id'],))])
        finally:
            db.close()

    def query(a):
        sort = request.args.get('sort','issue_date')
        direction = request.args.get('direction','desc').lower()
        fields = {'learner':'l.name COLLATE NOCASE','serial':'c.serial','course':'co.title COLLATE NOCASE','issue_date':'local_date(c.issued_at, ?)','status':'c.status'}
        if sort not in fields or direction not in ('asc','desc'):
            abort(400, description='Invalid sort or direction.')
        search = request.args.get('search','')
        # Escape LIKE wildcards: search is a literal substring.
        search = '%'+search.replace('\\','\\\\').replace('%','\\%').replace('_','\\_')+'%'
        base = ''' FROM certificates c JOIN learners l ON l.id=c.learner_id AND l.tenant_id=c.tenant_id
          JOIN courses co ON co.id=c.course_id AND co.tenant_id=c.tenant_id
          WHERE c.tenant_id=? AND (l.name LIKE ? ESCAPE '\\' OR c.serial LIKE ? ESCAPE '\\')'''
        params = [a['tenant_id'],search,search]
        order = ' ORDER BY '+fields[sort]+' '+direction+', c.id ASC'
        order_params = [a['timezone']] if sort == 'issue_date' else []
        return base, params, order, order_params

    def serialize(row, a):
        item = dict(row)
        item['issue_local'] = local_time(item['issued_at'],a['timezone'])
        item['issue_date'] = item['issue_local'][:10]
        item['timezone'] = a['timezone']
        return item

    columns = 'SELECT c.*,l.name AS learner,co.title AS course'

    @app.get('/api/certificates')
    def certificates():
        db = connect(path)
        try:
            a = actor(db)
            base,params,order,op = query(a)
            try:
                page, size = int(request.args.get('page',1)), int(request.args.get('page_size',10))
                if page < 1 or not 1 <= size <= 100:
                    raise ValueError()
            except ValueError:
                abort(400, description='Invalid pagination.')
            total = db.execute('SELECT COUNT(*)'+base,params).fetchone()[0]
            rows = db.execute(columns+base+order+' LIMIT ? OFFSET ?',params+op+[size,(page-1)*size])
            return jsonify(items=[serialize(r,a) for r in rows],total=total,page=page,page_size=size)
        finally:
            db.close()

    @app.get('/api/certificates/<int:certificate_id>')
    def detail(certificate_id):
        db = connect(path)
        try:
            a = actor(db)
            row = db.execute(columns+''' FROM certificates c JOIN learners l ON l.id=c.learner_id
              JOIN courses co ON co.id=c.course_id WHERE c.id=? AND c.tenant_id=?''',(certificate_id,a['tenant_id'])).fetchone()
            if not row:
                abort(404)
            item = serialize(row,a)
            item['audit'] = [dict(r) for r in db.execute('SELECT action,actor,at FROM audit WHERE tenant_id=? AND certificate_id=? ORDER BY id',(a['tenant_id'],certificate_id))]
            return jsonify(item)
        finally:
            db.close()

    @app.post('/api/bulk-issue')
    def bulk():
        db = connect(path)
        try:
            a = actor(db)
            payload = request.get_json(silent=True)
            key = request.headers.get('Idempotency-Key','')
            if not isinstance(payload,dict) or not isinstance(payload.get('course_id'),str) or not key or len(key)>200:
                abort(400,description='JSON course_id and Idempotency-Key (1-200 chars) required.')
            canonical = json.dumps(payload,sort_keys=True,separators=(',',':'),ensure_ascii=False)
            db.execute('BEGIN IMMEDIATE')
            previous = db.execute('SELECT * FROM operations WHERE tenant_id=? AND key=?',(a['tenant_id'],key)).fetchone()
            if previous:
                if previous['payload'] != canonical:
                    abort(409,description='Idempotency key was used for another payload.')
                db.commit()
                return Response(previous['result'],mimetype='application/json')
            if set(payload) != {'course_id'}:
                abort(400,description='Only course_id is supported.')
            course = db.execute('SELECT id FROM courses WHERE id=? AND tenant_id=?',(payload['course_id'],a['tenant_id'])).fetchone()
            if not course:
                abort(404)
            outcomes = []
            rows = db.execute('SELECT e.*,l.name FROM enrollments e JOIN learners l ON l.id=e.learner_id WHERE e.tenant_id=? AND e.course_id=? ORDER BY e.learner_id',(a['tenant_id'],course['id'])).fetchall()
            for row in rows:
                result = {'learner_id':row['learner_id'],'learner':row['name']}
                exists = db.execute('SELECT id FROM certificates WHERE tenant_id=? AND course_id=? AND learner_id=?',(a['tenant_id'],course['id'],row['learner_id'])).fetchone()
                if not row['completed'] or exists:
                    result.update(outcome='skipped',reason='already_certified' if exists else 'incomplete')
                else:
                    db.execute('SAVEPOINT learner_issue')
                    try:
                        timestamp = now()
                        serial = a['tenant_id'].upper()+'-'+uuid.uuid4().hex.upper()
                        cur = db.execute("INSERT INTO certificates(tenant_id,course_id,learner_id,serial,issued_at,status) VALUES(?,?,?,?,?,'ACTIVE')",(a['tenant_id'],course['id'],row['learner_id'],serial,timestamp))
                        db.execute('INSERT INTO audit(tenant_id,certificate_id,action,actor,at) VALUES(?,?,?,?,?)',(a['tenant_id'],cur.lastrowid,'ISSUED',a['email'],timestamp))
                        result.update(outcome='issued',certificate_id=cur.lastrowid)
                    except sqlite3.IntegrityError:
                        db.execute('ROLLBACK TO learner_issue')
                        result.update(outcome='failed',reason='database_constraint')
                    finally:
                        db.execute('RELEASE learner_issue')
                outcomes.append(result)
            response = json.dumps({'operation_id':uuid.uuid4().hex,'status':'completed','outcomes':outcomes})
            db.execute('INSERT INTO operations VALUES(?,?,?,?)',(a['tenant_id'],key,canonical,response))
            db.commit()
            return Response(response,mimetype='application/json')
        finally:
            if db.in_transaction:
                db.rollback()
            db.close()

    @app.post('/api/certificates/<int:certificate_id>/revoke')
    def revoke(certificate_id):
        db = connect(path)
        try:
            a = actor(db)
            db.execute('BEGIN IMMEDIATE')
            row = db.execute('SELECT status FROM certificates WHERE id=? AND tenant_id=?',(certificate_id,a['tenant_id'])).fetchone()
            if not row:
                abort(404)
            if row['status'] == 'ACTIVE':
                db.execute("UPDATE certificates SET status='REVOKED' WHERE id=? AND tenant_id=?",(certificate_id,a['tenant_id']))
                db.execute('INSERT INTO audit(tenant_id,certificate_id,action,actor,at) VALUES(?,?,?,?,?)',(a['tenant_id'],certificate_id,'REVOKED',a['email'],now()))
            db.commit()
            return jsonify(id=certificate_id,status='REVOKED')
        finally:
            if db.in_transaction:
                db.rollback()
            db.close()

    @app.get('/api/export')
    def export():
        db = connect(path)
        try:
            a = dict(actor(db))
            base,params,order,op = query(a)
        finally:
            db.close()

        def generate():
            # Separate read connection and bounded fetches, no writer lock.
            conn = connect(path)
            buffer = io.StringIO(newline='')
            writer = csv.writer(buffer)
            def line(values):
                buffer.seek(0)
                buffer.truncate(0)
                writer.writerow(values)
                return buffer.getvalue()
            try:
                cursor = conn.execute(columns+base+order,params+op)
                yield '\ufeff'+line(['learner_name','course_title','serial_number','issue_date'])
                while True:
                    rows = cursor.fetchmany(500)
                    if not rows:
                        break
                    yield ''.join(line([r['learner'],r['course'],r['serial'],local_time(r['issued_at'],a['timezone'])[:10]]) for r in rows)
            finally:
                conn.close()
        return Response(generate(),mimetype='text/csv',headers={'Content-Disposition':'attachment; filename="certificates.csv"','Cache-Control':'no-store'})

    return app


if __name__ == '__main__':
    from waitress import serve
    print('Certificate Admin Console: http://127.0.0.1:8000',flush=True)
    serve(create_app(),host='127.0.0.1',port=8000,threads=8)
