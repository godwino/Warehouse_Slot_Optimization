"""Descriptive observed pilot measurements, distinct from simulated estimates."""
import csv
import io
from collections import defaultdict
from math import isfinite

FIELDS=('phase','zone','shift_id','assignments','shipped_cases','damaged_cases','pick_minutes',
        'rehandled_cases','pallet_rebuilds','replenishment_minutes')
COUNTS=('assignments','shipped_cases','damaged_cases','rehandled_cases','pallet_rebuilds')
TIMES=('pick_minutes','replenishment_minutes')


def template():
    return ','.join(FIELDS)+'\n'


def summarize_pilot(text):
    reader=csv.DictReader(io.StringIO(text.lstrip('\ufeff')))
    if tuple(reader.fieldnames or ())!=FIELDS:
        raise ValueError('CSV headers must match the pilot template exactly.')
    groups=defaultdict(lambda:dict.fromkeys(COUNTS+TIMES,0.))
    seen=set()
    for i,row in enumerate(reader,2):
        if None in row or any(row.get(k) is None for k in FIELDS):
            raise ValueError(f'Row {i}: missing or extra CSV fields.')
        phase,zone,shift=(row[k].strip() for k in FIELDS[:3])
        if phase not in ('before','after') or not zone or not shift or (phase,zone,shift) in seen:
            raise ValueError(f'Row {i}: phase must be before/after, with a unique zone/shift ID per phase.')
        seen.add((phase,zone,shift))
        try:
            values={k:float(row[k]) for k in COUNTS+TIMES}
        except (TypeError,ValueError):
            raise ValueError(f'Row {i}: invalid measurement.') from None
        if any(not isfinite(v) or v<0 for v in values.values()) or any(not values[k].is_integer() for k in COUNTS):
            raise ValueError(f'Row {i}: counts must be nonnegative integers and time nonnegative finite.')
        if not values['assignments'] or not values['shipped_cases'] or values['damaged_cases']>values['shipped_cases'] or values['rehandled_cases']>values['shipped_cases']:
            raise ValueError(f'Row {i}: positive exposure and valid damaged/rehandled case counts required.')
        for key,v in values.items(): groups[(zone,phase)][key]+=v
    if not groups: raise ValueError('No observations found.')
    result=[]
    for (zone,phase),v in sorted(groups.items()):
        result.append({'zone':zone,'phase':phase,**v,'shifts':sum(z==zone and p==phase for p,z,_ in seen),
                       'damage_per_1000_cases':1000*v['damaged_cases']/v['shipped_cases'],
                       'rehandled_per_1000_cases':1000*v['rehandled_cases']/v['shipped_cases'],
                       'pick_minutes_per_assignment':v['pick_minutes']/v['assignments'],
                       'rebuilds_per_100_assignments':100*v['pallet_rebuilds']/v['assignments'],
                       'replenishment_minutes_per_1000_cases':1000*v['replenishment_minutes']/v['shipped_cases']})
    return result
