import unittest
from dataclasses import replace
from src.models import Product,Location,OrderLine
from src.pallet_builder import PalletConfig,build_pallet,compare_pallets,business_impact,overlap
from src.pilot_metrics import template,summarize_pilot


class PalletTests(unittest.TestCase):
    def setUp(self):
        self.p=[Product('base','Base','Grocery','Z',10,30,40,20,support=1,max_top_kg=15,location='L0')]
        self.l=[Location('L0','Z','A',1,1,0),Location('L1','Z','A',2,1,1)]
        self.a={'base':'L0'}
        self.o=[OrderLine('2026-01-01','O','A','base',3,'Z')]

    def test_cumulative_load(self):
        cfg=PalletConfig(length_cm=30,width_cm=40,height_cm=60,max_weight_kg=100)
        r=build_pallet(self.o,self.p,self.l,self.a,cfg)
        self.assertEqual(r['placed_cases'],2)
        self.assertEqual(r['placement_exceptions'],1)
        self.assertEqual(r['boxes'][0]['load_above'],10)
        self.assertEqual(r['boxes'][1]['z'],20)
        self.assertEqual(r['requested_cases'],r['placed_cases']+r['placement_exceptions']+r['unattempted_cases'])

    def test_support_and_nonoverlap(self):
        self.p[0].max_top_kg=5
        top=Product('top','Wide case','Grocery','Z',8,60,40,20,support=1,max_top_kg=0,location='L1')
        o=[replace(self.o[0],qty=2),replace(self.o[0],sku='top',qty=1)]
        p=self.p+[top];a={**self.a,'top':'L1'}
        cfg=PalletConfig(length_cm=60,width_cm=40,height_cm=40,max_weight_kg=100)
        r=build_pallet(o,p,self.l,a,cfg)
        self.assertEqual(r['placed_cases'],3)
        self.assertEqual(sorted(b['load_above'] for b in r['boxes']),[0,4,4])
        for i,b in enumerate(r['boxes']):
            self.assertLessEqual(b['x']+b['length'],cfg.length_cm+1e-6)
            self.assertLessEqual(b['y']+b['width'],cfg.width_cm+1e-6)
            self.assertLessEqual(b['z']+b['height'],cfg.height_cm+1e-6)
            for e in r['boxes'][i+1:]:
                self.assertFalse(all(overlap(b[k],b[k]+b[d],e[k],e[k]+e[d])>1e-6 for k,d in [('x','length'),('y','width'),('z','height')]))
        top.weight_kg=12
        self.assertEqual(build_pallet(o,p,self.l,a,cfg)['placed_cases'],2)

    def test_orientation_and_limits(self):
        cfg=PalletConfig(length_cm=40,width_cm=30,height_cm=20,max_weight_kg=100,max_cases=1)
        self.assertEqual(build_pallet(self.o,self.p,self.l,self.a,cfg)['placed_cases'],0)
        self.p[0].allowed_orientations='front|rotate'
        r=build_pallet(self.o,self.p,self.l,self.a,cfg)
        self.assertEqual(r['placed_cases'],1)
        self.assertEqual(r['unattempted_cases'],2)
        self.assertLessEqual(r['utilization'],1)

    def test_paired_identical_and_business(self):
        comparison=compare_pallets(self.p,self.l,self.o,self.a,self.a,max_per_zone=1)
        self.assertEqual(comparison['totals']['current'],comparison['totals']['proposed'])
        self.assertEqual(comparison['assignments'],1)
        self.assertEqual(business_impact(comparison,10000,30,2,15)['first_year_net_modeled_value'],-15)
        self.assertEqual(len(comparison['workload_sha256']),64)

    def test_pilot_rates(self):
        data=template()+'before,Zone 1,S1,10,1000,5,300,20,2,60\nafter,Zone 1,S2,12,1200,3,300,12,1,60\n'
        rows=summarize_pilot(data)
        self.assertEqual(next(x for x in rows if x['phase']=='before')['damage_per_1000_cases'],5)
        self.assertEqual(next(x for x in rows if x['phase']=='after')['damage_per_1000_cases'],2.5)
        with self.assertRaises(ValueError):
            summarize_pilot(template()+'before,Z,S,1,2,3,1,0,0,0\n')
