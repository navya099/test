"""Measured beam envelopes and unapproved anchor candidates; no placement."""
import argparse, csv, hashlib, json, zipfile
from pathlib import Path
from collections import Counter
from geometry.parser import parse_meshes
from catalog.loader import load_catalog


def envelope(points):
    if not points:
        return None
    lo = [min(p[i] for p in points) for i in range(3)]
    hi = [max(p[i] for p in points) for i in range(3)]
    return {'min_xyz': lo, 'max_xyz': hi, 'extent_xyz': [b-a for a,b in zip(lo,hi)],
            'center_xyz': [(a+b)/2 for a,b in zip(lo,hi)]}


def section(meshes, x, tol=1e-8):
    # Intersect face edges with a X-normal plane; not a solid contour solver.
    points = set()
    for m in meshes:
        for face in m['faces']:
            for i,j in zip(face, face[1:]+face[:1]):
                a,b = m['vertices'][i],m['vertices'][j]
                da,db = a[0]-x,b[0]-x
                if abs(da)<=tol: points.add((x,a[1],a[2]))
                if abs(db)<=tol: points.add((x,b[1],b[2]))
                if da*db<0 and abs(da)>tol and abs(db)>tol:
                    t=da/(da-db)
                    points.add((x,a[1]+t*(b[1]-a[1]),a[2]+t*(b[2]-a[2])))
    return {'x':x,'point_count':len(points),'envelope':envelope(points)}


def measure(meshes):
    bounds=envelope([v for m in meshes for v in m['vertices']])
    if bounds is None or bounds['extent_xyz'][0]<=0: raise ValueError('No positive X extent')
    low,high=bounds['min_xyz'][0],bounds['max_xyz'][0]
    sections=[section(meshes,low+(high-low)*f) for f in (0,.05,.1,.25,.5,.75,.9,.95,1)]
    def center(s): return s['envelope']['center_xyz'] if s['envelope'] else None
    candidates={'status':'UNVERIFIED','origin_xyz':[0,0,0],
                'negative_x_end_envelope_center_xyz':center(sections[0]),
                'positive_x_end_envelope_center_xyz':center(sections[-1]),
                'section_envelope_centers_xyz':[center(s) for s in sections],
                'left_connection_xyz':None,'right_connection_xyz':None,'support_span_m':None}
    return bounds,sections,candidates


def analyze(catalog, archive, output):
    objects=[o for o in load_catalog(catalog)['objects'] if o['component']=='beam' and o['category2']=='빔']
    if not objects: raise ValueError('No independent beams')
    rows=[]; sections=[]; anchors=[]
    with zipfile.ZipFile(archive) as z:
        names={}
        for n in z.namelist(): names.setdefault(n.replace('\\','/').casefold(),[]).append(n)
        for o in objects:
            row={k:o[k] for k in ('index','filename','railway','structure','category3','nominal_length_m','candidates','definition')}
            try:
                matches=names.get(o['candidates'].replace('\\','/').casefold(),[])
                if len(matches)!=1: raise ValueError('Archive path not unique')
                data=z.read(matches[0]); meshes=parse_meshes(data)
                bounds,ss,aa=measure(meshes)
                row.update(status='MEASURED',sha256=hashlib.sha256(data).hexdigest(),bounds=bounds,
                           height_m=bounds['extent_xyz'][1],width_m=bounds['extent_xyz'][0],depth_m=bounds['extent_xyz'][2], width_minus_nominal_m=bounds['extent_xyz'][0]-o['nominal_length_m'], x_midpoint_m=bounds['center_xyz'][0], support_span_m=None, installation_anchors_verified=False)
                sections.append({'index':o['index'],'sections':ss}); anchors.append({'index':o['index'],**aa})
            except (ValueError,OSError,zipfile.BadZipFile) as e: row.update(status='REVIEW',error=str(e))
            rows.append(row)
    out=Path(output);out.mkdir(parents=True,exist_ok=True)
    summary={'objects':len(rows),'status':dict(Counter(r['status'] for r in rows)), 'geometry_verified':False,'installation_anchors_verified':False}
    for name,value in [('beam_geometry',rows),('beam_cross_sections',sections),('beam_anchor_candidates',anchors),('beam_summary',summary)]:
        (out/(name+'.json')).write_text(json.dumps(value,ensure_ascii=False,indent=2,allow_nan=False),encoding='utf-8')
    with (out/'beam_geometry.csv').open('w',encoding='utf-8-sig',newline='') as f:
        w=csv.DictWriter(f,fieldnames=list(dict.fromkeys(k for r in rows for k in r)));w.writeheader();w.writerows(rows)
    return summary

if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('catalog');p.add_argument('--objects-zip',required=True);p.add_argument('-o',required=True);a=p.parse_args()
    s=analyze(a.catalog,a.objects_zip,a.o);print(json.dumps(s,ensure_ascii=False,indent=2));raise SystemExit(bool(s['status'].get('REVIEW')))
