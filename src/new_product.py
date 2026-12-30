"""Explainable, bounded new-SKU placement; no invented picking history."""
from bisect import bisect_left
from collections import defaultdict
from math import isfinite
from .evaluation import pair_cost
from .models import Config
from .movement import move_plan
from .validation import fit, validate

SEARCH_LIMIT = 10_000
OCCUPIED_SHORTLIST = 40


def dimension_match(a, b):
    """Symmetric similarity for upright side-by-side cases (not physical packing)."""
    a_base = sorted((a.length_cm, a.width_cm))
    b_base = sorted((b.length_cm, b.width_cm))
    ratios = [min(x, y) / max(x, y) for x, y in zip(a_base, b_base)]
    height = min(a.height_cm, b.height_cm) / max(a.height_cm, b.height_cm)
    return (sum(ratios) + height) / 3


def place_new(product, products, locations, orders, config=None, max_depth=3, limit=10):
    """Rank all direct vacancies; optionally search bounded displacement chains.

    Score is a local compatibility proxy, not a validated safety or damage prediction.
    Direct candidates are all checked even when the chain search exhausts its budget.
    """
    c = config or Config()
    if not isinstance(max_depth, int) or not 0 <= max_depth <= 3 or not 1 <= limit <= 100:
        raise ValueError('Displacement depth must be 0–3 and result limit 1–100')
    if not isfinite(c.move_penalty) or c.move_penalty < 0:
        raise ValueError('Move penalty must be finite and nonnegative')
    ps = {p.sku: p for p in products}
    if product.sku in ps or product.location or product.locked:
        raise ValueError('New SKU must be unique, unslotted and unlocked')
    base = {p.sku: p.location for p in products if p.location}
    allp = [*products, product]
    errors = validate(allp, locations, orders, base)
    # A full warehouse is a valid no-placement outcome, not an override.
    errors = [e for e in errors if e != 'insufficient total slot capacity']
    if errors:
        raise ValueError('; '.join(errors))
    ps[product.sku] = product
    ls = {l.location_id: l for l in locations}
    occupancy = {v: k for k, v in base.items()}
    zone_slots = sorted((l for l in locations if l.zone == product.zone),
                        key=lambda l: (l.route, l.location_id))
    vacant = [l for l in zone_slots if l.location_id not in occupancy and not l.locked]
    aisle_slots = defaultdict(list)
    for l in zone_slots:
        aisle_slots[l.aisle].append(l)
    aisle_routes = {a: [l.route for l in rows] for a, rows in aisle_slots.items()}
    route_min = zone_slots[0].route if zone_slots else 0
    route_span = max(1, zone_slots[-1].route - route_min) if zone_slots else 1
    checks = 0
    direct_checks = len(zone_slots)
    candidates = []

    def context(loc, changes):
        # Only immediate earlier/later physical pick faces in the same aisle.
        # A candidate displacement overrides the baseline occupant at its target.
        dests = {dest: sku for sku, dest in changes.items()}
        moved = set(changes)
        rows = aisle_slots[loc.aisle]
        idx = bisect_left(aisle_routes[loc.aisle], loc.route)
        neighbors = []
        for direction, j in (('earlier', idx - 1), ('later', idx + 1)):
            if not 0 <= j < len(rows):
                continue
            other = rows[j]
            if abs(other.bay - loc.bay) > 1:
                continue
            sku = dests.get(other.location_id)
            if sku is None:
                sku = occupancy.get(other.location_id)
                if sku in moved:
                    sku = None
            if sku is None or sku == product.sku:
                continue
            p = ps[sku]
            dim = dimension_match(product, p)
            sequence_cost = pair_cost(p, product) if direction == 'earlier' else pair_cost(product, p)
            seq = 1 / (1 + sequence_cost)
            category = float(p.category.strip().casefold() == product.category.strip().casefold())
            neighbors.append({'direction': direction, 'location': other.location_id,
                              'sku': sku, 'description': p.description,
                              'dimension_match': dim, 'sequence_compatibility': seq,
                              'category_match': category})
        # Missing neighbors are neutral, never treated as evidence of compatibility.
        def mean(key):
            return (sum(n[key] for n in neighbors) + .5 * (2 - len(neighbors))) / 2
        dim, seq, cat = (mean(k) for k in ('dimension_match', 'sequence_compatibility', 'category_match'))
        route_fraction = (loc.route - route_min) / route_span
        # Declared frequency only: zero means unknown; bounded weak preference for early pick faces.
        freq_strength = product.expected_frequency / (product.expected_frequency + 30)
        route_score = .5 + freq_strength * (.5 - route_fraction)
        moved_count = len(changes) - 1
        raw = .40 * dim + .40 * seq + .10 * cat + .10 * route_score
        penalty = (.10 + c.move_penalty) * moved_count
        return raw - penalty, {'dimensions': dim, 'sequence': seq, 'category': cat,
                               'frequency_route': route_score, 'move_penalty': penalty}, neighbors

    def add(changes):
        loc = ls[changes[product.sku]]
        score, components, neighbors = context(loc, changes)
        candidates.append((score, len(changes)-1, loc.location_id, changes, components, neighbors))

    occupied_roots = []
    rejection_counts = defaultdict(int)
    for loc in zone_slots:
        reasons = fit(product, loc)
        occupant = occupancy.get(loc.location_id)
        if loc.locked:
            reasons.append('locked location')
        if occupant and ps[occupant].locked:
            reasons.append('locked occupant')
        if reasons:
            for reason in reasons:
                rejection_counts[reason] += 1
            continue
        if occupant is None:
            add({product.sku: loc.location_id})
        elif max_depth:
            preliminary = context(loc, {product.sku: loc.location_id})[0]
            occupied_roots.append((preliminary, loc.location_id, occupant))

    def chain(sku, remaining, visited):
        """Find one feasible simple chain ending at a real vacancy."""
        nonlocal checks
        p = ps[sku]
        for loc in vacant:
            if checks >= SEARCH_LIMIT:
                return None
            checks += 1
            if loc.location_id not in visited and not fit(p, loc):
                return {sku: loc.location_id}
        if remaining <= 1:
            return None
        for loc in zone_slots:
            if checks >= SEARCH_LIMIT:
                return None
            checks += 1
            other = occupancy.get(loc.location_id)
            if (loc.location_id in visited or loc.locked or not other or
                    ps[other].locked or fit(p, loc)):
                continue
            relocated = chain(other, remaining - 1, visited | {loc.location_id})
            if relocated:
                return {**relocated, sku: loc.location_id}
        return None

    # Scan all compatible direct vacancies before any costly occupied-location search.
    # Limit occupied targets; at least one open face is required for a new product.
    ranked_roots = sorted(occupied_roots, key=lambda item: (-item[0], item[1]))
    for _, loc_id, occupant in ranked_roots[:OCCUPIED_SHORTLIST]:
        if not vacant or checks >= SEARCH_LIMIT:
            break
        changes = chain(occupant, max_depth, {loc_id})
        if changes:
            add({**changes, product.sku: loc_id})
    results = []
    for score, moved, loc_id, changes, components, neighbors in sorted(
            candidates, key=lambda item: (-item[0], item[1], item[2])):
        assignment = {**base, **changes}
        plan = move_plan(allp, locations, assignment)
        if not plan['safe']:
            continue
        results.append({
            'assignment': assignment, 'location': loc_id, 'existing_moves': moved,
            'rank_cost': -score, 'score': round(100 * max(0, score), 1),
            'components': components, 'neighbors': neighbors, 'plan': plan,
            'explanation': ('Declared zone, upright case fit, weight, stock, level and lock checks passed. '
                            'Ranking uses adjacent case dimensions/heights and directional packaging proxy, '
                            'category similarity, assumed frequency and relocation effort. '
                            'No historical co-picking evidence is invented for this SKU. '
                            'Verify ratings, physical fit and operational safety with QA; this is not a packing simulation.')
        })
        if len(results) >= limit:
            break
    return {'status': 'Options found' if results else 'No feasible placement found within search limits',
            'options': results, 'max_displacements': max_depth,
            'candidate_checks': checks + direct_checks, 'search_limit': SEARCH_LIMIT + direct_checks,
            'direct_checks': direct_checks, 'chain_checks': checks,
            'occupied_shortlist': OCCUPIED_SHORTLIST,
            'rejection_counts': dict(sorted(rejection_counts.items())),
            'search_truncated': (max_depth > 0 and len(ranked_roots) > OCCUPIED_SHORTLIST) or checks >= SEARCH_LIMIT}
