# SmartSlot AI — grocery slotting and pallet-build decision support

Credit: Godwin Osayamwen.

A Streamlit prototype for QA and Operations to inspect grocery SKU placement,
recommend new-product pick faces and propose bounded warehouse layout
improvements. It does not control a WMS, execute moves or certify pallet safety.

## Run locally

From the repository root:

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe -m streamlit run app/streamlit_app.py
```

Or, with dependencies installed: `python -m streamlit run app/streamlit_app.py`.
Run tests: `python -m unittest discover -s tests -v`.

## Demonstration workflow

1. **Data and Validation.** Load the deterministic 5,000-SKU synthetic
   warehouse (five zones, 5,280 pick faces, 14,400 historical order lines), or
   load the original small Zone 1 demo or the deliberately constructed two-SKU
   pallet sequence stress test. Synthetic names, ratings, layouts and
   measurements are fabricated. Authorized masters and assignment histories
   may be imported together with the CSV templates.
2. **Warehouse Database.** Initialize a recorded baseline and load the
   current revision. SQLite demo mode requires no external database. Configure
   private PostgreSQL connection settings for authenticated, durable storage.
3. **Place a New Product.** Enter SKU, case weight, upright dimensions,
   approved zone and packaging/stock/level constraints. Compare ranked
   vacancies and bounded displacement chains, adjacent-case score explanation,
   and feasible-in-model movement plan. Save an option as a draft.
4. **Improve Existing Positions.** Use the warehouse-scale sparse optimizer.
   Select a maximum number of changed SKUs per zone, candidate budget and
   objective weights. Optionally require a modeled 3D training improvement,
   with a stricter side-switch constraint if desired. Inspect recorded vs proposed maps and the actual
   chronological late-period co-pick proxy. No global optimum is claimed.
5. **3D Pallet Builder.** Select one zone assignment. Enter proposed model
   pallet envelope, weight limit, orientation and handling assumptions.
   Compare two computed, axis-aligned, sequential builds of identical cases.
   Placed cases stay fixed; no-placement cases and unmodeled approaches remain
   visible. A geometric result is not proof of physical or ergonomic safety.
6. **Executive Dashboard.** Evaluate a deterministic sample of the late
   period for the same assignment lines, compare placement attempts and
   exceptions, side-switch proxies, envelope utilization and modeled handling
   time, and calculate transparent hypothetical labour-capacity arithmetic.
   Export paired results. The changed-order diagnostic sample is not representative
   and cannot be extrapolated. Do not claim causal damage or productivity gains.
7. **QA Review and Move Plan.** Save an immutable, revision-bound draft,
   record a QA review and manager approval, and explicitly record an approved
   planning revision only after authorized independent site verification.
   No WMS writes or warehouse execution occur.
8. **Observed Pilot Results.** Download the aggregated measurement template,
   enter authorized comparable before/after shift observations, and compare
   damage, rehandled-case, picking-time, rebuild and replenishment rates by zone.
   The measured descriptive results are kept separate from model estimates.
9. **Stakeholder Brief.** Download the pilot plan and limitations.

## Database

The app uses local SQLite (`data/smartslot.sqlite3`) in anonymous synthetic
demo mode or PostgreSQL with basic application authentication, role controls,
transactional masters/assignments, versioned proposals, review history,
relocation records and audit events. PostgreSQL is not provisioned automatically.
See [database setup](docs/database.md). The old `data/scenarios.sqlite3` remains
untouched. Do not upload confidential data to a public demo. Before operational
deployment use approved infrastructure, certificate verification, enterprise
identity, backup/recovery, schema migrations and a security review.

## Modules

- `models`, `validation`, `sample_data`: typed masters, hard fit constraints and synthetic data.
- `new_product`: ranked vacant and displacement alternatives.
- `scalable_optimizer`: bounded within-zone sparse co-pick delta search.
- `pallet_builder`: sequential 3D placement and cumulative modeled support.
- `evaluation`: assignment-level pairing and illustrative travel.
- `pilot_metrics`: aggregate observed pilot denominators and rates.
- `movement`, `persistence`, `database`: staged modeled move plans, snapshots and relational persistence.
- `app/analysis_ui.py`: 3D comparison and executive dashboard.

Legacy small-layout exhaustive optimizer and generic random/PRIME helpers
remain for comparison and regression testing; they are not the warehouse-scale
engine. See [algorithm details](docs/algorithm.md), [data dictionary](docs/data_dictionary.md),
[stakeholder brief](docs/stakeholder_brief.md) and [deployment checklist](docs/deployment.md).

## Limits

Model fit checks use declared location dimensions, weight and stock limits,
zone, permitted levels, locks and replenishment flag. Free-text handling and
location restrictions, chemical segregation, shared rack-beam loads,
manufacturer packaging ratings and all site-specific policies need independent
verification. Case footprints and upright geometry are approximate; rotation in
the pallet simulator requires explicit case permission. The placement search
is bounded and can omit possible arrangements. The cumulative-load model assumes
full planar contact and proportional-area sharing of vertical load. It does not
model friction, material deformation, dynamic forces, center-of-gravity stability,
wrapping, interlocking, human biomechanical reach or actual rehandling. The
side-switch/access proxy and timing are assumptions, not measured ergonomics.
A lower training objective does not guarantee a better held-out simulation.
The model never makes a safety, damage-reduction, cash-savings or global-optimality
guarantee.
