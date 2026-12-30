"""Sparse, zone-based slotting heuristic with chronological evaluation separation.

Optimizes a directional co-pick proxy and nearby upright case compatibility; not a
physical pallet safety model. Bounded vacancy/swap search, no global optimality.
"""
from collections import defaultdict, Counter
from dataclasses import replace
from math import ceil, isfinite
from .evaluation import evidence, pair_cost, proxy
from .new_product import dimension_match
from .models import Config
from .validation import validate, fit
from .movement import move_plan


def chronological_split(orders, fraction=.2):
    if not 0 < fraction < 1:
        raise ValueError('Holdout fraction must be between zero and one.')
    dates = sorted({x.date for x in orders})
    if len(dates) < 2:
        return list(orders), []
    n = min(len(dates)-1, max(1, ceil(len(dates)*fraction)))
    cut = dates[-n]
    return [o for o in orders if o.date < cut], [o for o in orders if o.date >= cut]


def optimize_warehouse(products, locations, orders, config=None, *, moves_per_zone=10,
                       priority_limit=60, candidate_limit=40, adjacency_weight=.15,
                       holdout_fraction=.2, pallet_guard=False, pallet_checks_per_zone=12, pallet_config=None, strict_side_switches=False):
    c = config or Config()
    if not 1 <= moves_per_zone <= 50 or not 1 <= priority_limit <= 300 or not 4 <= candidate_limit <= 100:
        raise ValueError('Search limits outside configured range.')
    if not 1<=pallet_checks_per_zone<=50:
        raise ValueError('Invalid 3D training-check budget.')
    if any(not isfinite(x) or x < 0 for x in (c.move_penalty,c.travel_weight,adjacency_weight)):
        raise ValueError('Objective weights must be nonnegative and finite.')
    base = {p.sku:p.location for p in products if p.location}
    errors = validate(products, locations, orders, base)
    if errors:
        raise ValueError('; '.join(errors))
    if len(base) != len(products):
        raise ValueError('Resolve unslotted products in a separate new-product draft first.')
    train, holdout = chronological_split(orders, holdout_fraction)
    ps = {p.sku:p for p in products}
    ls = {l.location_id:l for l in locations}
    best = base.copy()
    zone_rows = []
    zones = sorted({l.zone for l in locations})
    train_by_zone = defaultdict(list)
    for o in train:
        train_by_zone[o.zone].append(o)
    check_count = 0

    for zone in zones:
        zl = sorted((l for l in locations if l.zone==zone),key=lambda l:l.route)
        zp = [p for p in products if p.zone==zone and p.location]
        zp_ids = {p.sku for p in zp}
        if not zp:
            continue
        pairs = evidence(zp, train_by_zone[zone])
        training_groups=defaultdict(list)
        training_index=defaultdict(set)
        if pallet_guard:
            from .pallet_builder import build_pallet, PalletConfig
            cfg=pallet_config or PalletConfig()
            cfg.validate()
            for line in train_by_zone[zone]:
                k=(line.date,line.assignment_id)
                training_groups[k].append(line)
                training_index[line.sku].add(k)
        guard_checks=guard_accepted=0
        edge_index = defaultdict(list)
        for i,(s,t,*_) in enumerate(pairs):
            edge_index[s].append(i); edge_index[t].append(i)
        total_w = max(1, sum(e[2] for e in pairs))
        adjacent = [(left.location_id,right.location_id) for left,right in zip(zl,zl[1:])
                    if left.aisle==right.aisle and right.bay-left.bay <= 1]
        near = defaultdict(list)
        for i,(s,t) in enumerate(adjacent):
            near[s].append(i); near[t].append(i)
        edge_denom = max(1,len(adjacent))
        demand = Counter(o.sku for o in train_by_zone[zone])
        demand_total = max(1,sum(demand.values()))
        route_span = max(1,zl[-1].route-zl[0].route)
        inv = {best[s]:s for s in zp_ids}
        index = {l.location_id:i for i,l in enumerate(zl)}

        def pair_value(i, layout):
            s,t,w,ab,ba = pairs[i]
            return w*(ab if ls[layout[s]].route < ls[layout[t]].route else ba)/total_w

        def adjacency_value(i, occupants):
            x,y = adjacent[i]; s,t = occupants.get(x),occupants.get(y)
            if s is None or t is None:
                return .5/edge_denom
            a,b = ps[s],ps[t]
            directional = pair_cost(a,b)
            return (.65*(1-dimension_match(a,b))+.35*directional/(1+directional))/edge_denom

        def route_value(s, loc):
            return demand[s]*(ls[loc].route-zl[0].route)/(route_span*demand_total)

        def objective():
            return (sum(pair_value(i,best) for i in range(len(pairs))) +
                    adjacency_weight*sum(adjacency_value(i,inv) for i in range(len(adjacent))) +
                    c.move_penalty*sum(best[s]!=base[s] for s in zp_ids) +
                    c.travel_weight*sum(route_value(s,best[s]) for s in zp_ids))

        before = objective()
        moved = set()
        # Initial priority: directional penalty that could be avoided + local mismatch.
        def priority(p):
            benefit = 0
            for i in edge_index[p.sku]:
                s,t,w,ab,ba = pairs[i]
                benefit += max(0, pair_value(i,best)-w*min(ab,ba)/total_w)
            return benefit+adjacency_weight*sum(adjacency_value(i,inv) for i in near[best[p.sku]])

        def delta(change):
            touched = set(change)
            affected = {i for s in touched for i in edge_index[s]}
            touched_slots = {best[s] for s in touched} | set(change.values())
            local_edges = {i for slot in touched_slots for i in near[slot]}
            old = (sum(pair_value(i,best) for i in affected)+
                   adjacency_weight*sum(adjacency_value(i,inv) for i in local_edges)+
                   c.move_penalty*sum(best[s]!=base[s] for s in touched)+
                   c.travel_weight*sum(route_value(s,best[s]) for s in touched))
            previous = {s:best[s] for s in touched}
            for slot in previous.values(): inv.pop(slot,None)
            for s,dest in change.items(): best[s]=dest; inv[dest]=s
            new = (sum(pair_value(i,best) for i in affected)+
                   adjacency_weight*sum(adjacency_value(i,inv) for i in local_edges)+
                   c.move_penalty*sum(best[s]!=base[s] for s in touched)+
                   c.travel_weight*sum(route_value(s,best[s]) for s in touched))
            for slot in change.values(): inv.pop(slot,None)
            for s,dest in previous.items(): best[s]=dest; inv[dest]=s
            return new-old

        # Shortlist direct vacancies, nearby faces, and evenly spaced cross-aisle options.
        movable = [p for p in zp if not p.locked and not ls[base[p.sku]].locked]
        priorities = sorted(movable,key=lambda p:(-priority(p),p.sku))[:priority_limit]
        def guard(change,target):
            # Only scoring-period assignments; the late holdout is never used.
            nonlocal guard_checks
            affected=sorted({k for sku in change for k in training_index[sku]})
            changed=[]
            for key in affected:
                lines=training_groups[key]
                order0=sorted(lines,key=lambda x:(ls[best[x.sku]].route,x.sku))
                order1=sorted(lines,key=lambda x:(ls[target[x.sku]].route,x.sku))
                if [x.sku for x in order0]!=[x.sku for x in order1]: changed.append(key)
            guard_checks+=1
            if not changed: return False
            n=min(3,len(changed)); keys=[changed[i*len(changed)//n] for i in range(n)]
            fields=('placement_exceptions','side_switches','unmodeled_access_cases','unattempted_cases','modeled_handling_seconds')
            scores=[[0]*len(fields) for _ in range(2)]
            for key in keys:
                for j,layout in enumerate((best,target)):
                    result=build_pallet(training_groups[key],products,locations,layout,cfg)
                    for i,k in enumerate(fields):
                        scores[j][i]+=result[k]
            old,new=scores
            return (not old[3] and not new[3] and new[0]<=old[0] and new[2]<=old[2] and
                    (not strict_side_switches or new[1]<=old[1]) and
                    new[4]<=old[4]+1e-8 and (new[4]<old[4]-1e-8 or new[0]<old[0]))

        for p in priorities:
            if len(moved)>=moves_per_zone or (pallet_guard and guard_checks>=pallet_checks_per_zone):
                break
            s=p.sku
            if s in moved:
                continue
            src=best[s]; pos=index[src]
            direct=[l for l in zl if l.location_id not in inv and not l.locked and not fit(p,l)]
            # Rank direct positions by compatible neighboring geometry, keeping bound.
            def shortlist_key(l):
                peers=[inv.get(zl[j].location_id) for j in (index[l.location_id]-1,index[l.location_id]+1)
                       if 0<=j<len(zl) and zl[j].aisle==l.aisle]
                sims=[dimension_match(p,ps[t]) for t in peers if t and t!=s]
                role=(1-p.crushability)*p.support
                return (-(sum(sims)/len(sims) if sims else .5)+.15*abs((l.route-zl[0].route)/route_span-(1-role)),l.route)
            direct=sorted(direct,key=shortlist_key)[:candidate_limit//2]
            local=zl[max(0,pos-8):min(len(zl),pos+9)]
            spread=zl[::max(1,len(zl)//candidate_limit)]
            # Partners appearing together are particularly relevant alternatives.
            partners=sorted(edge_index[s],key=lambda i:-pairs[i][2])[:8]
            partner_slots=[ls[best[pairs[i][1] if pairs[i][0]==s else pairs[i][0]]] for i in partners]
            candidate_map={x.location_id:x for x in (local+partner_slots+spread)}
            occupied=sorted((x for x in candidate_map.values() if x.location_id in inv and x.location_id!=src),
                            key=shortlist_key)[:candidate_limit]
            ranked=[]
            for loc in direct+occupied:
                check_count+=1
                if loc.locked or fit(p,loc):
                    continue
                other=inv.get(loc.location_id)
                change={s:loc.location_id}
                if other:
                    if other in moved or ps[other].locked or len(moved)+2>moves_per_zone or fit(ps[other],ls[src]):
                        continue
                    change[other]=src
                d=delta(change)
                if d < -1e-10:
                    ranked.append((d,loc.location_id,change))
            # Only accept candidates with an executable-in-model staged plan.
            for _,_,change in sorted(ranked,key=lambda x:(x[0],x[1])):
                target={**best,**change}
                if pallet_guard and guard_checks>=pallet_checks_per_zone:
                    break
                if move_plan(products,locations,target)['safe']:
                    if pallet_guard:
                        if not guard(change,target):
                            continue
                        guard_accepted+=1
                    for sku in change: inv.pop(best[sku],None)
                    for sku,destination in change.items(): best[sku]=destination; inv[destination]=sku
                    moved.update(change)
                    break
        after=objective()
        zone_rows.append({'zone':zone,'products':len(zp),'training_pair_count':len(pairs),
                          'moved':sum(best[s]!=base[s] for s in zp_ids),
                          'objective_before':before,'objective_after':after,
                          '3d_training_checks':guard_checks,'3d_training_accepts':guard_accepted})

    plan=move_plan(products,locations,best)
    if not plan['safe'] or validate(products,locations,orders,best):
        raise RuntimeError('Internal layout validation failed; no recommendation returned.')
    held_pairs=evidence(products,holdout)
    return {'assignment':best,'status':'Improved training proxy' if best!=base else 'No improving bounded move found',
            'zones':zone_rows,'candidate_checks':check_count,'training_lines':len(train),'holdout_lines':len(holdout),
            'holdout_dates':sorted({o.date for o in holdout}),
            'holdout_sequence_before':proxy(base,locations,held_pairs) if holdout else None,
            'holdout_sequence_after':proxy(best,locations,held_pairs) if holdout else None,
            'products_moved':sum(best[s]!=v for s,v in base.items()),'optimality_guaranteed':False,
            'pallet_training_guard':pallet_guard,'strict_side_switches':strict_side_switches,
            'plan':plan,'search':'Sparse co-pick deltas, local adjacency, bounded vacancy/swap candidates; chronological holdout not used for ranking.'}
