import unittest
from src.models import Product, Location, OrderLine, Config
from src.scalable_optimizer import optimize_warehouse, chronological_split
from src.sample_data import warehouse_sample
from src.validation import validate


class WarehouseOptimizerTests(unittest.TestCase):
    def test_directional_swap_and_lock(self):
        l=[Location(f'L{i}','Z','A',i+1,1,i) for i in range(3)]
        p=[Product('chips','Chips','Chips','Z',2,40,30,20,support=.1,crushability=1,max_top_kg=1,location='L0'),
           Product('water','Water','Water','Z',20,40,30,20,support=1,crushability=0,max_top_kg=40,location='L1')]
        o=[OrderLine('2026-09-01','O','A',x.sku,2,'Z') for x in p]
        r=optimize_warehouse(p,l,o,Config(aisle_order='A',move_penalty=0),moves_per_zone=2)
        self.assertLess(r['zones'][0]['objective_after'],r['zones'][0]['objective_before'])
        self.assertTrue(r['plan']['safe'])
        self.assertFalse(validate(p,l,o,r['assignment']))
        for x in p: x.locked=True
        r=optimize_warehouse(p,l,o,moves_per_zone=2)
        self.assertEqual(r['products_moved'],0)
        self.assertIsNone(r['holdout_sequence_before'])

    def test_full_warehouse_bounded(self):
        p,l,o,c=warehouse_sample()
        train,held=chronological_split(o)
        self.assertEqual(len(train)+len(held),len(o))
        self.assertLess(max(x.date for x in train),min(x.date for x in held))
        r=optimize_warehouse(p,l,o,c,moves_per_zone=10)
        self.assertEqual(len(r['assignment']),5000)
        self.assertEqual(len(r['zones']),5)
        self.assertEqual(r['holdout_lines'],len(held))
        self.assertTrue(all(z['moved']<=10 and z['objective_after']<=z['objective_before']+1e-8 for z in r['zones']))
        self.assertTrue(r['plan']['safe'])
        self.assertFalse(validate(p,l,o,r['assignment']))
        self.assertGreater(r['products_moved'],0)

    def test_3d_training_guard_and_diagnostic(self):
        from src.sample_data import pallet_stress_sample
        from src.pallet_builder import compare_pallets
        p,l,o,c=pallet_stress_sample()
        base={x.sku:x.location for x in p}
        r=optimize_warehouse(p,l,o,c,pallet_guard=True)
        self.assertGreater(r['products_moved'],0)
        self.assertGreater(r['zones'][0]['3d_training_accepts'],0)
        q=compare_pallets(p,l,o,base,r['assignment'],diagnostic_only=True)
        self.assertTrue(q['diagnostic_only'])
        self.assertEqual(q['totals']['current']['placement_exceptions'],9)
        self.assertEqual(q['totals']['proposed']['placement_exceptions'],0)
        # More cases can be placed but more side switches are modeled. Strict
        # movement mode deliberately rejects that tradeoff.
        strict=optimize_warehouse(p,l,o,c,pallet_guard=True,strict_side_switches=True)
        self.assertEqual(strict['products_moved'],0)
