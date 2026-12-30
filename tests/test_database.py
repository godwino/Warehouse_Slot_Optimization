import os
import tempfile
import unittest
from dataclasses import replace
from pathlib import Path
from uuid import uuid4
from sqlalchemy import create_engine, text
from sqlalchemy.engine import make_url
from src.database import WarehouseDatabase, connect_url
from src.models import Product, Location, Config, OrderLine
from src.persistence import snapshot
from src.optimization import place_new
from src.sample_data import warehouse_sample


class DatabaseFlow:
    """Run the same persistence and permission contract on both SQL engines."""
    def test_persistent_approval_publication(self):
        db = self.db
        password = 'test-only-passphrase'
        self.assertTrue(db.bootstrap_admin('admin', password))
        self.assertFalse(db.bootstrap_admin('other', password))
        self.assertTrue(db.authenticate('ADMIN', password))
        self.assertFalse(db.authenticate('admin', 'incorrect password'))
        db.create_user('admin','qa',password,'qa')
        db.create_user('admin','manager',password,'manager')
        db.create_user('admin','viewer',password,'viewer')
        self.assertTrue(db.authenticate('viewer',password))
        l = [Location(f'L{i}','Z','A',i+1,1,i) for i in range(5)]
        p = [Product('OLD','Juice','Juice','Z',12,40,30,25,location='L1')]
        o = [OrderLine('2026-09-01','O','A','OLD',2,'Z')]
        c = Config(aisle_order='A')
        base = snapshot(p,l,o,c,{'OLD':'L1'})
        with self.assertRaises(PermissionError):
            db.initialize_master('qa',base)
        rev = db.initialize_master('admin',base)
        self.assertEqual(rev,1)
        with self.assertRaises(ValueError):
            db.initialize_master('admin',base)
        self.assertEqual(db.read_master('viewer')[0],1)
        new = replace(p[0], sku='NEW', location='')
        result = place_new(new,p,l,o,c,max_depth=0)['options'][0]
        draft = snapshot(p+[new],l,o,c,result['assignment'])
        with self.assertRaises(PermissionError):
            db.save('viewer','unauthorized',draft,rev)
        sid = db.save('qa','new placement',draft,rev)
        stale = db.save('qa','competing placement',draft,rev)
        detached = db.save('qa','standalone',draft,None)
        invalid = snapshot([replace(p[0], weight_kg=13),new],l,o,c,result['assignment'])
        with self.assertRaises(ValueError):
            db.save('qa','tampered baseline',invalid,rev)
        with self.assertRaises(ValueError):
            db.review('manager',sid,'approved','skip review')
        db.review('qa',sid,'reviewed','verified fit')
        with self.assertRaises(PermissionError):
            db.review('qa',sid,'approved','not authorized')
        db.review('manager',sid,'approved','verified plan')
        with self.assertRaises(PermissionError):
            db.publish('qa',sid,'unauthorized')
        self.assertEqual(db.read_master('viewer')[0],1)
        self.assertEqual(db.publish('manager',sid,'recorded planning layout'),2)
        with self.assertRaises(ValueError):
            db.publish('manager',sid,'duplicate')
        for other in (stale,detached):
            db.review('qa',other,'reviewed','reviewed')
            db.review('manager',other,'approved','approved')
            with self.assertRaises(ValueError):
                db.publish('manager',other,'not current revision')
        rev, payload = db.read_master('viewer')
        self.assertEqual(rev,2)
        self.assertEqual(len(payload['products']),2)
        self.assertEqual(payload['assignment']['NEW'],result['location'])
        self.assertEqual(len(db.relocation_history('viewer')),1)
        self.assertEqual([x['status'] for x in db.history('viewer',sid)],['draft','reviewed','approved'])
        self.assertTrue(any(x['action']=='record_approved_layout' for x in db.audit_log('manager')))
        with self.assertRaises(PermissionError):
            db.audit_log('viewer')
        db.set_user_enabled('admin','viewer',False)
        self.assertFalse(db.authenticate('viewer',password))
        with self.assertRaises(PermissionError):
            db.read_master('viewer')
        with self.assertRaises(ValueError):
            db.set_user_enabled('admin','admin',False)
        db.close()
        self.db = WarehouseDatabase(self.url)
        self.assertEqual(self.db.read_master('manager')[0],2)
        self.assertEqual(self.db.load('manager',sid)['published_revision'],2)

    def test_warehouse_scale(self):
        self.db.bootstrap_admin('admin','test-only-passphrase')
        p,l,o,c = warehouse_sample()
        a = {x.sku:x.location for x in p}
        self.db.initialize_master('admin',snapshot(p,l,o,c,a))
        rev, record = self.db.read_master('admin')
        self.assertEqual(rev,1)
        self.assertEqual(len(record['products']),5000)
        self.assertEqual(len(record['locations']),5280)
        self.assertEqual(len(record['orders']),14400)


class SQLiteDatabaseTests(DatabaseFlow, unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.url = connect_url(sqlite_path=Path(self.tmp.name)/'db.sqlite3')
        self.db = WarehouseDatabase(self.url)
    def tearDown(self):
        self.db.close()
        self.tmp.cleanup()


@unittest.skipUnless(os.getenv('SMARTSLOT_TEST_DATABASE_URL'), 'Disposable PostgreSQL test server not configured')
class PostgreSQLDatabaseTests(DatabaseFlow, unittest.TestCase):
    def setUp(self):
        # Tests own a uniquely named schema, never existing application tables.
        self.schema = 'test_' + uuid4().hex
        self.admin = create_engine(connect_url(os.environ['SMARTSLOT_TEST_DATABASE_URL']))
        with self.admin.begin() as conn:
            conn.execute(text(f'CREATE SCHEMA {self.schema}'))
        self.url = make_url(connect_url(os.environ['SMARTSLOT_TEST_DATABASE_URL'])).update_query_dict({'options':f'-csearch_path={self.schema}'})
        self.db = WarehouseDatabase(self.url)
    def tearDown(self):
        self.db.close()
        with self.admin.begin() as conn:
            conn.execute(text(f'DROP SCHEMA {self.schema} CASCADE'))
        self.admin.dispose()
