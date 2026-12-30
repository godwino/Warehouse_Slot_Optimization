# Roadmap

## v0.1.x Stabilization
- Improve parameter validation and error messages.
- Add deterministic snapshot tests for simulation output ranges.
- Add export package containing all run artifacts in one zip.

## v0.2.0 Data Integration
- Add "real data mode" with CSV ingestion:
  - SKU master
  - Order history
  - Current slot assignments
  - Truck/ASN history
- Add schema validation and data quality checks.
- Compare synthetic vs real-data runs in dashboard.

## v0.3.0 Optimization Upgrade
- Introduce constrained optimization (OR-Tools/Pyomo):
  - Move limits per shift
  - Hazard/weight compatibility
  - Zone constraints
- Add net-benefit model:
  - travel saved
  - re-slot labor cost
  - disruption cost

## v0.4.0 Productionization
- Add FastAPI service for simulation/slotting APIs.
- Add audit logging and versioned recommendation records.
- Add authentication and role-based approval workflow.
- Deploy with CI/CD and observability dashboard.


## SmartSlot rollout
- [x] New-SKU adjacent-case compatibility, bounded displacement search, ranked QA UI.
- [x] Five-zone synthetic warehouse generation and new-product scale regression.
- [ ] Sequential 3D case placement model with cumulative support, accessible faces,
  placement exceptions and measured rehandling assumptions.
- [ ] Candidate-screened existing-layout optimization across 5,000 SKUs, evaluated
  against identical historical assignments and independently validated outcomes.
- [ ] Real-data QA/Operations pilot: measured case and rack ratings, picking times,
  handling observations, damage rates and a reversible approved relocation plan.

- [x] Transactional SQLite/PostgreSQL planning storage, versioned recorded layout,
  approvals, audit trail and basic database-backed role controls.
- [ ] Configure an authorized hosted PostgreSQL instance, enterprise identity,
  backup/recovery, network controls, migrations and an independent security review.
