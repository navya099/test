"""Dense pole section evidence. Candidates are not installation approvals."""
import argparse, csv, json, math, statistics, zipfile
from pathlib import Path
from catalog.geometry_loader import GeometryCatalog
from geometry.parser import parse_meshes
from pole_analyzer import envelope, section
from review_catalog import identity, digest, write_json


def analyze_mesh(meshes, step=0.05):
    if not math.isfinite(step) or not 0.01 <= step <= 0.25:
        raise ValueError('step must be 0.01..0.25 m')
    b = envelope([v for m in meshes for v in m['vertices']])
    if not b or b['extent_xyz'][1] <= 0: raise ValueError('Empty or flat pole')
    lo, hi = b['min_xyz'][1], b['max_xyz'][1]
    n = math.ceil((hi-lo)/step)
    if n > 10000: raise ValueError('Too many sections')
    ss = [section(meshes, lo+(hi-lo)*i/n) for i in range(n+1)]
    mid = [s['envelope'] for s in ss if lo+.35*(hi-lo)<=s['y']<=lo+.8*(hi-lo) and s['envelope']]
    if not mid: raise ValueError('No shaft section evidence')
    axis = [statistics.median(e['center_xyz'][k] for e in mid) for k in (0,2)]
    widths = [statistics.median(e['extent_xyz'][k] for e in mid) for k in (0,2)]
    # Lower contiguous widened envelope, not semantic identification of concrete.
    wide = []
    for s in ss:
        e=s['envelope']
        if not e or s['y']>lo+.35*(hi-lo) or not any(e['extent_xyz'][k]>1.5*w+0.01 for k,w in zip((0,2),widths)): break
        wide.append(s['y'])
    transition = [wide[-1],ss[len(wide)]['y']] if wide and len(wide)<len(ss) else None
    return dict(bounds=b,section_count=len(ss),sample_spacing_m=(hi-lo)/n,shaft_axis_xz_candidate=axis,shaft_width_xz_candidate=widths,shaft_center_max_deviation_m=max(math.hypot(e['center_xyz'][0]-axis[0],e['center_xyz'][2]-axis[1]) for e in mid),lower_widened_region_candidate_y=[lo,wide[-1]] if wide else None,transition_interval_y=transition,origin_xyz=[0,0,0],pole_top_y=hi,foundation_bottom_y=None,foundation_top_y=None,ground_reference_y=None,shaft_axis_xz=None,beam_connection_xyz=None,bracket_mount_zone=None,approval_status='PENDING',placement_ready=False),ss


def build(catalog,archive,out,step=.05):
    rows=GeometryCatalog(catalog).select(component='pole'); out=Path(out)
    if not rows: raise ValueError('No poles')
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
            records.append(dict(**ident,filename=row['catalog']['filename'],**m)); profiles.append(dict(index=row['index'],sections=ss))
    out.mkdir(parents=True,exist_ok=False)
    summary=dict(objects=len(records),pending=len(records),sections=sum(r['section_count'] for r in records),lower_widened_candidates=sum(r['transition_interval_y'] is not None for r in records),placement_ready=0)
    write_json(out/'pole_anchor_review.json',dict(schema_version=1,catalog_sha256=digest(Path(catalog).read_bytes()),objects=records)); write_json(out/'dense_sections.json',profiles); write_json(out/'summary.json',summary)
    with (out/'pole_anchor_review.csv').open('w',encoding='utf-8-sig',newline='') as f:
        keys=list(records[0]); w=csv.DictWriter(f,fieldnames=keys); w.writeheader(); w.writerows(records)
    return summary

if __name__=='__main__':
    p=argparse.ArgumentParser(); p.add_argument('catalog'); p.add_argument('--objects-zip',required=True); p.add_argument('--step',type=float,default=.05); p.add_argument('-o',required=True); a=p.parse_args()
    try: print(json.dumps(build(a.catalog,a.objects_zip,a.o,a.step),indent=2))
    except (ValueError,OSError,KeyError,zipfile.BadZipFile) as e: p.exit(1,str(e)+'\n')
