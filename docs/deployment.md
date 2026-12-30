# Deployment and pilot checklist

## Prototype deployment
The Streamlit entry point is `app/streamlit_app.py`. The application can run
with synthetic data in local SQLite demonstration mode. See the database
setup guide to configure a private PostgreSQL instance and bootstrap an
administrator; secrets must be managed outside the repository. Local files
on hosted environments may be lost during redeployment. The database
integration tests use a disposable PostgreSQL service when configured.

## Management walkthrough (15 minutes)
1. Load the 5,000-SKU sample. Show current route and the new-product form.
2. Recommend an unseen SKU with weight, dimensions, zone, verified restrictions
   and packaging ratings. Demonstrate rejection of an oversized case under
   configured constraints and explain why a vacancy or move was recommended.
3. Run the warehouse-wide optimizer with a small changed-SKU budget. Show
   current/proposed aisle maps, move steps, training objective and held-out proxy.
4. Select a picking assignment with changed pick order or the deliberately constructed
   two-SKU stress test and compare the computed 3D pallets. Show
   placement exceptions, preferred-side/side-switch proxies and identical cases.
5. Run the executive paired benchmark. Show the actual model results including
   unfavourable metrics. Use the sensitivity inputs only as hypothetical values.
6. Show the approval workflow and versioned recorded planning layout. Explain
   that QA retains control and no WMS or physical action is executed.
7. Ask for a small authorized pilot; download the observed-pilot template.

## Before real warehouse use
- Obtain written data access, site QA/Operations approval, IT/security and safety
  involvement. No real data in a public app.
- Provision and validate PostgreSQL including TLS, backups, migrations, access
  control, monitoring and an enterprise identity/security review. Basic app
  accounts are not enterprise SSO.
- Collect and independently verify case dimensions, permitted orientations,
  cumulative and dynamic load limitations, equipment/pallet ratings and handling
  restrictions, chemical separation, stock and rack/beam limits, replenishment
  and pick paths. The model does not enforce free-text restrictions.
- Establish the actual WMS interface and data ownership in a test environment.
  Use authorized exports and verified identifiers. Confirm QA-reviewed movement
  instructions separately; publication here only records a planning layout.
- Pick a small reversible zone experiment, keep a rollback plan and independent
  stop criteria. Record comparable case counts, shifts, assignments, labour,
  damage, rebuilds, rehandling and replenishment. Control for order mix, volume,
  promotions, experience and other confounders; report exposure and uncertainty.
- Do not treat simulation results as evidence of safe loading, productivity or
  damage savings. Validate them and publish a measured business case.
