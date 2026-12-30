import unittest
import tempfile
from unittest.mock import patch
from pathlib import Path
from streamlit.testing.v1 import AppTest

APP = str(Path(__file__).resolve().parents[1] / 'app' / 'streamlit_app.py')


class InterfaceTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.env = patch.dict('os.environ', {'SMARTSLOT_SQLITE_PATH': str(Path(self.tmp.name)/'db.sqlite3'),
                                              'SMARTSLOT_DATABASE_URL': '', 'SMARTSLOT_REQUIRE_LOGIN': 'false'})
        self.env.start()
    def tearDown(self):
        self.env.stop()
        self.tmp.cleanup()

    def test_all_sections_render(self):
        at = AppTest.from_file(APP, default_timeout=30).run()
        for page in ['Overview', 'Place a New Product', 'Improve Existing Positions',
                     'Follow a Sample Assignment', '3D Pallet Builder', 'Executive Dashboard', 'Observed Pilot Results', 'QA Review and Move Plan',
                     'Data and Validation', 'Warehouse Database', 'Stakeholder Brief']:
            with self.subTest(page=page):
                at.sidebar.radio[0].set_value(page).run()
                self.assertEqual(list(at.exception), [])

    def test_new_product_form(self):
        at = AppTest.from_file(APP, default_timeout=30).run()
        at.sidebar.radio[0].set_value('Place a New Product').run()
        at.checkbox[0].check()
        at.button[0].click().run()
        self.assertEqual(list(at.exception), [])
        self.assertTrue(any(m.label == 'Recommended pick face' for m in at.metric))
        self.assertTrue(at.session_state.placement[1]['options'])
        at.run()
        self.assertEqual(list(at.exception), [])
        self.assertTrue(any(m.label == 'Recommended pick face' for m in at.metric))
        next(b for b in at.button if b.label == 'Use as draft scenario').click().run()
        self.assertEqual(list(at.exception), [])
        p, l, o, c, a = at.session_state.dataset
        self.assertIn('NEW-001', a)
        self.assertEqual(len(p), 64)

    def test_warehouse_scale_form(self):
        at = AppTest.from_file(APP, default_timeout=30).run()
        at.sidebar.radio[0].set_value('Data and Validation').run()
        next(b for b in at.button if b.label == 'Load 5,000-SKU synthetic warehouse').click().run()
        self.assertEqual(list(at.exception), [])
        self.assertEqual(len(at.session_state.dataset[0]), 5000)
        at.sidebar.radio[0].set_value('Place a New Product').run()
        next(s for s in at.selectbox if s.label == 'Approved zone').set_value('Zone 2')
        at.checkbox[0].check()
        at.button[0].click().run()
        self.assertEqual(list(at.exception), [])
        self.assertTrue(at.session_state.placement[1]['options'])
        self.assertTrue(at.session_state.placement[1]['options'][0]['location'].startswith('Z2-'))

    def test_recorded_database_ui(self):
        at = AppTest.from_file(APP, default_timeout=30).run()
        at.sidebar.radio[0].set_value('Warehouse Database').run()
        at.checkbox[0].check().run()
        next(b for b in at.button if b.label == 'Initialize recorded warehouse').click().run()
        self.assertEqual(list(at.exception),[])
        self.assertTrue(any(m.label == 'Recorded revision' for m in at.metric))
        self.assertEqual(at.session_state.db_revision,1)
        at.sidebar.radio[0].set_value('Place a New Product').run()
        at.checkbox[0].check()
        at.button[0].click().run()
        next(b for b in at.button if b.label == 'Use as draft scenario').click().run()
        at.sidebar.radio[0].set_value('QA Review and Move Plan').run()
        next(b for b in at.button if b.label == 'Save immutable draft').click().run()
        self.assertEqual(list(at.exception),[])
        at.text_area[0].set_value('QA verified')
        next(b for b in at.button if b.label == 'Record decision').click().run()
        at.text_area[0].set_value('Manager verified')
        next(b for b in at.button if b.label == 'Record decision').click().run()
        next(c for c in at.checkbox if 'approved planning layout' in c.label).check()
        next(t for t in at.text_area if 'Publication' in t.label).set_value('Recorded layout confirmed').run()
        next(b for b in at.button if b.label == 'Record approved layout in database').click().run()
        self.assertEqual(list(at.exception),[])
        self.assertEqual(at.session_state.db_revision,2)
        self.assertEqual(len(at.session_state.dataset[0]),64)

    def test_authenticated_mode_gate(self):
        with patch.dict('os.environ', {'SMARTSLOT_REQUIRE_LOGIN':'true',
                         'SMARTSLOT_ADMIN_USERNAME':'admin',
                         'SMARTSLOT_ADMIN_PASSWORD':'test-only-login-passphrase'}):
            at = AppTest.from_file(APP, default_timeout=30).run()
            self.assertEqual(list(at.exception),[])
            self.assertFalse(at.sidebar.radio)
            next(t for t in at.text_input if t.label == 'Username').set_value('admin')
            next(t for t in at.text_input if t.label == 'Password').set_value('test-only-login-passphrase')
            next(b for b in at.button if b.label == 'Sign in').click().run()
            self.assertEqual(list(at.exception),[])
            self.assertTrue(at.sidebar.radio)
            self.assertEqual(at.session_state.db_actor,'admin')

    def test_optimizer_and_visual_evaluation(self):
        at = AppTest.from_file(APP, default_timeout=45).run()
        at.sidebar.radio[0].set_value('Data and Validation').run()
        next(b for b in at.button if b.label == 'Load 5,000-SKU synthetic warehouse').click().run()
        at.sidebar.radio[0].set_value('Improve Existing Positions').run()
        next(b for b in at.button if b.label == 'Find feasible improvements').click().run()
        self.assertEqual(list(at.exception),[])
        _,r=at.session_state.result
        self.assertEqual(len(r['assignment']),5000)
        self.assertTrue(r['plan']['safe'])
        at.sidebar.radio[0].set_value('3D Pallet Builder').run()
        next(b for b in at.button if b.label == 'Simulate current and proposed pallets').click().run()
        self.assertEqual(list(at.exception),[])
        self.assertEqual(at.session_state.pallet_visual[-1]['requested_cases'],at.session_state.pallet_visual[-2]['requested_cases'])
        at.sidebar.radio[0].set_value('Executive Dashboard').run()
        next(s for s in at.slider if s.label == 'Evaluation assignments per zone').set_value(2)
        next(b for b in at.button if b.label == 'Run paired evaluation').click().run()
        self.assertEqual(list(at.exception),[])
        report=at.session_state.pallet_comparison[1]
        self.assertEqual(report['assignments'],10)
        self.assertEqual(report['totals']['current']['requested_cases'],report['totals']['proposed']['requested_cases'])
