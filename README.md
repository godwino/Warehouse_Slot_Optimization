# Stable pallet builder for grocery pickers

A local Streamlit application for QA and warehouse teams to review case placement and build safer, more stable grocery pallets within approved zones. The primary goal is to help pickers assemble pallets that are stable, crush-resistant and more operationally safe, while still improving pick efficiency and decision quality. Credit: Godwin Osayamwen.

## Run on Windows PowerShell

```powershell
cd C:\Users\Osayamwen\Desktop\Slot_Optimization\warehouse_digital_twin
python -m venv .venv
\.\.venv\Scripts\python.exe -m pip install -r requirements.txt
\.\.venv\Scripts\python.exe -m streamlit run app/streamlit_app.py
```

Open the localhost address printed by Streamlit. For an environment with dependencies already installed: `python -m streamlit run app/streamlit_app.py`.

```powershell
python -m unittest discover -s tests -v
python -m src.export_sample
```

The export command creates reproducible synthetic CSVs, blank templates and an infeasible example in `data/sample/`. The application also offers CSV downloads and atomic validated bundle imports. Use exact template headers, UTF-8, ISO dates and true/false booleans. Empty current locations denote unslotted products; order lines cannot reference an unslotted product.

## Workflow

1. Overview explains the current baseline, proposed pallet-support metrics and the assumptions behind stable case placement.
2. Decision-tree recommendation helps you enter product size, weight, support and crushability, then ranks the best warehouse slot options using practical fit and stability logic.
3. Improve Existing Positions evaluates vacancies, swaps and bounded three-product cycles. Inspect current/proposed route maps and objective values with a focus on case compatibility and stable pallet construction.
4. Follow a Sample Assignment compares identical case quantities on the explicit route and highlights support/crushability trade-offs in pallet formation.
5. Place a New Product checks every location in the approved zone, then ranks feasible vacancies and bounded displacement chains using nearby case dimensions, height, directional packaging compatibility, category match, expected frequency and relocation effort. The score is a proxy, not physical pallet validation.
6. QA Review saves an immutable scenario. Record reviewed before approved, with reviewer and notes. Approval does not execute moves, but it does create a decision record for safe pallet build planning.
7. Data and Validation supports CSVs, scenario JSON, configurable pilot geometry and a 5,000-SKU synthetic warehouse across five zones (5,280 pick faces, 14,400 order lines). Loading a demo replaces the active in-memory draft. Existing-layout exhaustive search is disabled in the UI above 500 SKUs; new-product placement is warehouse-scale.
8. Stakeholder Brief provides a downloadable pilot outline focused on pallet stability and picker safety.

The Warehouse Database page uses local SQLite (`data/smartslot.sqlite3`) by default, or PostgreSQL when configured. Product/location masters, picking history, versioned assignments, immutable proposals, QA decisions and audit history persist in the selected database. PostgreSQL requires sign-in. The legacy `data/scenarios.sqlite3` file is left untouched; export old draft snapshots using the previous version before upgrading, then import them as new drafts (old approvals are not transferred). See [database setup](docs/database.md).

## Modules and retained features

`models`, `validation`, `sample_data`, `evaluation`, `optimization`, `movement`, and `persistence` separate the decision workflow. Original SKU generation, random/PRIME assignment, heatmaps and truck-arrival helpers remain available for legacy experiments. They are not the grocery constraint engine. Legacy picking now traverses each order by aisle rather than making one dock trip per line.

The new “Place a New Product” workflow behaves like a guided decision tree: users enter case weight, dimensions, support, crushability, allowed levels and other slotting inputs, and the app recommends the best compatible slot while showing the reasoning path and candidate moves.

See [algorithm](docs/algorithm.md), [data dictionary](docs/data_dictionary.md) and [stakeholder brief / walkthrough / pilot](docs/stakeholder_brief.md).

## Limits

Heuristic search is bounded, not globally optimal. Existing-layout optimization performs at most three passes; three-cycles cover only the first twelve movable products. New-product search checks every location in the approved zone before ranking up to 40 occupied targets with at most 10,000 additional chain checks and the configured displacement depth. No feasible result means none found within those limits. No physical pallet simulation, layer packing, aggregate stacking-load proof, damage prediction, WMS/Vocollect integration, operational execution, enterprise identities or production approval controls are implemented. Shared rack-beam loads and geometric stock packing require measured data and a future model. Declared stock capacity is checked separately from upright case fit. Geometry/timing and synthetic case characteristics require local validation. Do not use illustrative load ratings as manufacturer specifications.

## SmartSlot QA placement walkthrough

1. In Data and Validation, load the 5,000-SKU synthetic warehouse (save existing drafts first).
2. Open Place a New Product. Enter the SKU, case weight, upright length/width/height,
   category and approved zone. Confirm measured stock, permitted levels and packaging
   ratings; the provided packaging defaults are illustrative, not specifications.
3. Set the maximum displacement depth (0 for vacancies only). Confirm the QA
   verification requirement and request recommendations.
4. Compare ranked results, actual immediate earlier/later neighbors in the same aisle,
   dimensional and directional scores, rejected constraints and move counts.
5. Choose a draft, then use the existing QA Review and Move Plan workflow.
   The app does not alter actual warehouse records or execute moves.

The five-zone test layout is fabricated. It is not a representation of a particular
distribution centre. See [algorithm](docs/algorithm.md) for score details and limits.


## Persistent database setup

For a synthetic demo, no external database is required. Load the 5,000-SKU demo,
open Warehouse Database and initialize the recorded baseline. To run the
authenticated PostgreSQL mode, configure the private deployment secrets described
in [database setup](docs/database.md). Never commit credentials or use actual
warehouse data without authorization.
