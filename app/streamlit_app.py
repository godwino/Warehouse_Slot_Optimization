"""Stable pallet planning and picker support for grocery warehouse teams."""

import sys
import json
from pathlib import Path
from dataclasses import asdict, replace
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import pandas as pd
import streamlit as st
from sqlalchemy.exc import SQLAlchemyError
from src.models import Product, Config
from src.sample_data import sample, warehouse_sample, pallet_stress_sample
from src.validation import validate, csv_text, read_csv
from src.evaluation import compare, frequencies, sequence, pallet_stability_proxy, stable_recommendation_table
from src.optimization import place_new
from src.scalable_optimizer import optimize_warehouse
from app.analysis_ui import show_pallet_builder, show_executive, show_pilot, pallet_controls
from src.persistence import snapshot, restore
from app.database_ui import setup_database, authenticate_ui, show_database, show_qa_database, load_session
from src.movement import move_plan

ROOT = Path(__file__).resolve().parents[1]


def table(rows):
    return pd.DataFrame([asdict(x) for x in rows])


def main():
    st.set_page_config(page_title='Stable Pallet Planner | QA', layout='wide')
    st.title('Stable pallet planning for grocery pickers')
    st.caption('Sequential pallet compatibility • QA decision support')
    st.warning(
        'This demo focuses on stable pallet construction. It supports safety-aware '
        'case placement, not live warehouse execution. All recommendations still '
        'require QA review before use.'
    )
    try:
        database, require_login = setup_database()
        actor, role = authenticate_ui(database, require_login)
        if 'dataset' not in st.session_state:
            recorded = database.read_master(actor)
            if recorded:
                load_session(recorded[1], recorded[0])
            else:
                c = Config()
                p, l, o = sample(c)
                load_session(snapshot(p, l, o, c, {x.sku: x.location for x in p}))
    except (SQLAlchemyError, PermissionError, ValueError):
        st.error('Unable to load the planning database. Check the connection and account permissions.')
        st.stop()
    p, l, o, c, a = st.session_state.dataset
    page = st.sidebar.radio(
        'Workspace',
        ['Overview', 'Place a New Product', 'Improve Existing Positions',
         'Follow a Sample Assignment', '3D Pallet Builder', 'Executive Dashboard', 'Observed Pilot Results', 'QA Review and Move Plan',
         'Data and Validation', 'Warehouse Database', 'Stakeholder Brief']
    )
    st.sidebar.caption(f'Active dataset: {len(p):,} SKUs · {len(l):,} locations · {len({x.zone for x in l})} zones. Verify the source and route before use.')
    base = {x.sku: x.location for x in p if x.location}
    if page == 'Overview':
        st.write(
            'The main purpose of this tool is to help pickers and QA teams build '
            'safer, more stable grocery pallets. It balances case weight, dimensions, '
            'footprint, support, crushability, pick frequency and slot capacity so that '
            'heavy, strong cases can be positioned for the base while fragile or light '
            'cases are kept in safer upper positions.'
        )
        st.markdown(
            'Route logic uses the explicit pick sequence within each approved zone, with ascending bay numbers in each aisle.'
        )
        stability = pallet_stability_proxy(p, a, l)
        st.info(
            f"Pallet stability proxy: {stability['stability_score']:.3f} | "
            f"Heavy-after-fragile conflicts: {stability['heavy_after_fragile']}"
        )
        if stability['risk_flags']:
            st.write('Most relevant stability risks:')
            for flag in stability['risk_flags'][:5]:
                st.caption(f'- {flag}')

        recommendations = stable_recommendation_table(p, l, a)
        if recommendations:
            st.subheader('Stable pallet recommendation summary')
            st.dataframe(pd.DataFrame(recommendations), use_container_width=True)

        if all(x.sku in base for x in o):
            result = compare(p, l, o, base, a, c)
            st.dataframe(pd.DataFrame(result).T, use_container_width=True)
            st.caption(
                'Lower sequence proxy is preferred. Both columns use identical order lines. '
                'The route model follows the configured within-zone aisle order.'
            )
        st.json(asdict(c))

        product_summary = pd.DataFrame([
            {
                'SKU': item.sku,
                'Product': item.description,
                'Category': item.category,
                'Weight kg': item.weight_kg,
                'Cube m³': round(item.case_cube_m3, 4),
                'Footprint m²': round(item.footprint_m2, 4),
                'Support': item.support,
                'Crushability': item.crushability,
                'Pick visits/day': item.pick_visits_per_day,
                'Current slot': item.location,
            }
            for item in sorted(p, key=lambda x: (-x.weight_kg, x.crushability, x.description))
        ])
        st.subheader('Product stability summary')
        st.dataframe(product_summary, use_container_width=True)
        st.write(
            'No claims of safety, damage reduction, productivity gains or savings are '
            'established by these estimates; they are practical decision-support proxies '
            'for QA review.'
        )
    elif page == 'Improve Existing Positions':
        st.subheader('Warehouse-wide slot optimization')
        st.caption('Bounded vacancy/swap search by approved zone. It optimizes training-period co-pick sequence and adjacent case compatibility, not physical safety.')
        if a != base:
            st.warning('Re-running the optimizer replaces the active draft layout. Save it first. Unslotted new products must be handled separately.')
        with st.form('priorities'):
            penalty = st.number_input('Penalty per relocated SKU', 0., 1., float(c.move_penalty), step=.001, format='%.3f')
            tw = st.number_input('Frequency-weighted early-route preference', 0., 1., float(c.travel_weight), step=.01)
            adj = st.number_input('Adjacent-case compatibility weight', 0., 1., .15, step=.05)
            max_moves = st.slider('Maximum changed SKUs per zone', 1, 50, 10)
            targets = st.slider('Priority SKUs examined per zone', 10, 150, 60)
            guard = st.checkbox('Require 3D improvement on affected training assignments',value=False)
            checks = st.slider('3D candidate checks per zone (if enabled)', 1, 30, 12)
            strict_switch = st.checkbox('3D guard: also reject candidates with more modeled side switches')
            with st.expander('3D training guard assumptions'):
                pallet_cfg = pallet_controls('optimizer_guard')
            run = st.form_submit_button('Find feasible improvements', disabled=len(base)!=len(p))
        if run:
            try:
                cc = replace(c,move_penalty=penalty,travel_weight=tw)
                with st.spinner('Evaluating sparse co-pick relationships and compatible pick faces'):
                    r = optimize_warehouse(p,l,o,cc,moves_per_zone=max_moves,priority_limit=targets,adjacency_weight=adj,
                                            pallet_guard=guard,pallet_checks_per_zone=checks,pallet_config=pallet_cfg,strict_side_switches=strict_switch)
                a=r['assignment'];c=cc
                st.session_state.dataset=(p,l,o,c,a)
                st.session_state.result=(st.session_state.dataset,r)
                st.session_state.pop('pallet_comparison',None)
                st.session_state.pop('pallet_visual',None)
            except (ValueError,RuntimeError) as e:
                st.error(str(e))
        state=st.session_state.get('result')
        if isinstance(state,tuple) and state[0] is st.session_state.dataset:
            r=state[1]
            st.info(r['status'])
            c1,c2,c3=st.columns(3)
            c1.metric('Changed SKUs',r['products_moved'])
            c2.metric('Training order lines',r['training_lines'])
            c3.metric('Held-out order lines',r['holdout_lines'])
            if r['holdout_sequence_before'] is not None:
                st.write(f"Held-out sequence proxy (lower preferred): {r['holdout_sequence_before']:.4f} → {r['holdout_sequence_after']:.4f}")
            st.dataframe(r['zones'])
            st.caption(f"Candidate checks: {r['candidate_checks']:,}. Search is bounded; no global optimality guarantee. An improving training objective does not guarantee a better evaluation result.")
            if r['pallet_training_guard']:
                st.caption('3D guard: require improved modeled time or placement completion without worsening exceptions or unmodeled access on up to three affected training assignments. The optional stricter switch rule also requires no increase in side switches. Holdout data is never used to accept a move.')
        zone=st.selectbox('Show zone locations',sorted({x.zone for x in l}))
        cols=st.columns(2);ps={x.sku:x for x in p}
        for col,label,layout in [(cols[0],'Recorded aisle map',base),(cols[1],'Proposed aisle map',a)]:
            inv={v:k for k,v in layout.items()}
            rows=[]
            for loc in sorted((x for x in l if x.zone==zone),key=lambda x:x.route):
                sku=inv.get(loc.location_id,'EMPTY');prod=ps.get(sku)
                rows.append({'aisle':loc.aisle,'bay':loc.bay,'slot':loc.location_id,'SKU':sku,
                             'description':prod.description if prod else '', 'locked':loc.locked or bool(prod and prod.locked)})
            col.subheader(label);col.dataframe(rows,height=400)
        moves=[{'SKU':s,'from':base.get(s,'NEW'),'to':dest,'zone':ps[s].zone,
                'product':ps[s].description} for s,dest in a.items() if base.get(s)!=dest]
        st.write('Proposed changed pick faces')
        st.dataframe(moves)
        st.download_button('Download proposed changes (CSV)',pd.DataFrame(moves).to_csv(index=False),'proposed_slots.csv')
        st.caption('Use 3D Pallet Builder and Executive Dashboard to evaluate the proposal before QA review.')
    elif page == 'Place a New Product':
        st.subheader('New product placement')
        st.caption('Enter the measured case weight and dimensions, confirm its approved zone and packaging constraints, then compare ranked pick faces.')
        if a != base:
            st.warning('An unsaved proposed layout is active. New-product recommendations start from the recorded master, not this proposal. Save or review your current scenario before replacing it.')
        with st.form('new'):
            left, right = st.columns(2)
            with left:
                sku = st.text_input('SKU', 'NEW-001')
                desc = st.text_input('Description', 'New grocery case')
                category = st.text_input('Category (match the product master)', 'Juice')
                zone = st.selectbox('Approved zone', sorted({x.zone for x in l}))
                weight = st.number_input('Case weight (kg)', .1, 1000., 12.)
                length = st.number_input('Length (cm)', .1, 500., 40.)
                width = st.number_input('Width (cm)', .1, 500., 30.)
                height = st.number_input('Height (cm)', .1, 500., 25.)
            with right:
                pack = st.selectbox('Packaging', ['carton', 'rigid jug', 'tray', 'shrink wrap', 'bag', 'fragile carton'])
                st.caption('Packaging ratings below are demo defaults, not measured specifications. Confirm them with QA.')
                support = st.slider('Base/support suitability', 0., 1., .5)
                crush = st.slider('Crushability', 0., 1., .5)
                top_load = st.number_input('Declared maximum top load (kg)', 0., 1000., 0.)
                stock = st.number_input('Required pick-face cases', 1, 10000, 4)
                levels = st.multiselect('Allowed placement levels', sorted({str(x.level) for x in l}), default=[str(min(x.level for x in l))])
                freq = st.number_input('Expected line frequency over 30 days (0 = unknown)', 0., 10000., 0.)
                depth = st.selectbox('Maximum existing-product displacements', [0, 1, 2, 3], index=1)
            confirmed = st.checkbox('I understand that packaging/rack ratings and all relocation recommendations need QA verification.')
            submitted = st.form_submit_button('Recommend best slot')
        if submitted:
            st.session_state.pop('placement', None)
            if not confirmed or not levels:
                st.error('Confirm the QA verification requirement and select at least one permitted level.')
            else:
                new = Product(sku.strip(), desc.strip(), category.strip(), zone, weight, length, width, height, pack,
                              support, crush, top_load, expected_frequency=freq, required_stock=stock,
                              allowed_levels='|'.join(levels),
                              crushability_category='high' if crush > .7 else 'low' if crush < .3 else 'medium')
                try:
                    with st.spinner('Checking compatible locations and neighboring cases'):
                        r = place_new(new, p, l, o, c, depth)
                    st.session_state.placement = (new, r, st.session_state.dataset)
                except ValueError as e:
                    st.error(str(e))
        if 'placement' in st.session_state:
            new, r, source = st.session_state.placement
            if source is not st.session_state.dataset:
                st.session_state.pop('placement', None)
                st.info('Dataset changed; run the recommendation again.')
                return
            st.info(r['status'])
            st.caption(f"Evaluated {r['direct_checks']:,} zone locations and {r['chain_checks']:,} chain checks. Ranking is an illustrative compatibility proxy, not a safety rating.")
            if r['search_truncated']:
                st.caption('Occupied-location search was bounded; better relocation chains may exist.')
            if not r['options']:
                st.warning('No feasible placement found. Verify measurements and constraints; do not bypass the approved zone or physical limits.')
                st.write(r['rejection_counts'])
            else:
                best = r['options'][0]
                m1, m2, m3 = st.columns(3)
                m1.metric('Recommended pick face', best['location'])
                m2.metric('Compatibility score', f"{best['score']:.1f}/100")
                m3.metric('Existing SKUs moved', best['existing_moves'])
                by_id = {x.location_id: x for x in l}
                ranked = []
                for i, opt in enumerate(r['options']):
                    slot = by_id[opt['location']]
                    ranked.append({'Rank': i + 1, 'Pick face': opt['location'],
                                   'Score / 100': opt['score'], 'Existing moves': opt['existing_moves'],
                                   'Aisle': slot.aisle, 'Bay': slot.bay,
                                   'Earlier / later neighbors': ' | '.join(f"{n['direction']}: {n['description']}" for n in opt['neighbors']) or 'No immediate occupied neighbor'})
                st.dataframe(pd.DataFrame(ranked), use_container_width=True)
                st.download_button('Download ranked recommendations (CSV)', pd.DataFrame(ranked).to_csv(index=False), 'new_product_recommendations.csv')
                for i, opt in enumerate(r['options'][:3]):
                    with st.expander(f"Recommendation #{i + 1}: {opt['location']}"):
                        st.write(opt['explanation'])
                        st.write('Score components (higher is better, except relocation penalty):')
                        st.json({k: round(v, 3) for k, v in opt['components'].items()})
                        st.write('Adjacent cases in picking direction:')
                        st.dataframe(opt['neighbors'])
                        st.write('Proposed movements — not executed:')
                        st.dataframe(opt['plan']['steps'])
                        if st.button('Use as draft scenario', key=f'option{i}-{new.sku}', disabled=a != base):
                            st.session_state.dataset = (p + [new], l, o, c, opt['assignment'])
                            st.session_state.pop('placement', None)
                            st.rerun()
    elif page == 'Follow a Sample Assignment':
        ids = sorted({(x.date, x.assignment_id) for x in o})
        selected = st.selectbox('Assignment (one zone pallet)', ids)
        lines = [x for x in o if (x.date, x.assignment_id) == selected]
        ps = {x.sku: x for x in p}
        for col, label, layout in zip(st.columns(2), ['Before collection order', 'After collection order'], [base, a]):
            col.subheader(label)
            col.dataframe([
                {'pick': i + 1, 'SKU': x.sku, 'description': ps[x.sku].description, 'cases': x.qty, 'slot': layout[x.sku], 'support': ps[x.sku].support, 'crushability': ps[x.sku].crushability}
                for i, x in enumerate(sequence(lines, layout, l))
            ])
        st.write('The same products and quantities follow explicit route sequence. Earlier supporting cases may improve the proxy. This illustration does not model layers, placement orientation, total top load or physical stability in detail.')
    elif page == '3D Pallet Builder':
        show_pallet_builder(st.session_state.dataset)
    elif page == 'Executive Dashboard':
        show_executive(st.session_state.dataset)
    elif page == 'Observed Pilot Results':
        show_pilot()
    elif page == 'QA Review and Move Plan':
        show_qa_database(database, actor, role, (p, l, o, c, a))
    elif page == 'Warehouse Database':
        show_database(database, actor, role, (p, l, o, c, a))
    elif page == 'Data and Validation':
        st.write('Import all three CSVs together. Validation is atomic: any error keeps the current dataset. Templates include all columns; booleans use true/false. Stock capacity and rack limits are declared values, not inferred from case volume.')
        uploads = {}
        search = st.text_input('Search master tables')
        for kind, rows in [('products', p), ('locations', l), ('orders', o)]:
            with st.expander(kind.title()):
                st.download_button('Download template', csv_text(kind), f'{kind}_template.csv', key=f't{kind}')
                st.download_button('Download data', csv_text(kind, rows), f'{kind}.csv', key=f'd{kind}')
                uploads[kind] = st.file_uploader(f'{kind} CSV', type='csv')
                df = table(rows)
                if search:
                    df = df[df.astype(str).apply(lambda x: x.str.contains(search, case=False, regex=False)).any(axis=1)]
                st.dataframe(df)
        if st.button('Validate and load CSV bundle'):
            if not all(uploads.values()):
                st.error('Select products, locations and orders CSVs')
            else:
                parsed = {}
                errors = []
                for kind, f in uploads.items():
                    try:
                        parsed[kind], err = read_csv(kind, f.getvalue().decode('utf-8-sig'))
                        errors += err
                    except UnicodeError:
                        errors.append(f'{kind}: UTF-8 required')
                if not errors:
                    errors = validate(parsed['products'], parsed['locations'], parsed['orders'])
                if not errors:
                    try:
                        pp, ll, oo = parsed['products'], parsed['locations'], parsed['orders']
                        aa = {x.sku: x.location for x in pp if x.location}
                        restore(snapshot(pp, ll, oo, c, aa))
                        load_session(snapshot(pp, ll, oo, c, aa))
                        st.rerun()
                    except ValueError as e:
                        errors.append(str(e))
                for error in errors:
                    st.error(error)
        st.subheader('Synthetic warehouse-scale test')
        st.write('Load 5,000 fabricated products across five zones and 5,280 test pick faces. This replaces the active in-memory dataset; save your scenario first.')
        if st.button('Load 5,000-SKU synthetic warehouse'):
            pp, ll, oo, cc = warehouse_sample()
            load_session(snapshot(pp, ll, oo, cc, {x.sku: x.location for x in pp}))
            st.session_state.pop('placement', None)
            st.session_state.pop('result', None)
            st.rerun()
        st.subheader('Two-SKU controlled sequence example')
        st.caption('Deliberately constructed synthetic stress test: fragile cartons precede water cases. It demonstrates model behavior only, not expected operational savings. Loading replaces the active draft.')
        if st.button('Load pallet sequence stress test'):
            pp,ll,oo,cc=pallet_stress_sample()
            load_session(snapshot(pp,ll,oo,cc,{x.sku:x.location for x in pp}))
            st.rerun()
        st.subheader('Observed picking frequency and case velocity')
        st.dataframe(pd.DataFrame(frequencies(o)).T)
        with st.form('config'):
            aisles = st.text_input('Aisle route order', c.aisle_order)
            start = st.number_input('Lowest bay', 0, 1000, c.start_number)
            end = st.number_input('Highest bay', 0, 1000, c.end_number)
            spacing = st.number_input('Illustrative bay spacing (m)', .1, 100., c.bay_spacing_m)
            aisle_space = st.number_input('Illustrative aisle spacing (m)', .1, 100., c.aisle_spacing_m)
            speed = st.number_input('Assumed walking speed (m/s)', .1, 5., c.walking_mps)
            handling = st.number_input('Assumed handling seconds/case', 0., 300., float(c.handling_seconds))
            if st.form_submit_button('Generate fresh synthetic pilot with configuration'):
                cc = Config(aisles, start, end, spacing, aisle_space, speed, handling, c.move_penalty, c.travel_weight)
                try:
                    pp, ll, oo = sample(cc)
                    load_session(snapshot(pp, ll, oo, cc, {x.sku: x.location for x in pp}))
                    st.rerun()
                except ValueError as e:
                    st.error(str(e))
        imported = st.file_uploader('Import scenario JSON', type='json')
        if imported and st.button('Validate and load scenario'):
            try:
                load_session(json.loads(imported.getvalue()))
                st.rerun()
            except (ValueError, KeyError, TypeError) as e:
                st.error(f'Invalid scenario: {e}')
        st.write('Infeasible example: change a case to 200 cm long, 100 kg or an unapproved zone; placement must fail.')
    else:
        text = (ROOT / 'docs' / 'stakeholder_brief.md').read_text(encoding='utf-8')
        st.markdown(text)
        st.download_button('Download printable stakeholder brief', text, 'stakeholder_brief.md')


if __name__ == '__main__':
    main()
