import unittest
from dataclasses import replace
from src.models import Product, Location
from src.new_product import place_new, dimension_match
from src.sample_data import warehouse_sample
from src.validation import validate


class NewProductTests(unittest.TestCase):
    def setUp(self):
        self.l = [Location(f'L{i}', 'Z', 'A', i+1, 1, i) for i in range(7)]
        self.new = Product('NEW', 'Juice', 'Juice', 'Z', 12, 40, 30, 25,
                           support=.8, crushability=.2, max_top_kg=30)
        self.p = [
            replace(self.new, sku='match1', location='L3'),
            replace(self.new, sku='match2', location='L5'),
            Product('fragile', 'Chips', 'Chips', 'Z', 2, 50, 40, 45,
                    support=.1, crushability=.95, max_top_kg=1, location='L0'),
            Product('heavy', 'Water', 'Water', 'Z', 25, 50, 40, 40,
                    support=.9, crushability=.1, max_top_kg=30, location='L2'),
        ]

    def test_dimensions_and_direction(self):
        self.assertEqual(dimension_match(self.new, replace(self.new, length_cm=30, width_cm=40)), 1)
        r = place_new(self.new, self.p, self.l, [], max_depth=0)
        top = r['options'][0]
        self.assertEqual(top['location'], 'L4')
        self.assertEqual({n['sku'] for n in top['neighbors']}, {'match1', 'match2'})
        self.assertGreater(top['score'], next(x['score'] for x in r['options'] if x['location']=='L1'))
        self.assertFalse(validate(self.p+[self.new], self.l, assignment=top['assignment']))

    def test_reject_unsafe_and_locked(self):
        self.l[4].locked = True
        self.l[1].rack_load_limit_kg = 1
        r = place_new(self.new, self.p, self.l, [], max_depth=0)
        self.assertNotIn('L4', {x['location'] for x in r['options']})
        self.assertNotIn('L1', {x['location'] for x in r['options']})
        self.assertFalse(place_new(replace(self.new, height_cm=500), self.p, self.l, [])['options'])
        self.assertFalse(place_new(replace(self.new, zone='wrong'), self.p, self.l, [])['options'])

    def test_full_and_no_history(self):
        full = [replace(self.new, sku=str(i), location=l.location_id) for i,l in enumerate(self.l)]
        self.assertFalse(place_new(self.new, full, self.l, [])['options'])
        r = place_new(self.new, [], self.l, [], max_depth=0)
        self.assertEqual(r['options'][0]['components']['dimensions'], .5)
        self.assertEqual(r['options'][0]['components']['frequency_route'], .5)

    def test_warehouse_scale(self):
        p, l, o, c = warehouse_sample()
        self.assertEqual(len(p), 5000)
        self.assertEqual(len({x.zone for x in p}), 5)
        self.assertFalse(validate(p, l, o))
        new = replace(self.new, zone='Zone 2', required_stock=4)
        r = place_new(new,p,l,o,c,max_depth=1)
        self.assertEqual(r['direct_checks'], 1056)
        self.assertTrue(r['options'])
        self.assertTrue(all(x['location'].startswith('Z2-') for x in r['options']))
        self.assertFalse(validate(p+[new],l,o,r['options'][0]['assignment']))
        self.assertTrue(r['options'][0]['plan']['safe'])
