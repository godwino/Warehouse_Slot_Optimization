"""Sequential upright 3D placement heuristic for synthetic decision support.

Models axis-aligned case geometry, full planar support and cumulative vertical
load under simplifying assumptions. It cannot certify real-world pallet safety,
ergonomic reach, dynamic loads, packaging tolerances, friction or wrapping.
"""
from dataclasses import dataclass, asdict
from math import isfinite
from collections import defaultdict
import hashlib
import json
from .scalable_optimizer import chronological_split

EPS = 1e-6
SIDES = ('front','left','right','back')


@dataclass(frozen=True)
class PalletConfig:
    length_cm: float = 121.92
    width_cm: float = 101.60
    height_cm: float = 150.0
    max_weight_kg: float = 500.
    preferred_side: str = 'front'
    reach_proxy_cm: float = 65.
    case_seconds: float = 5.
    side_switch_seconds: float = 3.
    exception_seconds: float = 15.
    max_cases: int = 200
    max_candidates: int = 450

    def validate(self):
        if any(not isfinite(v) or v <= 0 for v in (self.length_cm,self.width_cm,self.height_cm,self.max_weight_kg,self.reach_proxy_cm)):
            raise ValueError('Pallet envelope, load and reach assumptions must be positive and finite.')
        if any(not isfinite(v) or v < 0 for v in (self.case_seconds,self.side_switch_seconds,self.exception_seconds)):
            raise ValueError('Timing assumptions must be finite and nonnegative.')
        if self.preferred_side not in SIDES or not 1<=self.max_cases<=500 or not 10<=self.max_candidates<=2000:
            raise ValueError('Invalid side or bounded simulation settings.')


@dataclass
class Box:
    case_number: int
    sku: str
    description: str
    category: str
    x: float
    y: float
    z: float
    length: float
    width: float
    height: float
    weight: float
    top_limit: float
    support_rating: float
    supports: list
    load_above: float = 0.
    access_side: str = 'unmodeled'

    @property
    def top(self): return self.z+self.height


def overlap(a,b,c,d):
    return max(0.,min(b,d)-max(a,c))


def collisions(boxes,x,y,z,l,w,h):
    return any(overlap(x,x+l,b.x,b.x+b.length)>EPS and
               overlap(y,y+w,b.y,b.y+b.width)>EPS and overlap(z,z+h,b.z,b.top)>EPS for b in boxes)


def support_loads(boxes,x,y,z,l,w,weight):
    """Return contact/load deltas if full support and every ancestor load allow placement."""
    if z<EPS:
        return [], {}
    contacts=[]
    for i,b in enumerate(boxes):
        if abs(b.top-z)>EPS:
            continue
        area=overlap(x,x+l,b.x,b.x+b.length)*overlap(y,y+w,b.y,b.y+b.width)
        if area>EPS:
            contacts.append((i,area/(l*w)))
    if not contacts or abs(sum(f for _,f in contacts)-1)>1e-5:
        return None
    if any(boxes[i].support_rating<.35 for i,_ in contacts):
        return None
    delta=defaultdict(float)
    for index,fraction in contacts:
        delta[index]+=weight*fraction
    # Supports always precede their supported case; reverse topological propagation
    # accumulates multiple load paths without exponential recursion.
    for index in range(len(boxes)-1,-1,-1):
        if index in delta:
            for parent,fraction in boxes[index].supports:
                delta[parent]+=delta[index]*fraction
    if any(boxes[i].load_above+load>boxes[i].top_limit+EPS for i,load in delta.items()):
        return None
    return contacts,dict(delta)


def access_side(boxes,x,y,z,l,w,h,c,previous):
    """Geometric approach-side proxy, not a biomechanical or reach-safety model."""
    distances={'front':y+w/2,'back':c.width_cm-y-w/2,
               'left':x+l/2,'right':c.length_cm-x-l/2}
    blocked=set()
    for b in boxes:
        if overlap(z,z+h,b.z,b.top)<=EPS:
            continue
        if overlap(x,x+l,b.x,b.x+b.length)>EPS:
            if b.y+b.width<=y+EPS: blocked.add('front')
            if b.y>=y+w-EPS: blocked.add('back')
        if overlap(y,y+w,b.y,b.y+b.width)>EPS:
            if b.x+b.length<=x+EPS: blocked.add('left')
            if b.x>=x+l-EPS: blocked.add('right')
    choices=[s for s in SIDES if s not in blocked and distances[s]<=c.reach_proxy_cm]
    if not choices:
        return 'unmodeled',1.
    side=min(choices,key=lambda s:(s!=previous,s!=c.preferred_side,distances[s]))
    return side, distances[side]/max(c.length_cm,c.width_cm)


def candidate_points(boxes,l,w,c):
    # Support corners and side-adjacent extrema plus a bounded floor/grid set.
    # No rotation outside upright base orientation is ever modeled.
    pts={(0.,0.,0.)}
    xs={0.}; ys={0.}
    for b in boxes:
        for xx in (b.x,b.x+b.length-l):
            for yy in (b.y,b.y+b.width-w):
                pts.add((xx,yy,b.top))
        pts.update(((b.x+b.length,b.y,b.z),(b.x,b.y+b.width,b.z),
                    (b.x-l,b.y,b.z),(b.x,b.y-w,b.z)))
        if b.z<EPS:
            xs.update((b.x,b.x+b.length,b.x-l,b.x+b.length-l))
            ys.update((b.y,b.y+b.width,b.y-w,b.y+b.width-w))
    # Generate floor combinations deterministically but bound work for large loads.
    xvals=sorted(x for x in xs if x>=-EPS and x+l<=c.length_cm+EPS)[:60]
    yvals=sorted(y for y in ys if y>=-EPS and y+w<=c.width_cm+EPS)[:60]
    pts.update((x,y,0.) for x in xvals for y in yvals)
    feasible={(round(x,6),round(y,6),round(z,6)) for x,y,z in pts
              if min(x,y,z)>=-EPS and x+l<=c.length_cm+EPS and y+w<=c.width_cm+EPS}
    # Interleave heights so a crowded floor cannot hide all stacked alternatives.
    levels=defaultdict(list)
    for point in feasible: levels[point[2]].append(point)
    for level in levels:
        levels[level].sort(key=lambda p:(p[1],p[0]))
    out=[]
    while levels and len(out)<c.max_candidates:
        for level in sorted(list(levels)):
            out.append(levels[level].pop(0))
            if not levels[level]: del levels[level]
            if len(out)>=c.max_candidates: break
    return out


def orientations(p):
    yield p.length_cm,p.width_cm
    # Rotate only where master explicitly permits upright base rotation.
    flags={x.strip().lower() for x in p.allowed_orientations.replace(',','|').split('|')}
    if flags & {'rotate','rotated','90','base_rotation','both'} and abs(p.length_cm-p.width_cm)>EPS:
        yield p.width_cm,p.length_cm


def build_pallet(lines, products, locations, assignment, config=None):
    c=config or PalletConfig(); c.validate()
    ps={p.sku:p for p in products}; ls={l.location_id:l for l in locations}
    if len({(x.date,x.assignment_id,x.zone) for x in lines})>1:
        raise ValueError('Simulate one zone assignment at a time.')
    for o in lines:
        if o.sku not in ps or o.sku not in assignment or assignment[o.sku] not in ls or not isinstance(o.qty,int) or o.qty<1:
            raise ValueError('Assignment contains invalid or missing product/location data.')
        if ps[o.sku].zone!=o.zone or ls[assignment[o.sku]].zone!=o.zone:
            raise ValueError('Assignment crosses an approved zone.')
    requested=sum(o.qty for o in lines)
    ordered=sorted(lines,key=lambda o:(ls[assignment[o.sku]].route,o.sku))
    boxes=[]; exceptions=[]; steps=[]
    total_weight=0.; previous=c.preferred_side; switches=0; alternate=0; unmodeled_access=0; attempted=0
    for line in ordered:
        p=ps[line.sku]
        if any(not isfinite(v) or v<=0 for v in (p.weight_kg,p.length_cm,p.width_cm,p.height_cm)) or not isfinite(p.max_top_kg) or p.max_top_kg<0 or not 0<=p.support<=1:
            raise ValueError('Case dimensions, weight and declared packaging ratings must be valid.')
        for _ in range(min(line.qty,max(0,c.max_cases-attempted))):
            attempted+=1; number=attempted
            choices=[]
            if total_weight+p.weight_kg<=c.max_weight_kg+EPS:
                for l,w in orientations(p):
                    for x,y,z in candidate_points(boxes,l,w,c):
                        if z+p.height_cm>c.height_cm+EPS or collisions(boxes,x,y,z,l,w,p.height_cm):
                            continue
                        loads=support_loads(boxes,x,y,z,l,w,p.weight_kg)
                        if loads is None: continue
                        side,dist=access_side(boxes,x,y,z,l,w,p.height_cm,c,previous)
                        # Prefer lower placements, then fewer changes of working side and less depth.
                        cost=2*z/c.height_cm+.25*(side!=previous)+.15*dist+.7*(side=='unmodeled')
                        choices.append((cost,z,y,x,l,w,side,loads))
            if not choices:
                reason='Modeled load limit' if total_weight+p.weight_kg>c.max_weight_kg+EPS else 'No modeled placement in bounded search'
                exceptions.append({'case':number,'sku':p.sku,'reason':reason})
                steps.append({'case':number,'sku':p.sku,'status':'exception','side':'','location':assignment[p.sku]})
                continue
            _,z,y,x,l,w,side,(supports,delta)=min(choices,key=lambda v:v[:7])
            for i,d in delta.items(): boxes[i].load_above+=d
            boxes.append(Box(number,p.sku,p.description,p.category,x,y,z,l,w,p.height_cm,p.weight_kg,
                             p.max_top_kg,p.support,supports,access_side=side))
            total_weight+=p.weight_kg
            if side=='unmodeled':
                unmodeled_access+=1
            else:
                if side!=previous: switches+=1
                if side!=c.preferred_side: alternate+=1
                previous=side
            steps.append({'case':number,'sku':p.sku,'status':'placed','side':side,'location':assignment[p.sku]})
    # Requests above the bounded case cap are visible, not silently dropped.
    unattempted=requested-attempted
    maximum_height=max((b.top for b in boxes),default=0.)
    volume=sum(b.length*b.width*b.height for b in boxes)
    return {'boxes':[asdict(b) for b in boxes],'steps':steps,'exceptions':exceptions,
            'requested_cases':requested,'attempted_cases':attempted,'placed_cases':len(boxes),
            'placement_exceptions':len(exceptions),'unattempted_cases':unattempted,
            'side_switches':switches,'alternate_face_cases':alternate,'unmodeled_access_cases':unmodeled_access,
            'total_kg':total_weight,'height_cm':maximum_height,
            'utilization':volume/(c.length_cm*c.width_cm*c.height_cm),
            'first_attempt_rate':len(boxes)/requested if requested else 0.,
            'modeled_handling_seconds':requested*c.case_seconds+switches*c.side_switch_seconds+
                    (len(exceptions)+unmodeled_access+unattempted)*c.exception_seconds}


def evaluation_assignments(orders, max_per_zone=8, holdout_fraction=.2, predicate=None):
    if not 1<=max_per_zone<=50:
        raise ValueError('Sample size must be from 1 to 50 per zone.')
    _,held=chronological_split(orders,holdout_fraction)
    use=held or list(orders)
    groups=defaultdict(list)
    for o in use: groups[(o.zone,o.date,o.assignment_id)].append(o)
    if predicate is not None: groups={k:v for k,v in groups.items() if predicate(v)}
    chosen=[]
    for zone in sorted({k[0] for k in groups}):
        keys=sorted(k for k in groups if k[0]==zone)
        n=min(max_per_zone,len(keys))
        # Evenly distributed deterministic sample of the evaluation period.
        indices=[i*len(keys)//n for i in range(n)]
        chosen.extend((keys[i],groups[keys[i]]) for i in indices)
    return chosen,bool(held)


def compare_pallets(products, locations, orders, before, after, config=None, max_per_zone=8, holdout_fraction=.2, diagnostic_only=False):
    c=config or PalletConfig(); c.validate()
    route={l.location_id:l.route for l in locations}
    def changed(lines):
        return [x.sku for x in sorted(lines,key=lambda x:(route[before[x.sku]],x.sku))] != [x.sku for x in sorted(lines,key=lambda x:(route[after[x.sku]],x.sku))]
    assignments,held=evaluation_assignments(orders,max_per_zone,holdout_fraction,changed if diagnostic_only else None)
    rows=[]
    fields=('requested_cases','placed_cases','placement_exceptions','unattempted_cases','side_switches',
            'alternate_face_cases','unmodeled_access_cases','utilization','modeled_handling_seconds')
    totals={label:{k:0. for k in fields} for label in ('current','proposed')}
    for key,lines in assignments:
        row={'zone':key[0],'date':key[1],'assignment_id':key[2]}
        for label,layout in (('current',before),('proposed',after)):
            r=build_pallet(lines,products,locations,layout,c)
            for k in fields:
                row[f'{label}_{k}']=r[k];totals[label][k]+=r[k]
        rows.append(row)
    for t in totals.values():
        t['mean_utilization']=t.pop('utilization')/len(rows) if rows else 0.
        t['first_attempt_rate']=t['placed_cases']/t['requested_cases'] if t['requested_cases'] else 0.
    workload=hashlib.sha256(json.dumps([asdict(o) for _,lines in assignments for o in lines],sort_keys=True).encode()).hexdigest()
    return {'rows':rows,'totals':totals,'assignments':len(rows),'held_out':held,'workload_sha256':workload,
            'config':asdict(c),'diagnostic_only':diagnostic_only}


def business_impact(comparison, yearly_assignments, hourly_cost, relocation_steps, minutes_per_move):
    """Scenario arithmetic only: not a measured or promised benefit."""
    if any(not isfinite(x) or x<0 for x in (yearly_assignments,hourly_cost,relocation_steps,minutes_per_move)):
        raise ValueError('Business assumptions must be finite and nonnegative.')
    n=comparison['assignments']; b=comparison['totals']['current']; a=comparison['totals']['proposed']
    if not n:
        raise ValueError('An evaluated assignment sample is required.')
    seconds=(b['modeled_handling_seconds']-a['modeled_handling_seconds'])/n
    hours=seconds*yearly_assignments/3600
    cost=relocation_steps*minutes_per_move/60*hourly_cost
    return {'seconds_per_assignment':seconds,'annual_labor_capacity_hours':hours,
            'annual_labor_capacity_value':hours*hourly_cost,'one_time_relocation_labor_cost':cost,
            'first_year_net_modeled_value':hours*hourly_cost-cost,
            'projected_sample_exceptions_change':a['placement_exceptions']-b['placement_exceptions'],
            'incomplete_simulation':bool(a['unattempted_cases'] or b['unattempted_cases'])}
