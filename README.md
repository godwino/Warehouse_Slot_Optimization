# Warehouse Slot Optimization — Stable Pallet Planning for Grocery Pickers

A Streamlit decision-support app that helps warehouse QA and picking teams slot grocery cases so pallets are **stable, crush-resistant, and safer to build** — heavy, strong cases at the base, fragile cases protected on top — while still respecting pick-route efficiency.

Built by [Godwin Osayamwen](https://www.linkedin.com/in/godwinosa), Data Scientist in supply chain & operations analytics.

![Overview](docs/images/overview.png)

## Why it exists

Slotting usually optimizes travel distance alone. In grocery distribution that can put a heavy case after a fragile one in the pick sequence, so the pallet is built wrong: crushed product, unstable loads, rework, and safety risk. This tool balances case weight, dimensions, footprint, support, crushability, pick frequency, and slot capacity together, and explains every recommendation.

## Results on the included sample data

Synthetic demo data: 63 grocery cases, 144 locations, 2,400 order lines (30 days), aisles D3–D5.

| Metric | Baseline | Proposed (6 moves) |
|---|---|---|
| Pallet stability proxy | 0.751 | **0.774** |
| Heavy-after-fragile conflicts | 8 | **6** |
| Sequence objective (lower is better) | 0.380 | **0.251** |
| Constraint violations | 0 | 0 |

Reproduce: `python -m src.export_sample`, then use **Improve Existing Positions** in the app.

![Improve existing positions](docs/images/improve-positions.png)

## What it does

1. **Overview** — baseline stability score, top risks, recommendation summary.
2. **Place a New Product** — guided decision tree: enter weight, dimensions, support, crushability, allowed levels; get ranked compatible slots with reasoning and candidate displacement moves.
3. **Improve Existing Positions** — evaluates vacancies, swaps, and bounded three-product cycles; shows current/proposed layouts and objective values.
4. **Follow a Sample Assignment** — identical case quantities on the explicit route; highlights support/crushability trade-offs.
5. **QA Review and Move Plan** — saves an immutable scenario; reviewed → approved decision record. Approval does not execute moves.
6. **Data and Validation** — CSV import/export with strict templates, scenario JSON, demo route configuration.
7. **Stakeholder Brief** — downloadable pilot outline focused on pallet stability and picker safety.

## Run it

```bash
git clone https://github.com/godwino/Warehouse_Slot_Optimization.git
cd Warehouse_Slot_Optimization
python -m venv .venv
# Windows: .venv\Scripts\activate   |   macOS/Linux: source .venv/bin/activate
pip install -r requirements.txt
streamlit run app/streamlit_app.py
```

Tests (17):

```bash
python -m unittest discover -s tests -v
```

## How it works

- `src/models.py`, `validation.py` — product/location/order models, fit and data validation
- `src/evaluation.py` — sequence proxy, travel model, pallet stability proxy
- `src/optimization.py` — bounded feasible heuristic: vacancies, swaps, three-cycles (max 3 passes)
- `src/movement.py` — safe move sequencing with temporary staging
- `src/persistence.py` — SQLite scenario snapshots and QA review history
- `app/streamlit_app.py` — Streamlit interface

See [docs/algorithm.md](docs/algorithm.md), [docs/data_dictionary.md](docs/data_dictionary.md), and [docs/stakeholder_brief.md](docs/stakeholder_brief.md).

## Limits (honest ones)

Heuristic search is bounded, not globally optimal; an infeasible result means none found within the search caps. No physical pallet simulation, layer packing, stacking-load proof, damage prediction, or WMS integration. Synthetic case characteristics require local validation before operational use. Recommendations require QA review — this is decision support, not live warehouse execution.

## License

MIT
