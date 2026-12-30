"""Deterministic synthetic Zone 1 pilot; values are illustrative, not specifications."""
import random
from .models import Product, Location, OrderLine, Config

def sample(config=None, seed=42):
    c=config or Config(); rng=random.Random(seed)
    if len(c.aisle_order.split(',')) != len(set(c.aisle_order.split(','))): raise ValueError('Aisle names must be unique')
    locations=[Location(f'{a}-{b:02d}', 'Zone 1', a,b,1,i*(c.end_number-c.start_number+1)+b-c.start_number)
               for i,a in enumerate(c.aisle_order.split(',')) for b in range(c.start_number,c.end_number+1)]
    if len(locations)<63: raise ValueError('Demo requires at least 63 slots')
    families=[('Vinegar',12,0.9,0.15,'rigid jug'),('Water',15,0.85,0.2,'shrink wrap'),('Pepsi',11,0.75,0.25,'tray'),('Juice',12,0.7,0.3,'carton'),('Great Value cola',14,0.8,0.2,'tray'),('Rice',18,0.9,0.1,'bag'),('Chips',2,0.1,0.95,'fragile carton')]
    variants=['Original','Family Pack','Classic','Large Pack','Value Pack','Premium','Regular','Bulk','Select']
    products=[]
    indices=list(range(63)); rng.shuffle(indices)
    for i in range(63):
        name,w,s,cr,pack=families[i%7]
        products.append(Product(f'G{i+1:03d}',f'{name} {variants[i//7]}',name,'Zone 1',w,40,30,28,pack,s,cr,3 if cr>.8 else 35,locations[indices[i]].location_id,i<2,0,4))
    locations[-1].locked=True
    orders=[]
    for day in range(30):
        for j in range(8):
            aid=f'A{day:02d}-{j:02d}'
            chosen=rng.sample(products,10)
            for p in chosen: orders.append(OrderLine(f'2026-09-{day+1:02d}',f'O{day:02d}-{j//2:02d}',aid,p.sku,rng.randint(1,4),'Zone 1'))
    return products,locations,orders


def warehouse_sample(seed=42):
    """5,000 synthetic SKUs, five zones, explicit within-zone routes and vacancies.

    Aisle names, stock, ratings and order patterns are fabricated for testing only.
    """
    rng = random.Random(seed)
    families = [
        [('Water', 15, 40, 30, 25, .85, .2, 'shrink wrap'), ('Vinegar', 12, 35, 25, 30, .8, .2, 'rigid jug'), ('Rice', 18, 50, 30, 15, .85, .15, 'bag'), ('Chips', 2, 50, 40, 40, .15, .9, 'fragile carton')],
        [('Juice', 12, 40, 30, 25, .75, .25, 'carton'), ('Pop', 14, 40, 30, 22, .8, .2, 'tray'), ('Cereal', 4, 45, 35, 35, .25, .8, 'fragile carton')],
        [('Canned vegetables', 14, 35, 25, 20, .9, .1, 'tray'), ('Canned beans', 12, 35, 25, 22, .9, .1, 'carton'), ('Canned soup', 11, 36, 27, 21, .85, .15, 'carton')],
        [('Detergent', 18, 40, 30, 35, .8, .25, 'rigid jug'), ('Cleaner', 12, 36, 28, 30, .7, .3, 'carton'), ('Tissue', 3, 45, 35, 38, .25, .7, 'carton')],
        [('Dog food', 20, 56, 38, 16, .75, .25, 'bag'), ('Cat food', 13, 36, 26, 22, .85, .15, 'tray'), ('Pet supplies', 5, 40, 30, 30, .5, .5, 'carton')],
    ]
    products, locations, orders, aisles = [], [], [], []
    for zone_number, family in enumerate(families, 1):
        zone = f'Zone {zone_number}'
        names = [f'Z{zone_number}-A{i:02d}' for i in range(1, 23)]
        aisles.extend(names)
        zone_locations = [
            Location(f'{aisle}-{bay:02d}', zone, aisle, bay, 1, i*48+bay-1)
            for i, aisle in enumerate(names) for bay in range(1, 49)
        ]
        locations.extend(zone_locations)
        occupied = rng.sample(zone_locations, 1000)
        zone_products = []
        for i, loc in enumerate(occupied):
            name, weight, length, width, height, support, crush, packaging = rng.choice(family)
            sku = f'W{zone_number}-{i+1:04d}'
            p = Product(sku, f'{name} variety {i+1:04d}', name, zone,
                        round(weight*rng.uniform(.85, 1.15), 2),
                        round(length*rng.uniform(.92, 1.08), 1),
                        round(width*rng.uniform(.92, 1.08), 1),
                        round(height*rng.uniform(.92, 1.08), 1),
                        packaging, support, crush, 3 if crush > .7 else 30,
                        loc.location_id, locked=i < 5, required_stock=4)
            zone_products.append(p)
        products.extend(zone_products)
        for day in range(1, 31):
            for j in range(8):
                assignment = f'Z{zone_number}-{day:02d}-{j:02d}'
                for p in rng.sample(zone_products, 12):
                    orders.append(OrderLine(f'2026-09-{day:02d}', assignment,
                                            assignment, p.sku, rng.randint(1, 4), zone))
    return products, locations, orders, Config(aisle_order=','.join(aisles))


def pallet_stress_sample():
    """Deliberately constructed, two-SKU sequence stress test, not historical data."""
    locations=[Location(f'D3-{i:02d}','Zone 1','D3',i,1,i-1) for i in range(1,7)]
    products=[
        Product('DEMO-CHIPS','Demo fragile chips','Chips','Zone 1',2.,40.,30.,20.,
                'fragile carton',.1,.95,0.,'D3-02',required_stock=9),
        Product('DEMO-WATER','Demo bottled water','Water','Zone 1',15.,40.,30.,20.,
                'shrink wrap',.9,.1,35.,'D3-04',required_stock=9),
    ]
    orders=[]
    for day in range(1,6):
        for p in products:
            orders.append(OrderLine(f'2026-09-{day:02d}',f'O{day}',f'A{day}',p.sku,9,'Zone 1'))
    return products,locations,orders,Config(aisle_order='D3',start_number=1,end_number=6)
