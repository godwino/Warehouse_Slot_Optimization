import unittest
from pathlib import Path
from streamlit.testing.v1 import AppTest

APP = str(Path(__file__).resolve().parents[1] / 'app' / 'streamlit_app.py')


class InterfaceTests(unittest.TestCase):
    def test_all_sections_render(self):
        at = AppTest.from_file(APP, default_timeout=30).run()
        for page in ['Overview', 'Place a New Product', 'Improve Existing Positions',
                     'Follow a Sample Assignment', 'QA Review and Move Plan',
                     'Data and Validation', 'Stakeholder Brief']:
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
