"""Measured bracket envelopes and unapproved anchor candidates; no placement."""
import argparse, csv, hashlib, json, zipfile
from pathlib import Path
from collections import Counter
from geometry.parser import parse_meshes
from catalog.loader import load_catalog


from beam_analyzer import envelope, section as x_section
from pole_analyzer import section as y_section


def measure(meshes):
    bounds = envelope([v for m in meshes for v in m['vertices']])
    if bounds is None or bounds['extent_xyz'][0] <= 0 or bounds['extent_xyz'][1] <= 0:
        raise ValueError('No positive X/Y extent')
    sections = {}
    for axis, fn in ((0, x_section), (1, y_section)):
        low, high = bounds['min_xyz'][axis], bounds['max_xyz'][axis]
        sections['xy'[axis]] = [fn(meshes, low+(high-low)*f) for f in (0,.05,.1,.25,.5,.75,.9,.95,1)]
    def center(s):
        return s['envelope']['center_xyz'] if s['envelope'] else None
    lo, hi = bounds['min_xyz'][0], bounds['max_xyz'][0]
    negative, positive = max(0,-lo), max(0,hi)
    candidates = {'status':'UNVERIFIED','origin_xyz':[0,0,0],
                  'negative_x_end_envelope_center_xyz':center(sections['x'][0]),
                  'positive_x_end_envelope_center_xyz':center(sections['x'][-1]),
                  'section_envelope_centers_xyz':{k:[center(s) for s in v] for k,v in sections.items()},
                  'mount_anchor':None,'contact_wire_anchor':None,'messenger_wire_anchor':None,
                  'installation_rotation':None,'anchors_verified':False}
    return bounds, sections, candidates, {'reach_negative':negative,'reach_positive':positive,
        'x_midpoint_m':bounds['center_xyz'][0], 'reach_difference_m':positive-negative,
        'envelope_bias': 'POSITIVE_X' if positive>negative+1e-8 else 'NEGATIVE_X' if negative>positive+1e-8 else 'BALANCED'}


def analyze(catalog, archive, output):
    objects=[o for o in load_catalog(catalog)['objects'] if o['component']=='bracket']
    if not objects: raise ValueError('No brackets')
    rows=[]; sections=[]; anchors=[]
    with zipfile.ZipFile(archive) as z:
        names={}
        for n in z.namelist(): names.setdefault(n.replace('\\','/').casefold(),[]).append(n)
        for o in objects:
            row={k:o[k] for k in ('index','filename','railway','structure','category2','category3','category4','candidates','definition')}
            try:
                matches=names.get(o['candidates'].replace('\\','/').casefold(),[])
                if len(matches)!=1: raise ValueError('Archive path not unique')
                data=z.read(matches[0]); meshes=parse_meshes(data)
                bounds,ss,aa,reach=measure(meshes)
                row.update(status='MEASURED',sha256=hashlib.sha256(data).hexdigest(),bounds=bounds,
                           height_m=bounds['extent_xyz'][1],width_m=bounds['extent_xyz'][0],depth_m=bounds['extent_xyz'][2], **reach, installation_anchors_verified=False)
                sections.append({'index':o['index'],'sections':ss}); anchors.append({'index':o['index'],**aa})
            except (ValueError,OSError,zipfile.BadZipFile) as e: row.update(status='REVIEW',error=str(e))
            rows.append(row)
    out=Path(output);out.mkdir(parents=True,exist_ok=True)
    summary={'objects':len(rows),'status':dict(Counter(r['status'] for r in rows)), 'geometry_verified':False,'installation_anchors_verified':False}
    for name,value in [('bracket_geometry',rows),('bracket_cross_sections',sections),('bracket_anchor_candidates',anchors),('bracket_summary',summary)]:
        (out/(name+'.json')).write_text(json.dumps(value,ensure_ascii=False,indent=2,allow_nan=False),encoding='utf-8')
    with (out/'bracket_geometry.csv').open('w',encoding='utf-8-sig',newline='') as f:
        w=csv.DictWriter(f,fieldnames=list(dict.fromkeys(k for r in rows for k in r)));w.writeheader();w.writerows(rows)
    return summary

if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('catalog');p.add_argument('--objects-zip',required=True);p.add_argument('-o',required=True);a=p.parse_args()
    s=analyze(a.catalog,a.objects_zip,a.o);print(json.dumps(s,ensure_ascii=False,indent=2));raise SystemExit(bool(s['status'].get('REVIEW')))
