"""Visual modeled pallet comparisons and executive scenario analysis."""
import pandas as pd
import plotly.graph_objects as go
import streamlit as st
from dataclasses import asdict
from src.pallet_builder import PalletConfig, build_pallet, compare_pallets, business_impact
from src.movement import move_plan

COLORS=['#4477AA','#66CCEE','#228833','#CCBB44','#EE6677','#AA3377','#BBBBBB']


def pallet_controls(prefix):
    st.caption('Illustrative modeling inputs — enter only verified dimensions/limits for authorized pilot evaluation. Not an approved stacking or ergonomic specification.')
    cols=st.columns(4)
    length=cols[0].number_input('Pallet length (cm)',20.,300.,121.92,key=prefix+'_l')
    width=cols[1].number_input('Pallet width (cm)',20.,300.,101.6,key=prefix+'_w')
    height=cols[2].number_input('Height envelope (cm)',20.,300.,150.,key=prefix+'_h')
    load=cols[3].number_input('Model load limit (kg)',1.,2000.,500.,key=prefix+'_kg')
    cols=st.columns(2)
    side=cols[0].selectbox('Preferred working side (model)', ['front','left','right','back'],key=prefix+'_side')
    reach=cols[1].number_input('Approach-distance proxy (cm)',1.,300.,65.,key=prefix+'_reach')
    cols=st.columns(3)
    handling=cols[0].number_input('Assumed seconds per case',0.,120.,5.,key=prefix+'_handle')
    switch=cols[1].number_input('Assumed seconds per side switch',0.,120.,3.,key=prefix+'_switch')
    exception=cols[2].number_input('Assumed seconds per placement/access exception',0.,300.,15.,key=prefix+'_exception')
    return PalletConfig(length,width,height,load,side,reach,handling,switch,exception)


def pallet_figure(result,c,categories):
    fig=go.Figure()
    for b in result['boxes']:
        x,y,z=b['x'],b['y'],b['z']; l,w,h=b['length'],b['width'],b['height']
        color=COLORS[categories.index(b['category'])%len(COLORS)]
        xyz=[(x,y,z),(x+l,y,z),(x+l,y+w,z),(x,y+w,z),
             (x,y,z+h),(x+l,y,z+h),(x+l,y+w,z+h),(x,y+w,z+h)]
        xx,yy,zz=zip(*xyz)
        fig.add_trace(go.Mesh3d(x=xx,y=yy,z=zz,i=[0,0,4,4,0,0,1,1,2,2,3,3],
                               j=[1,2,5,6,1,5,2,6,3,7,0,4],k=[2,3,6,7,5,4,6,5,7,6,4,7],
                               color=color,opacity=.91,flatshading=True,
                               hovertemplate=f"Pick #{b['case_number']} · {b['sku']}<br>{b['weight']:.1f} kg · {b['access_side']}<br>Modeled load above: {b['load_above']:.1f} kg<extra></extra>",
                               name=b['sku'],showlegend=False))
        edges=[(0,1),(1,2),(2,3),(3,0),(4,5),(5,6),(6,7),(7,4),(0,4),(1,5),(2,6),(3,7)]
        ex=[];ey=[];ez=[]
        for i,j in edges:
            ex.extend([xx[i],xx[j],None]);ey.extend([yy[i],yy[j],None]);ez.extend([zz[i],zz[j],None])
        fig.add_trace(go.Scatter3d(x=ex,y=ey,z=ez,mode='lines',line=dict(color='#243447',width=2),hoverinfo='skip',showlegend=False))
    fig.add_trace(go.Scatter3d(x=[0,c.length_cm,c.length_cm,0,0],y=[0,0,c.width_cm,c.width_cm,0],z=[0]*5,
                               mode='lines',line=dict(color='#8B6342',width=8),showlegend=False,name='Pallet boundary'))
    fig.update_layout(height=425,margin=dict(l=0,r=0,t=0,b=0),scene=dict(
        xaxis=dict(title='Length (cm)',range=[0,c.length_cm]),
        yaxis=dict(title='Width (cm)',range=[0,c.width_cm]),
        zaxis=dict(title='Height (cm)',range=[0,c.height_cm]),
        aspectmode='data',camera=dict(eye=dict(x=1.55,y=-1.9,z=1.35))))
    return fig


def show_pallet_builder(dataset):
    p,l,o,c,a=dataset
    base={x.sku:x.location for x in p if x.location}
    st.subheader('Sequential 3D pallet builder')
    st.write('Compare the exact same cases in current and proposed picking order. The heuristic keeps placed cases fixed and flags geometric placement exceptions instead of silently rearranging them.')
    if not o:
        st.info('Load picking history to simulate an assignment.')
        return
    zones=sorted({x.zone for x in o})
    zone=st.selectbox('Picking zone',zones,key='pallet_zone')
    ids=sorted({(x.date,x.assignment_id) for x in o if x.zone==zone})
    if st.checkbox('Only assignments whose pick order changes',key='pallet_changed'):
        route={x.location_id:x.route for x in l}
        groups={}
        for line in o:
            if line.zone==zone:
                groups.setdefault((line.date,line.assignment_id),[]).append(line)
        ids=[k for k in ids if [x.sku for x in sorted(groups[k],key=lambda x:route[base[x.sku]])] !=
             [x.sku for x in sorted(groups[k],key=lambda x:route[a[x.sku]])]]
        if not ids:
            st.info('No changed pick order was found in this zone history. Select another zone or clear the filter.')
            return
    selected=st.selectbox('Picking assignment',ids,key='pallet_assignment')
    lines=[x for x in o if x.zone==zone and (x.date,x.assignment_id)==selected]
    with st.form('pallet_settings'):
        cfg=pallet_controls('pallet')
        run=st.form_submit_button('Simulate current and proposed pallets')
    if run:
        try:
            before=build_pallet(lines,p,l,base,cfg);after=build_pallet(lines,p,l,a,cfg)
            st.session_state.pallet_visual=(dataset,zone,selected,cfg,before,after)
        except ValueError as e:
            st.error(str(e))
            st.session_state.pop('pallet_visual',None)
    state=st.session_state.get('pallet_visual')
    if not state or state[0] is not dataset or state[1:3]!=(zone,selected):
        return
    _,_,_,cfg,before,after=state
    categories=sorted({b['category'] for r in (before,after) for b in r['boxes']})
    st.caption('Rendered placements are computed geometric hypotheses; not safety validation or work instructions.')
    for col,label,result in zip(st.columns(2),('Current layout','Proposed layout'),(before,after)):
        with col:
            st.markdown(f'**{label}**')
            c1,c2=st.columns(2)
            c1.metric('Cases placed',f"{result['placed_cases']}/{result['requested_cases']}")
            c2.metric('Modeled side switches',result['side_switches'])
            st.plotly_chart(pallet_figure(result,cfg,categories),use_container_width=True,key='3d_'+label)
            st.write(f"Placement exceptions: {result['placement_exceptions']} | Access unmodeled: {result['unmodeled_access_cases']} | Unattempted: {result['unattempted_cases']}")
            with st.expander('Case-by-case sequence'):
                st.dataframe(result['steps'])
                if result['exceptions']: st.dataframe(result['exceptions'])
    st.caption('Full planar support, no overlap, assumed cumulative vertical loads, and pallet envelope/weight constraints are modeled. Center of gravity, friction, stretch-wrap, dynamic forces, compression tolerances and actual ergonomics are not verified.')


def show_executive(dataset):
    p,l,o,c,a=dataset
    base={x.sku:x.location for x in p if x.location}
    st.subheader('Executive impact dashboard')
    cols=st.columns(4)
    for col,title,value in zip(cols,('SKUs','Zones','Pick faces','Proposed changed SKUs'),
                              (len(p),len({x.zone for x in l}),len(l),sum(base.get(s)!=v for s,v in a.items()))):
        col.metric(title,f'{value:,}')
    st.info('Test prospective changes on the same historical assignment sample. These are modeled comparisons, not proven damage, safety or productivity gains.')
    if not o:
        st.warning('Picking history is needed for the paired benchmark.')
        return
    with st.form('impact_settings'):
        with st.expander('Pallet and handling assumptions',expanded=False):
            cfg=pallet_controls('exec')
        per_zone=st.slider('Evaluation assignments per zone',1,25,8)
        diagnostic=st.checkbox('Diagnostic only: changed pick orders (not representative; no annual extrapolation)')
        annual=st.number_input('Assumed annual assignments',0,10000000,100000)
        wage=st.number_input('Illustrative labour cost per hour (CAD)',0.,200.,30.)
        minutes=st.number_input('Assumed labour minutes per move-plan action',0.,120.,10.)
        submitted=st.form_submit_button('Run paired evaluation')
    if submitted:
        try:
            with st.spinner('Simulating identical chronological evaluation assignments'):
                comparison=compare_pallets(p,l,o,base,a,cfg,max_per_zone=per_zone,diagnostic_only=diagnostic)
                plan=move_plan(p,l,a)
                impact=business_impact(comparison,annual,wage,len(plan['steps']),minutes) if plan['safe'] and comparison['assignments'] and not diagnostic else None
                st.session_state.pallet_comparison=(dataset,comparison,impact)
        except ValueError as e:
            st.error(str(e));st.session_state.pop('pallet_comparison',None)
    state=st.session_state.get('pallet_comparison')
    if not state or state[0] is not dataset:
        st.caption('Run the paired evaluation after making or loading a layout proposal.')
        return
    _,comparison,impact=state
    if not comparison['assignments']:
        st.info('The selected evaluation set has no changed pick sequences. Try the representative sample or another layout.')
        return
    b=comparison['totals']['current'];v=comparison['totals']['proposed']
    st.caption(f"{comparison['assignments']} paired assignments · {'Chronological late-period sample (held out by scalable optimizer)' if comparison['held_out'] else 'Same-period sample; no separate holdout available'} · Workload SHA-256: {comparison['workload_sha256'][:16]}…")
    cols=st.columns(3)
    cols[0].metric('Proposed first-attempt rate',f"{100*v['first_attempt_rate']:.1f}%",f"{100*(v['first_attempt_rate']-b['first_attempt_rate']):+.1f} pp")
    cols[1].metric('Proposed placement exceptions',int(v['placement_exceptions']),int(v['placement_exceptions']-b['placement_exceptions']),delta_color='inverse')
    cols[2].metric('Proposed side switches',int(v['side_switches']),int(v['side_switches']-b['side_switches']),delta_color='inverse')
    df=pd.DataFrame({'Current':[b['placement_exceptions'],b['side_switches'],b['alternate_face_cases'],b['unmodeled_access_cases']],
                     'Proposed':[v['placement_exceptions'],v['side_switches'],v['alternate_face_cases'],v['unmodeled_access_cases']]},
                    index=['Placement exceptions','Side switches','Nonpreferred-side cases','Unmodeled access'])
    st.bar_chart(df)
    st.write('Pallet envelope utilization and first-attempt placement (%)')
    st.bar_chart(pd.DataFrame({'Current':[100*b['mean_utilization'],100*b['first_attempt_rate']],
                              'Proposed':[100*v['mean_utilization'],100*v['first_attempt_rate']]},
                             index=['Mean envelope utilization','First-attempt placement']))
    if comparison['diagnostic_only']:
        st.info('Changed-order diagnostic sample only: selected because pick order changed, not representative of all assignments. No annual extrapolation.')
    elif impact is None:
        st.warning('No cost estimate: the proposed movement plan did not pass modeled feasibility.')
    elif impact['incomplete_simulation']:
        st.warning('Cost extrapolation withheld: at least one sampled assignment exceeded the bounded case limit.')
    elif v['placement_exceptions'] > b['placement_exceptions']:
        st.warning('Proposed layout produced more modeled placement exceptions. Do not interpret timing arithmetic as a recommendation to implement it.')
        st.write('Revise the layout or investigate representative assignments.')
    else:
        st.subheader('Illustrative labour-capacity scenario (CAD)')
        cols=st.columns(3)
        cols[0].metric('Seconds recovered / assignment',f"{impact['seconds_per_assignment']:+.1f}")
        cols[1].metric('Annual capacity value',f"${impact['annual_labor_capacity_value']:,.0f}")
        cols[2].metric('First-year net modeled value',f"${impact['first_year_net_modeled_value']:,.0f}")
        st.write(f"One-time assumed relocation labour: CAD {impact['one_time_relocation_labor_cost']:,.0f}. Negative results are retained. Capacity recovered is not guaranteed payroll or cash savings; no damage savings are inferred.")
    rows=pd.DataFrame(comparison['rows'])
    st.write('Paired assignment detail')
    st.dataframe(rows)
    st.download_button('Download paired evaluation (CSV)',rows.to_csv(index=False),'paired_pallet_evaluation.csv')
    export_impact = impact if impact and not impact['incomplete_simulation'] and v['placement_exceptions']<=b['placement_exceptions'] else None
    st.download_button('Download evaluation report (JSON)',pd.Series({'comparison':comparison,'illustrative_impact':export_impact}).to_json(indent=2),'pallet_report.json')


def show_pilot():
    from src.pilot_metrics import template, summarize_pilot
    st.subheader('Observed pilot results')
    st.write('This page is separate from synthetic model estimates. Use authorized, aggregated shift observations only. Compare the same zone, similar case mix and comparable shifts; descriptive differences are not causal proof.')
    st.download_button('Download pilot measurement template',template(),'pilot_measurements_template.csv')
    st.caption('One row per phase, zone and shift ID; case exposure, assignment count, unique damaged/rehandled cases, pallet rebuilds and time in minutes.')
    upload=st.file_uploader('Authorized pilot observations (CSV)',type='csv')
    if upload:
        try:
            rows=summarize_pilot(upload.getvalue().decode('utf-8-sig'))
            df=pd.DataFrame(rows)
            st.dataframe(df)
            st.download_button('Download pilot rate summary',df.to_csv(index=False),'pilot_rate_summary.csv')
            for zone,g in df.groupby('zone'):
                if set(g.phase)!={'before','after'}:
                    st.warning(f'{zone}: paired periods are missing. No before/after comparison.')
                    continue
                st.subheader(zone)
                st.bar_chart(g.set_index('phase')[['damage_per_1000_cases','rehandled_per_1000_cases']])
                st.bar_chart(g.set_index('phase')[['pick_minutes_per_assignment']])
            st.caption('Counts and denominators remain visible. Investigate differences in SKU mix, workload, season, staffing and confounding; use measured site stop criteria and QA/Operations approval before real changes.')
        except (ValueError,UnicodeError) as e:
            st.error(str(e))
