"""Persistent planning database (PostgreSQL or local SQLite), not a WMS.

All writes are transactional. Drafts are immutable; review events and publications
are checked against a versioned recorded layout. No physical moves are executed.
"""
import hashlib
import hmac
import json
import secrets
from dataclasses import asdict, replace
from datetime import datetime, timezone
from pathlib import Path

from sqlalchemy import (JSON, Boolean, Column, ForeignKey, Integer, MetaData,
                        String, Table, Text, UniqueConstraint, create_engine,
                        delete, insert, select, update)
from sqlalchemy.exc import IntegrityError
from .persistence import restore, snapshot
from .movement import move_plan

M = MetaData()
setup_guard = Table('smartslot_setup', M, Column('id', Integer, primary_key=True))
users = Table('smartslot_users', M, Column('username', String(100), primary_key=True),
              Column('password_hash', String(200), nullable=False), Column('role', String(20), nullable=False),
              Column('enabled', Boolean, nullable=False))
master = Table('smartslot_master', M, Column('id', Integer, primary_key=True),
               Column('revision', Integer, nullable=False), Column('config', JSON, nullable=False),
               Column('updated_at', String(40), nullable=False))
products = Table('smartslot_products', M, Column('sku', String(200), primary_key=True),
                 Column('description', Text, nullable=False), Column('zone', String(100), nullable=False),
                 Column('data', JSON, nullable=False))
locations = Table('smartslot_locations', M, Column('location_id', String(200), primary_key=True),
                  Column('zone', String(100), nullable=False), Column('aisle', String(100), nullable=False),
                  Column('route', Integer, nullable=False), Column('data', JSON, nullable=False))
assignments = Table('smartslot_slot_assignments', M,
                    Column('sku', String(200), ForeignKey(products.c.sku), primary_key=True),
                    Column('location_id', String(200), ForeignKey(locations.c.location_id), nullable=False, unique=True))
orders = Table('smartslot_picking_history', M, Column('id', Integer, primary_key=True, autoincrement=True),
               Column('sku', String(200), ForeignKey(products.c.sku), nullable=False),
               Column('assignment_id', String(200), nullable=False), Column('pick_date', String(20), nullable=False),
               Column('data', JSON, nullable=False))
scenarios = Table('smartslot_recommendations', M, Column('id', Integer, primary_key=True, autoincrement=True),
                  Column('name', Text, nullable=False), Column('payload', JSON, nullable=False),
                  Column('base_revision', Integer), Column('status', String(20), nullable=False),
                  Column('created_by', String(100), nullable=False), Column('created', String(40), nullable=False),
                  Column('published_revision', Integer))
reviews = Table('smartslot_qa_approvals', M, Column('id', Integer, primary_key=True, autoincrement=True),
                Column('scenario_id', Integer, ForeignKey(scenarios.c.id), nullable=False),
                Column('status', String(20), nullable=False), Column('actor', String(100), nullable=False),
                Column('notes', Text, nullable=False), Column('created', String(40), nullable=False))
moves = Table('smartslot_relocation_history', M, Column('id', Integer, primary_key=True, autoincrement=True),
              Column('scenario_id', Integer, ForeignKey(scenarios.c.id), nullable=False),
              Column('revision', Integer, nullable=False), Column('step', Integer, nullable=False),
              Column('sku', String(200), nullable=False), Column('source', String(200), nullable=False),
              Column('destination', String(200), nullable=False), Column('actor', String(100), nullable=False),
              Column('created', String(40), nullable=False), UniqueConstraint('scenario_id', 'step'))
audit = Table('smartslot_audit_logs', M, Column('id', Integer, primary_key=True, autoincrement=True),
              Column('actor', String(100), nullable=False), Column('action', String(100), nullable=False),
              Column('details', JSON, nullable=False), Column('created', String(40), nullable=False))
ROLES = ('viewer', 'qa', 'manager', 'admin')
ALL = set(ROLES)
WRITE = {'qa', 'manager', 'admin'}
MANAGE = {'manager', 'admin'}
ITERATIONS = 600_000


def now():
    return datetime.now(timezone.utc).isoformat()


def password_hash(password):
    if not 12 <= len(password) <= 256:
        raise ValueError('Password must have 12–256 characters.')
    salt = secrets.token_hex(16)
    digest = hashlib.pbkdf2_hmac('sha256', password.encode(), bytes.fromhex(salt), ITERATIONS)
    return f'{salt}:{digest.hex()}'


def check_password(password, stored):
    if not isinstance(password, str) or len(password) > 256:
        return False
    salt, expected = stored.split(':')
    digest = hashlib.pbkdf2_hmac('sha256', password.encode(), bytes.fromhex(salt), ITERATIONS)
    return hmac.compare_digest(digest.hex(), expected)


def normalize_name(username):
    name = username.strip().casefold()
    if not name or len(name) > 100 or not all(c.isalnum() or c in '._-@' for c in name):
        raise ValueError('Invalid username.')
    return name


def connect_url(url=None, sqlite_path=None):
    if url:
        if url.startswith('postgres://'):
            url = 'postgresql+psycopg://' + url[len('postgres://'):]
        elif url.startswith('postgresql://'):
            url = 'postgresql+psycopg://' + url[len('postgresql://'):]
        if not url.startswith('postgresql+psycopg://'):
            raise ValueError('Use a PostgreSQL connection URL.')
        return url
    return 'sqlite:///' + str(Path(sqlite_path).resolve())


class WarehouseDatabase:
    def __init__(self, url, *, demo=False):
        self.engine = create_engine(url, pool_pre_ping=True)
        self.demo = demo
        if demo and self.engine.dialect.name != 'sqlite':
            self.engine.dispose()
            raise ValueError('Anonymous demo mode cannot use a hosted database.')
        if self.engine.dialect.name == 'sqlite':
            from sqlalchemy import event
            @event.listens_for(self.engine, 'connect')
            def configure(dbapi, _):
                dbapi.execute('PRAGMA foreign_keys=ON')
                dbapi.execute('PRAGMA busy_timeout=10000')
        M.create_all(self.engine)

    def close(self):
        self.engine.dispose()

    def _actor(self, conn, username, allowed):
        if self.demo and username == 'demo':
            return 'demo'
        row = conn.execute(select(users.c.role, users.c.enabled).where(users.c.username == username)).first()
        if not row or not row.enabled or row.role not in allowed:
            raise PermissionError('You do not have permission for this action.')
        return username

    def _event(self, conn, actor, action, details):
        conn.execute(insert(audit).values(actor=actor, action=action, details=details, created=now()))

    def bootstrap_admin(self, username, password):
        """Only initialize an empty user table; never overwrite an existing password."""
        try:
            with self.engine.begin() as conn:
                if conn.execute(select(users.c.username).limit(1)).first():
                    return False
                # A single guard row prevents concurrent app instances creating multiple first admins.
                conn.execute(insert(setup_guard).values(id=1))
                name = normalize_name(username)
                conn.execute(insert(users).values(username=name, password_hash=password_hash(password), role='admin', enabled=True))
                self._event(conn, name, 'initialize_admin', {})
            return True
        except IntegrityError:
            return False

    def has_users(self):
        with self.engine.connect() as conn:
            return bool(conn.execute(select(users.c.username).limit(1)).first())

    def authenticate(self, username, password):
        try:
            name = normalize_name(username)
        except ValueError:
            return False
        with self.engine.connect() as conn:
            row = conn.execute(select(users).where(users.c.username == name)).mappings().first()
        # Equal-cost verification for an unknown account; no user existence disclosure.
        dummy = '00' * 16 + ':' + '00' * 32
        verified = check_password(password, row['password_hash'] if row else dummy)
        return bool(verified and row and row['enabled'])

    def role(self, username):
        if self.demo and username == 'demo':
            return 'admin'
        with self.engine.connect() as conn:
            row = conn.execute(select(users.c.role, users.c.enabled).where(users.c.username == username)).first()
            return row.role if row and row.enabled else None

    def create_user(self, actor, username, password, role):
        if self.demo or role not in ROLES:
            raise ValueError('Account management requires authenticated mode and a valid role.')
        name = normalize_name(username)
        try:
            with self.engine.begin() as conn:
                self._actor(conn, actor, {'admin'})
                conn.execute(insert(users).values(username=name, password_hash=password_hash(password), role=role, enabled=True))
                self._event(conn, actor, 'create_user', {'username': name, 'role': role})
        except IntegrityError:
            raise ValueError('Username already exists.') from None

    def list_users(self, actor):
        with self.engine.connect() as conn:
            self._actor(conn, actor, {'admin'})
            return [dict(r) for r in conn.execute(select(users.c.username, users.c.role, users.c.enabled)).mappings()]

    def set_user_enabled(self, actor, username, enabled):
        if actor == username:
            raise ValueError('You cannot disable your own account.')
        with self.engine.begin() as conn:
            self._actor(conn, actor, {'admin'})
            result = conn.execute(update(users).where(users.c.username == username).values(enabled=bool(enabled)))
            if result.rowcount != 1:
                raise ValueError('Unknown user.')
            self._event(conn, actor, 'change_user_status', {'username': username, 'enabled': bool(enabled)})

    def _revision(self, conn):
        return conn.execute(select(master).where(master.c.id == 1)).mappings().first()

    def _read_master(self, conn):
        row = self._revision(conn)
        if row is None:
            return None
        p = [x[0] for x in conn.execute(select(products.c.data).order_by(products.c.sku))]
        l = [x[0] for x in conn.execute(select(locations.c.data).order_by(locations.c.location_id))]
        o = [x[0] for x in conn.execute(select(orders.c.data).order_by(orders.c.id))]
        a = dict(conn.execute(select(assignments.c.sku, assignments.c.location_id)).all())
        return row['revision'], {'version': 1, 'products': p, 'locations': l, 'orders': o,
                                 'config': row['config'], 'assignment': a}

    def read_master(self, actor):
        with self.engine.begin() as conn:
            self._actor(conn, actor, ALL)
            # Re-read revision to reject mixed snapshots if another transaction publishes.
            result = self._read_master(conn)
            if result and self._revision(conn)['revision'] != result[0]:
                raise ValueError('The recorded layout changed; reload it.')
            return result

    def _write_master(self, conn, payload):
        p, l, o, c, a = restore(payload)
        # Replace current materialized masters atomically; history is kept separately.
        for table in (orders, assignments, products, locations):
            conn.execute(delete(table))
        if p:
            conn.execute(insert(products), [{'sku': x.sku, 'description': x.description, 'zone': x.zone, 'data': asdict(x)} for x in p])
        if l:
            conn.execute(insert(locations), [{'location_id': x.location_id, 'zone': x.zone, 'aisle': x.aisle, 'route': x.route, 'data': asdict(x)} for x in l])
        if a:
            conn.execute(insert(assignments), [{'sku': sku, 'location_id': loc} for sku, loc in a.items()])
        if o:
            conn.execute(insert(orders), [{'sku': x.sku, 'assignment_id': x.assignment_id, 'pick_date': x.date, 'data': asdict(x)} for x in o])

    def initialize_master(self, actor, payload):
        p, l, o, c, a = restore(payload)
        if not p or not l or a != {x.sku: x.location for x in p if x.location} or len(a) != len(p):
            raise ValueError('Initialize from a nonempty recorded baseline with all SKUs slotted, not a draft.')
        try:
            with self.engine.begin() as conn:
                self._actor(conn, actor, {'admin'})
                if self._revision(conn):
                    raise ValueError('A recorded layout already exists; load it instead.')
                conn.execute(insert(master).values(id=1, revision=1, config=payload['config'], updated_at=now()))
                self._write_master(conn, payload)
                self._event(conn, actor, 'initialize_layout', {'revision': 1, 'products': len(p), 'locations': len(l)})
        except IntegrityError:
            raise ValueError('The recorded layout was initialized concurrently; reload it.') from None
        return 1

    @staticmethod
    def _same_baseline(payload, recorded):
        """Require exact existing master, locations and picking workload; allow new unslotted SKUs."""
        existing = {p['sku']: p for p in recorded['products']}
        incoming = {p['sku']: p for p in payload['products']}
        if any(incoming.get(s) != p for s, p in existing.items()):
            return False
        if any(p['location'] or p.get('current_location') for s, p in incoming.items() if s not in existing):
            return False
        if any(s not in payload['assignment'] for s in incoming):
            return False
        if {l['location_id']: l for l in payload['locations']} != {l['location_id']: l for l in recorded['locations']}:
            return False
        canon = lambda rows: sorted(json.dumps(r, sort_keys=True) for r in rows)
        # Search penalty settings may change, but route geometry cannot silently change.
        ignore = {'move_penalty', 'travel_weight'}
        return (canon(payload['orders']) == canon(recorded['orders']) and
                {k:v for k,v in payload['config'].items() if k not in ignore} ==
                {k:v for k,v in recorded['config'].items() if k not in ignore})

    def save(self, actor, name, payload, base_revision=None):
        restore(payload)
        if not name.strip():
            raise ValueError('Scenario name is required.')
        with self.engine.begin() as conn:
            self._actor(conn, actor, WRITE)
            if base_revision is not None:
                current = self._read_master(conn)
                if not current or current[0] != base_revision or not self._same_baseline(payload, current[1]):
                    raise ValueError('Draft baseline is stale or differs from the recorded layout. Reload and regenerate.')
            sid = conn.execute(insert(scenarios).values(name=name.strip(), payload=payload, base_revision=base_revision,
                       status='draft', created_by=actor, created=now())).inserted_primary_key[0]
            conn.execute(insert(reviews).values(scenario_id=sid, status='draft', actor=actor, notes='', created=now()))
            self._event(conn, actor, 'save_draft', {'scenario_id': sid, 'base_revision': base_revision})
            return sid

    def list(self, actor):
        with self.engine.connect() as conn:
            self._actor(conn, actor, ALL)
            return [dict(r) for r in conn.execute(select(scenarios.c.id, scenarios.c.name, scenarios.c.status,
                       scenarios.c.base_revision, scenarios.c.published_revision, scenarios.c.created).order_by(scenarios.c.id.desc())).mappings()]

    def _scenario(self, conn, sid):
        row = conn.execute(select(scenarios).where(scenarios.c.id == sid)).mappings().first()
        if not row:
            raise ValueError('Unknown scenario.')
        return row

    def load(self, actor, sid):
        with self.engine.connect() as conn:
            self._actor(conn, actor, ALL)
            return dict(self._scenario(conn, sid))

    def history(self, actor, sid):
        with self.engine.connect() as conn:
            self._actor(conn, actor, ALL)
            return [dict(r) for r in conn.execute(select(reviews.c.status, reviews.c.actor, reviews.c.notes,
                       reviews.c.created).where(reviews.c.scenario_id == sid).order_by(reviews.c.id)).mappings()]

    def review(self, actor, sid, status, notes):
        if not notes.strip():
            raise ValueError('Review notes are required.')
        allowed = {'draft': {'reviewed', 'rejected'}, 'reviewed': {'approved', 'rejected'}}
        with self.engine.begin() as conn:
            self._actor(conn, actor, MANAGE if status == 'approved' else WRITE)
            row = self._scenario(conn, sid)
            if status not in allowed.get(row['status'], set()):
                raise ValueError('Invalid review transition.')
            if status == 'approved':
                p,l,o,c,a = restore(row['payload'])
                if not move_plan(p,l,a)['safe']:
                    raise ValueError('A feasible movement plan is required.')
            changed = conn.execute(update(scenarios).where(scenarios.c.id == sid, scenarios.c.status == row['status']).values(status=status))
            if changed.rowcount != 1:
                raise ValueError('Scenario changed; reload it.')
            conn.execute(insert(reviews).values(scenario_id=sid, status=status, actor=actor, notes=notes.strip(), created=now()))
            self._event(conn, actor, 'review_decision', {'scenario_id': sid, 'status': status})

    def publish(self, actor, sid, notes):
        """Record approved placement in this planning DB, never execute a WMS move."""
        if not notes.strip():
            raise ValueError('Publication confirmation notes are required.')
        with self.engine.begin() as conn:
            self._actor(conn, actor, MANAGE)
            row = self._scenario(conn, sid)
            if row['status'] != 'approved' or row['published_revision'] is not None or row['base_revision'] is None:
                raise ValueError('Only an approved, unpublished, revision-bound scenario may be recorded.')
            current = self._read_master(conn)
            if not current or current[0] != row['base_revision'] or not self._same_baseline(row['payload'], current[1]):
                raise ValueError('Recorded layout changed; regenerate and approve a fresh scenario.')
            p,l,o,c,a = restore(row['payload'])
            plan = move_plan(p,l,a)
            if not plan['safe']:
                raise ValueError('The movement plan is not feasible.')
            rev = current[0]+1
            changed = conn.execute(update(master).where(master.c.id == 1, master.c.revision == current[0])
                                   .values(revision=rev, config=asdict(c), updated_at=now()))
            if changed.rowcount != 1:
                raise ValueError('Recorded layout changed concurrently; reload.')
            inv = {loc: sku for sku,loc in a.items()}
            pp = [replace(x, location=a[x.sku], current_location=a[x.sku]) for x in p]
            ll = [replace(x, current_sku=inv.get(x.location_id,'')) for x in l]
            self._write_master(conn, snapshot(pp,ll,o,c,a))
            changed = conn.execute(update(scenarios).where(scenarios.c.id == sid, scenarios.c.published_revision.is_(None)).values(published_revision=rev))
            if changed.rowcount != 1:
                raise ValueError('Scenario already recorded.')
            if plan['steps']:
                conn.execute(insert(moves), [{'scenario_id': sid, 'revision': rev, 'step': x['step'], 'sku': x['sku'],
                         'source': x['source'], 'destination': x['destination'], 'actor': actor, 'created': now()} for x in plan['steps']])
            self._event(conn, actor, 'record_approved_layout', {'scenario_id': sid, 'revision': rev, 'notes': notes.strip()})
            return rev

    def audit_log(self, actor):
        with self.engine.connect() as conn:
            self._actor(conn, actor, MANAGE)
            return [dict(r) for r in conn.execute(select(audit).order_by(audit.c.id.desc()).limit(200)).mappings()]

    def relocation_history(self, actor):
        with self.engine.connect() as conn:
            self._actor(conn, actor, ALL)
            return [dict(r) for r in conn.execute(select(moves).order_by(moves.c.id.desc()).limit(1000)).mappings()]
