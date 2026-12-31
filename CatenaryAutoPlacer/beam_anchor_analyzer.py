"""Dense X sections; geometric end-zone evidence, never approved connections."""
import argparse,csv,json,math,statistics,zipfile
from pathlib import Path
from catalog.geometry_loader import GeometryCatalog
from geometry.parser import parse_meshes
from beam_analyzer import envelope,section
from review_catalog import identity,digest,write_json


def analyze_mesh(meshes,step=.05):
    if not math.isfinite(step) or not .01<=step<=.25: raise ValueError('step must be 0.01..0.25 m')
    b=envelope([v for m in meshes for v in m['vertices']])
    if not b or b['extent_xyz'][0]<=0: raise ValueError('Empty or flat beam')
    lo,hi=b['min_xyz'][0],b['max_xyz'][0]; n=math.ceil((hi-lo)/step)
    if n>10000: raise ValueError('Too many sections')
    ss=[section(meshes,lo+(hi-lo)*i/n) for i in range(n+1)]
    mid=[s['envelope'] for s in ss if lo+.35*(hi-lo)<=s['x']<=lo+.65*(hi-lo) and s['envelope']]
    if not mid: raise ValueError('No middle section evidence')
    dims=[statistics.median(e['extent_xyz'][k] for e in mid) for k in (1,2)]
    suspect=b['extent_xyz'][1]>3
    def zone(seq):
        wide=[]
        for s in seq:
            e=s['envelope']
            if not e or abs(s['x']-seq[0]['x'])>.35*(hi-lo) or not any(e['extent_xyz'][k]>1.2*w+.01 for k,w in zip((1,2),dims)): break
            wide.append(s)
        if not wide: return None
        return dict(interval_x=sorted([wide[0]['x'],wide[-1]['x']]),transition_interval_x=sorted([wide[-1]['x'],seq[len(wide)]['x']]) if len(wide)<len(seq) else None,center_xyz_candidate=[statistics.median(s['envelope']['center_xyz'][k] for s in wide) for k in range(3)])
    left,right=(None,None) if suspect else (zone(ss),zone(ss[::-1]))
    return dict(bounds=b,section_count=len(ss),sample_spacing_m=(hi-lo)/n,origin_xyz=[0,0,0],geometry_y_range=[b['min_xyz'][1],b['max_xyz'][1]],middle_section_yz_extent=dims,possible_assembly=suspect,left_end_zone=left,right_end_zone=right,end_zone_center_spacing_m=right['center_xyz_candidate'][0]-left['center_xyz_candidate'][0] if left and right else None,left_connection_xyz=None,right_connection_xyz=None,support_span_m=None,approval_status='PENDING',placement_ready=False),ss


def build(catalog,archive,out,step=.05):
    rows=GeometryCatalog(catalog).select(component='beam'); out=Path(out)
    if out.exists(): raise ValueError('Output already exists')
    if not rows: raise ValueError('No beams')
    records=[]; profiles=[]
    with zipfile.ZipFile(archive) as z:
        names={}
        for name in z.namelist(): names.setdefault(name.replace('\\','/').casefold(),[]).append(name)
        for row in rows:
            ident=identity(row); matches=names.get(ident['path'].replace('\\','/').casefold(),[])
            if len(matches)!=1: raise ValueError(f'ZIP path missing/ambiguous: {ident["index"]}')
            data=z.read(matches[0])
            if digest(data)!=ident['sha256']: raise ValueError(f'Object changed: {ident["index"]}')
            m,ss=analyze_mesh(parse_meshes(data),step)
            if m['bounds']!=row['measurement']['bounds']: raise ValueError('Bounds mismatch')
            nominal=row['catalog']['nominal_length_m']
            records.append(dict(**ident,filename=row['catalog']['filename'],nominal_length_m=nominal,outer_length_m=m['bounds']['extent_xyz'][0],outer_minus_nominal_m=m['bounds']['extent_xyz'][0]-nominal,review_flags=row['review_flags'],**m)); profiles.append(dict(index=row['index'],sections=ss))
    out.mkdir(parents=True,exist_ok=False)
    summary=dict(objects=len(records),pending=len(records),sections=sum(r['section_count'] for r in records),possible_assembly=sum(r['possible_assembly'] for r in records),paired_end_zones=sum(r['end_zone_center_spacing_m'] is not None for r in records),placement_ready=0)
    write_json(out/'beam_anchor_review.json',dict(schema_version=1,catalog_sha256=digest(Path(catalog).read_bytes()),objects=records)); write_json(out/'dense_sections.json',profiles); write_json(out/'summary.json',summary)
    with (out/'beam_anchor_review.csv').open('w',encoding='utf-8-sig',newline='') as f:
        w=csv.DictWriter(f,fieldnames=list(records[0])); w.writeheader(); w.writerows(records)
    return summary

if __name__=='__main__':
    p=argparse.ArgumentParser(); p.add_argument('catalog'); p.add_argument('--objects-zip',required=True); p.add_argument('--step',type=float,default=.05); p.add_argument('-o',required=True); a=p.parse_args()
    try: print(json.dumps(build(a.catalog,a.objects_zip,a.o,a.step),indent=2))
    except (ValueError,OSError,KeyError,zipfile.BadZipFile) as e: p.exit(1,str(e)+'\n')
