"""Streamlit workflow for durable planning records and basic application access."""
import os
import time
from pathlib import Path
import pandas as pd
import streamlit as st
from streamlit.errors import StreamlitSecretNotFoundError
from src.database import WarehouseDatabase, connect_url, normalize_name, WRITE, MANAGE, ROLES
from src.persistence import restore, snapshot
from sqlalchemy.exc import SQLAlchemyError

ROOT = Path(__file__).resolve().parents[1]


def setting(key, default=None):
    if key in os.environ:
        return os.environ[key]
    try:
        return st.secrets.get(key, default)
    except (FileNotFoundError, StreamlitSecretNotFoundError):
        return default


@st.cache_resource
def get_database(url, demo):
    return WarehouseDatabase(url, demo=demo)


def load_session(payload, revision=None):
    st.session_state.dataset = restore(payload)
    st.session_state.db_revision = revision
    for key in ('placement', 'result', 'pallet_visual', 'pallet_comparison'):
        st.session_state.pop(key, None)


def setup_database():
    try:
        url = setting('SMARTSLOT_DATABASE_URL')
        require_login = bool(url) or str(setting('SMARTSLOT_REQUIRE_LOGIN', 'false')).lower() in ('1','true','yes')
        path = Path(setting('SMARTSLOT_SQLITE_PATH', ROOT / 'data' / 'smartslot.sqlite3'))
        if not url:
            path.parent.mkdir(parents=True, exist_ok=True)
        connection = connect_url(url, path)
        database = get_database(connection, not require_login)
        if not require_login and database.has_users():
            # Never expose an already-authenticated local database as an anonymous demo.
            database = get_database(connection, False)
            require_login = True
        if require_login and not database.has_users():
            username = setting('SMARTSLOT_ADMIN_USERNAME')
            password = setting('SMARTSLOT_ADMIN_PASSWORD')
            if not username or not password:
                st.error('Database is configured but no administrator exists. Set the bootstrap username and password in private deployment secrets.')
                st.stop()
            database.bootstrap_admin(username, password)
        return database, require_login
    except (SQLAlchemyError, ValueError, OSError):
        st.error('The planning database could not be initialized. Verify the private connection settings and database permissions. No fallback database was selected.')
        st.stop()


def authenticate_ui(database, require_login):
    if not require_login:
        st.sidebar.warning('Local/demo database: no login. Use synthetic data only.')
        return 'demo', 'admin'
    actor = st.session_state.get('db_actor')
    role = database.role(actor) if actor else None
    if role and time.time() - st.session_state.get('db_login_time', 0) < 3600:
        st.sidebar.caption(f'Signed in: {actor} · {role}')
        if st.sidebar.button('Sign out'):
            st.session_state.clear()
            st.rerun()
        return actor, role
    if actor:
        st.session_state.clear()
    st.subheader('Sign in to SmartSlot')
    st.caption('Authorized accounts only. Contact your administrator for access.')
    if time.time() < st.session_state.get('db_next_attempt', 0):
        st.warning('Please wait before trying again.')
        st.stop()
    with st.form('db_login'):
        username = st.text_input('Username')
        password = st.text_input('Password', type='password')
        submitted = st.form_submit_button('Sign in')
    if submitted:
        if database.authenticate(username, password):
            st.session_state.clear()
            st.session_state.db_actor = normalize_name(username)
            st.session_state.db_login_time = time.time()
            st.rerun()
        else:
            failures = st.session_state.get('db_failures', 0) + 1
            st.session_state.db_failures = failures
            st.session_state.db_next_attempt = time.time() + min(30, 2 ** min(failures, 5))
            st.error('Invalid sign-in.')
    st.stop()


def show_database(database, actor, role, dataset):
    p,l,o,c,a = dataset
    st.subheader('Warehouse database')
    st.caption('PostgreSQL persists records across app restarts. Local SQLite is suitable for demos, not hosted durability.')
    st.write(f'Backend: **{database.engine.dialect.name}**')
    try:
        recorded = database.read_master(actor)
        if recorded:
            rev, payload = recorded
            aa,bb,cc,_,_ = restore(payload)
            cols = st.columns(4)
            for col, label, value in zip(cols, ('Recorded revision', 'SKUs', 'Pick faces', 'Order lines'), (rev,len(aa),len(bb),len(cc))):
                col.metric(label, f'{value:,}')
            if st.button('Load recorded warehouse layout'):
                load_session(payload, rev)
                st.rerun()
            st.caption(f"Active working revision: {st.session_state.get('db_revision') or 'standalone demo / imported data'}")
            st.write('Recorded SKU master')
            st.dataframe(pd.DataFrame(payload['products'])[['sku','description','zone','weight_kg','length_cm','width_cm','height_cm','location']])
            st.write('Recorded slot assignments')
            st.dataframe(pd.DataFrame(list(payload['assignment'].items()),columns=['SKU','Location']))
            st.write('Recorded relocation history (latest 1,000 steps)')
            st.dataframe(database.relocation_history(actor))
        else:
            st.info('No warehouse master has been initialized. Load synthetic data or an authorized baseline CSV bundle first.')
            if role == 'admin':
                confirmed = st.checkbox('I confirm this is the recorded baseline, not a proposed layout, and I am authorized to store it.')
                if st.button('Initialize recorded warehouse', disabled=not confirmed):
                    rev = database.initialize_master(actor, snapshot(p,l,o,c,a))
                    st.session_state.db_revision = rev
                    st.rerun()
        if role in MANAGE:
            st.write('Audit history (latest 200 events)')
            st.dataframe(database.audit_log(actor))
        if role == 'admin' and not database.demo:
            st.subheader('Manage access')
            st.dataframe(database.list_users(actor))
            with st.form('create_account', clear_on_submit=True):
                username = st.text_input('New username')
                password = st.text_input('Initial password (minimum 12 characters)', type='password')
                new_role = st.selectbox('Role', list(ROLES))
                if st.form_submit_button('Create account'):
                    database.create_user(actor, username, password, new_role)
                    st.success('Account created.')
                    st.rerun()
            accounts = [x['username'] for x in database.list_users(actor) if x['username'] != actor]
            if accounts:
                username = st.selectbox('Account', accounts)
                action = st.radio('Account status', ['Disable','Enable'], horizontal=True)
                if st.button('Change account status'):
                    database.set_user_enabled(actor, username, action == 'Enable')
                    st.rerun()
    except (ValueError, PermissionError) as e:
        st.error(str(e))
    except SQLAlchemyError:
        st.error('Database operation failed; no partial transaction was committed.')


def show_qa_database(database, actor, role, dataset):
    import json
    from src.movement import move_plan
    p,l,o,c,a = dataset
    plan = move_plan(p,l,a)
    st.info('Approval records a planning decision. Recording an approved layout updates this database only; it never executes warehouse moves or changes WMS.')
    if not plan['safe']:
        st.error('; '.join(plan['errors']))
    st.dataframe(plan['steps'])
    st.download_button('Download action list', pd.DataFrame(plan['steps']).to_csv(index=False), 'move_plan.csv')
    name = st.text_input('Scenario name', 'QA candidate')
    try:
        revision = st.session_state.get('db_revision')
        st.caption(f"Draft baseline: recorded revision {revision}" if revision else 'Standalone scenario: reviewable, but cannot update the recorded warehouse.')
        if st.button('Save immutable draft', disabled=role not in WRITE):
            database.save(actor,name,snapshot(p,l,o,c,a),revision)
            st.success('Draft saved.')
        choices = database.list(actor)
        if not choices:
            return
        item = st.selectbox('Saved scenario',choices,format_func=lambda x: f"{x['id']}: {x['name']} | {x['status']}")
        sid = item['id']
        row = database.load(actor,sid)
        st.download_button('Export selected scenario JSON',json.dumps(row['payload'],indent=2),'scenario.json')
        if st.button('Load selected scenario'):
            load_session(row['payload'], row['base_revision'])
            st.rerun()
        st.write(f"Status: **{row['status']}**")
        st.dataframe(database.history(actor,sid))
        transitions = {'draft': ['reviewed','rejected'], 'reviewed': ['approved','rejected']}.get(row['status'],[])
        if role not in MANAGE:
            transitions = [s for s in transitions if s != 'approved']
        if role in WRITE and transitions:
            with st.form('review'):
                status = st.selectbox('Next review state',transitions)
                notes = st.text_area('Review notes')
                if st.form_submit_button('Record decision'):
                    database.review(actor,sid,status,notes)
                    st.rerun()
        if role in MANAGE and row['status'] == 'approved' and row['base_revision'] is not None and row['published_revision'] is None:
            st.warning('Only record after QA/Operations independently verify the approved placement and confirm the recorded layout is accurate. No physical moves are executed here.')
            confirm = st.checkbox('I confirm this approved planning layout is ready to be recorded.')
            notes = st.text_area('Publication confirmation notes')
            if st.button('Record approved layout in database', disabled=not confirm or not notes.strip()):
                new_revision = database.publish(actor,sid,notes)
                current = database.read_master(actor)
                load_session(current[1],new_revision)
                st.rerun()
        elif row['published_revision']:
            st.success(f"Recorded as revision {row['published_revision']}.")
    except (ValueError, PermissionError) as e:
        st.error(str(e))
    except SQLAlchemyError:
        st.error('Database operation failed; no partial transaction was committed.')
