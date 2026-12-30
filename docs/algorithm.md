# Algorithm and audit

Each assignment stays in one approved zone. Order ID is a customer/business order; date + assignment ID identifies a pallet picking workload. Multiple assignments may belong to one order. Route order is explicit and unique per zone; default D3, D4, D5 and ascending locations are configurable demo assumptions.

## Proxy definition

For every unordered pair of different SKUs in an assignment, weight their directional cost by the smaller case quantity. The earlier case E and later case L incur:

`crushability(E)*weight(L)/30 + (1-support(E))*support(L) + max(0,weight(L)-max_top_kg(E))/30 + max(0,base_area(L)-base_area(E))/3000`.

The sequence proxy is the weighted mean across all assignments. Lower is preferred. Co-occurrence is derived only from supplied assignment lines. This pairwise proxy ignores actual layering, cumulative loads, interlocking, orientation, wrap and driving forces. It neither proves stability nor predicts damage. Heavy-first alone is insufficient.

Existing-layout objective = proxy + move penalty * number of products moved from baseline + travel weight * illustrative travel meters / number of order lines. Defaults: 0.002 per move and zero travel weight. Best feasible improving vacancy moves, swaps and bounded three-cycles are searched for up to three passes. Candidates must have a safe staging plan. No optimality guarantee; no OR-Tools dependency. No-improvement is an explicit outcome.

New products: check all locations in the approved zone with the existing hard constraints.
Rank direct vacancies and, optionally, feasible occupied-target displacement chains
ending in a real vacancy. The local compatibility score uses:
- 40% dimensional similarity (mean ratio of smaller/larger upright footprint sides
  and case height for each immediate earlier/later occupied face in the same aisle);
- 40% directional packaging compatibility (1 / (1 + pair cost), in pick direction);
- 10% matching declared category;
- 10% bounded frequency/route preference (unknown frequency is neutral).
Missing neighboring faces are neutral (0.5) rather than evidence of compatibility.
Subtract (0.10 + configured move penalty) per existing SKU displaced. The displayed
score clips at zero and is scaled to 100; the raw score determines ranking.
The score is a local heuristic, not predicted placement time, actual load proof,
or physical layer packing. It does not invent co-occurrence for an unseen SKU or
fully evaluate the consequences of moving the displaced product on historical orders.
The search checks ALL direct vacancies in the approved zone before considering at most
40 preliminary ranked occupied targets, with at most 10,000 additional chain checks
and depth 0–3. Each returned recommendation passes movement-plan validation.
Search limits may omit feasible and better options; no feasible result is not proof
that no solution exists. The demo warehouse scale (5,000 SKUs) applies to new-product
placement; existing-layout exhaustive search is not yet warehouse-scale.

## Hard checks

Zone, upright dimensions (base rotation only), case weight limit, allowed levels, unique occupancy, locked products/source/destination, declared stock count capacity, declared rack-load limit for required stock and replenishment permission. Case volume is calculated for information only. Stock capacity is supplied, not inferred by dividing volumes; beam/shared rack loads are outside scope. `max_top_kg` is a sequence proxy input, not a verified cumulative stacking constraint.

Move plans drain available destinations first. Cycles require an empty, unlocked compatible slot for temporary staging; each action depends conservatively on the previous action. No overwrite is permitted. A failed plan is flagged and its partial actions must not be executed. Draft -> reviewed -> approved/rejected records are stored with UTC timestamps against immutable snapshots. Approved/rejected records are terminal; save a fresh draft for revision.

## Evaluation and known-code audit

Baseline and proposal are evaluated against exactly the same order lines and SHA-256 workload fingerprint. Travel starts/ends at the front of the first configured aisle, uses front-entry/front-exit at each visited aisle, visits ascending bay numbers, and traverses the front cross-aisle between aisles. Bay positions and aisle gaps are configurable illustrative meters. Aisles are not assumed to be serpentine. Empty aisles have no depth traversal. Modeled cases/hour = cases * 3600 / (travel/walking speed + cases*handling seconds). Defaults 1.2 m/s and 5 s/case are visible assumptions, not productivity evidence.

The original code ignored dimensions/weight and zones, had no packaging model, made per-line dock trips, allowed incomparable workloads and omitted new placement/movement plans. The new workflow addresses these with hard feasibility checks, pairwise packaging proxy, assignment route estimates, identical workload evaluation and staged plans. Original generic random/PRIME helpers remain illustrative legacy APIs, not valid grocery recommendations. No meters and productivity share a chart axis.

## Warehouse-scale optimizer (current UI)

The original exhaustive optimizer above remains an API for small regression tests.
The warehouse UI now uses a sparse, deterministic within-zone heuristic. It builds
co-occurrence evidence on the first 80% of distinct history dates; the latest 20%
(rounded up, leaving at least one training date) is reserved for evaluation. With
one date, no separate holdout exists. The search prioritizes SKUs with potentially
avoidable directional penalty plus local adjacency mismatch. It shortlists
compatible direct vacancies, nearby pick faces, co-picked partners and evenly
spaced candidates, evaluates changes to the affected sparse edges rather than
recomputing all pairs, and accepts only decreasing objective moves with feasible
staging plans. Changed SKUs are not moved a second time within a run.

Per-zone objective = normalized weighted directional pair cost + adjacency weight
times mean immediate same-aisle neighbor penalty + configured relocation penalty
per changed SKU + frequency-weighted normalized route-position preference.
The adjacency penalty mixes 65% upright dimensional mismatch and 35% directional
packaging cost normalized to [0,1]; missing neighbor occupancy is neutral (0.5),
not proof of compatibility. The route-position preference is NOT actual walking
distance. Full historical evaluation retains the separate illustrative travel model.
The UI exposes bounded target and move budgets; all accepted layouts respect the
existing hard fit checks and modeled staging. No global optimality or validated
physical packing improvement is implied. The newly added simulator explicitly
tests whether geometry improved, held-out results may worsen.

## Sequential pallet builder

For a single zone assignment, order the supplied case quantities by explicit
location route, and place each case upright. Generate bounded candidate extrema
and floor coordinate combinations in the pallet envelope, allowing base rotation
only if master permits it. Reject overlap, envelope/weight violations, incomplete
planar support or cumulative declared vertical load violations. A load carried by
multiple supporting cases is distributed by contact area and propagated to their
ancestors. Support rating below 0.35 is conservatively excluded in the model.
The input top-load number is treated as an illustrative cumulative static load
limit for the 3D model; it is not a verified packaging certificate.

Prefer lower placements, then geometric approach-side and depth proxies.
The preferred working side, approach-distance proxy, handling time, side switch
time and exception time are adjustable hypothetical parameters, not safety limits
or measured time. When the case cannot be placed in the bounded search, record
an exception and continue; do not rehandle or silently rearrange earlier cases.
Case cap omissions are separately counted. Side changes and access ambiguities
are proxies, not actual associate movement. Actual rehandling and ergonomic effects
must be measured during an authorized pilot.

The executive comparison uses identical assignment lines, a workload SHA-256
fingerprint and a deterministic per-zone late-period sample. Report requested,
modeled placed, exceptions, unattempted, alternate-side and unmodeled-access
counts, mean volume/envelope utilization and first-attempt rate. Modeled handling
seconds = requested cases * assumed case time + modeled side switches * assumed
switch time + exceptions/access ambiguities/unattempted cases * assumed exception
time. No damage prediction. Annual scenario arithmetic extrapolates the paired
mean time difference by assumed annual assignment count and labour rate; subtract
estimated one-time move-step labour. Incomplete simulation or increased placement
exceptions withholds the headline extrapolation. Actual time and cost require
controlled observation; capacity is not guaranteed cash savings.

### Optional 3D-aware training guard

For an improving sparse candidate, find affected training-period assignments
whose pick order actually changes. Simulate up to three evenly selected such
assignments using the same configured pallet assumptions in both layouts.
Bound this extra check by the configurable per-zone candidate budget.
Reject if placement exceptions or unmodeled-access counts increase, a case cap
is exceeded, or modeled handling time worsens. Require a strict improvement in
time or placement exceptions. The optional strict-side-switch rule additionally
rejects a candidate if modeled side switches increase. The two-SKU constructed
stress test demonstrates the tradeoff: more placed cases can require more
side switches, so the stricter rule may choose no relocation. A no-improvement
result is valid, not an error. The late-period sample is never used to choose
guard candidates. An optional changed-pick-order diagnostic view selects only
affected evaluation assignments and never extrapolates that nonrepresentative
sample to annual labour value.
