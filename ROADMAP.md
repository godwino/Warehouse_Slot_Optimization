# SmartSlot AI rollout

## Prototype implementation
- [x] Five-zone 5,000-SKU synthetic warehouse and consistent assignment history
- [x] CSV validation and atomic dataset loading
- [x] New-SKU dimensional/packaging fit and explainable adjacent-case ranking
- [x] Bounded vacancy/swap/displacement relocation recommendations and modeled staging
- [x] Warehouse-wide sparse optimization with chronological held-out evidence and optional bounded 3D training guard
- [x] Sequential upright 3D pallet placement, full planar support and modeled cumulative load
- [x] Placement exceptions, side-switch and access proxies with paired comparison
- [x] Executive scenario arithmetic, detailed export and observed pilot-rate template
- [x] SQLite and PostgreSQL planning database, basic sign-in, roles, approvals, versioning and audit
- [x] Regression tests and PostgreSQL CI integration

## Authorization-dependent production work
- [ ] Provision an authorized hosted PostgreSQL database, test connection, migration and backup/restore.
- [ ] Integrate enterprise identity/SSO/MFA, network and secret controls; independent security review.
- [ ] Measure actual item packaging/stacking limits, pick-face/rack capacity, paths and operating rules.
- [ ] Validate the virtual placement model against observed assignments and qualified safety review.
- [ ] Pilot a small reversible set of changes, collect comparable exposure and outcomes.
- [ ] Map an approved WMS export/interface, security review and test environment; no automatic moves without authorization.
- [ ] Evaluate production monitoring, support and change-management requirements with QA and Operations.
