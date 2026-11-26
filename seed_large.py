"""Add deterministic rows to an explicitly selected database."""
import argparse
from app import connect, init_db


def seed(path, count=100000):
    init_db(path)
    db = connect(path)
    try:
        db.execute('BEGIN IMMEDIATE')
        for i in range(count):
            learner = f'east-load-{i:06d}'
            db.execute('INSERT OR IGNORE INTO learners VALUES(?,?,?)',(learner,'east',f'Load Learner {i//10:05d}'))
            db.execute('INSERT OR IGNORE INTO enrollments VALUES(?,?,?,1)',('east','east-safety',learner))
            cur = db.execute("INSERT OR IGNORE INTO certificates(tenant_id,course_id,learner_id,serial,issued_at,status) VALUES(?,?,?,?,?,'ACTIVE')",('east','east-safety',learner,f'EAST-LOAD-{i:06d}','2026-01-10T13:30:00Z'))
            if cur.rowcount:
                db.execute('INSERT INTO audit(tenant_id,certificate_id,action,actor,at) VALUES(?,?,?,?,?)',('east',cur.lastrowid,'ISSUED','alice@east.test','2026-01-10T13:30:00Z'))
        db.commit()
    finally:
        db.close()


if __name__ == '__main__':
    p=argparse.ArgumentParser()
    p.add_argument('--db',required=True,help='Use load.sqlite3 to preserve demo.sqlite3')
    p.add_argument('--count',type=int,default=100000)
    args=p.parse_args()
    if args.count<0:
        p.error('count must be nonnegative')
    seed(args.db,args.count)
    print(f'Generated {args.count:,} East load certificates in {args.db}')
