"""Integrate measured geometry without granting installation approval."""
import argparse, csv, hashlib, json, math, re, zipfile
from pathlib import Path
from collections import Counter
from catalog.loader import load_catalog


def keyed(rows):
    out = {}
    for row in rows:
        i = row['index']
        if type(i) is not int or i in out:
            raise ValueError(f'Invalid or duplicate index: {i}')
        out[i] = row
    return out


def require(condition, message):
    if not condition:
        raise ValueError(message)


def write_json(path, data):
    # Binary output avoids platform-dependent newline translation.
    Path(path).write_bytes((json.dumps(data,ensure_ascii=False,indent=2,allow_nan=False)+'\n').encode('utf-8'))


def build(root, output, archive):
    root, output = Path(root), Path(output)
    sources = {}
    def read(name):
        data = (root / name).read_bytes()
        sources[name] = hashlib.sha256(data).hexdigest()
        return json.loads(data)
    base = read('results/catalog.json')
    require(base['schema_version'] == 1, 'Unsupported catalog schema')
    objects = keyed(base['objects'])
    general = keyed(read('geometry_results/geometry_report.json'))
    require(set(objects) == set(general), 'General report index mismatch')
    rows = []
    with zipfile.ZipFile(archive) as z:
        names = {}
        for n in z.namelist():
            names.setdefault(n.replace('\\','/').casefold(), []).append(n)
        for component in ('pole','beam','bracket'):
            ids = {i for i,o in objects.items() if o['component']==component}
            tables = [keyed(read(f'{component}_results/{component}_{suffix}.json')) for suffix in ('geometry','cross_sections','anchor_candidates')]
            require(all(set(t)==ids for t in tables), f'{component}: index mismatch')
            for i in sorted(ids):
                o, g = objects[i], general[i]
                m,s,a = (t[i] for t in tables)
                require(o['status']=='PATH_MATCH' and g['status']=='PARSED' and m['status']=='MEASURED' and a['status']=='UNVERIFIED', f'{i}: status mismatch')
                for field in ('filename','candidates'):
                    require(o[field]==g[field]==m[field], f'{i}: {field} mismatch')
                for field in ('railway','structure','definition'):
                    require(o[field]==m[field], f'{i}: {field} mismatch')
                require(g['component']==component, f'{i}: component mismatch')
                matches=names.get(o['candidates'].replace('\\','/').casefold(),[])
                require(len(matches)==1, f'{i}: archive path missing or ambiguous')
                require(hashlib.sha256(z.read(matches[0])).hexdigest()==g['sha256']==m['sha256'], f'{i}: object hash mismatch')
                for k,j in [('min_xyz','bounds_min_xyz'),('max_xyz','bounds_max_xyz'),('extent_xyz','extent_xyz')]:
                    require(m['bounds'][k]==g[j] and all(math.isfinite(v) for v in g[j]), f'{i}: bounds mismatch')
                sections=s['sections']; groups=sections if isinstance(sections,dict) else {('y' if component=='pole' else 'x'):sections}
                require(set(groups)==({'x','y'} if component=='bracket' else {'y'} if component=='pole' else {'x'}), f'{i}: section axes mismatch')
                require(all(len(v)==9 for v in groups.values()), f'{i}: section count mismatch')
                centers={k:[v['envelope']['center_xyz'] if v['envelope'] else None for v in group] for k,group in groups.items()}
                require(a['section_envelope_centers_xyz']==(centers if component=='bracket' else next(iter(centers.values()))), f'{i}: section candidate mismatch')
                flags=[]
                if component=='pole':
                    match=re.search(r'([0-9]+(?:\.[0-9]+)?)m$',o['filename'],re.I)
                    if match and abs(m['height_m']-float(match[1]))>0.1: flags.append('POLE_HEIGHT_DIFFERENCE')
                if component=='beam':
                    require(o['nominal_length_m']==m['nominal_length_m'], f'{i}: nominal mismatch')
                    if m['height_m']>3: flags.append('POSSIBLE_ASSEMBLY')
                    if i==1145: flags.append('KNOWN_BEAM_ASYMMETRY')
                rows.append({'index':i,'component':component,'catalog':o,'parsed_geometry':g,'measurement':m,'cross_sections':s,'anchor_candidates':a,'review_flags':flags,'geometry_verified':False,'anchors_verified':False,'placement_ready':False,'placement_blockers':['GEOMETRY_UNVERIFIED','ANCHORS_UNVERIFIED']+flags})
    require(len(rows)==len(objects), 'Unsupported component')
    rows.sort(key=lambda r:r['index'])
    summary={'objects':len(rows),'components':dict(Counter(r['component'] for r in rows)),'special_review':sum(bool(r['review_flags']) for r in rows),'placement_ready':0,'geometry_verified':0,'anchors_verified':0,'sections':sum(sum(len(v) for v in r['cross_sections']['sections'].values()) if isinstance(r['cross_sections']['sections'],dict) else len(r['cross_sections']['sections']) for r in rows)}
    output.mkdir(parents=True,exist_ok=True)
    def write(name,data): write_json(output/name,data)
    write('geometry_catalog.json',{'schema_version':1,'objects':rows})
    write('integration_summary.json',summary)
    write('validation.json',{'status':'PASS','source_sha256':sources,'object_hashes_checked':len(rows)})
    write('placement_readiness.json',[{k:r[k] for k in ('index','placement_ready','placement_blockers')} for r in rows])
    for name, subset in [('geometry_catalog.csv',rows),('review_required.csv',[r for r in rows if r['review_flags']])]:
        with (output/name).open('w',encoding='utf-8-sig',newline='') as f:
            w=csv.writer(f); w.writerow(['index','component','filename','width_m','height_m','depth_m','review_flags','placement_ready'])
            for r in subset:
                m=r['measurement']; w.writerow([r['index'],r['component'],m['filename'],m['width_m'],m['height_m'],m['depth_m'],';'.join(r['review_flags']),False])
    return summary

if __name__=='__main__':
    p=argparse.ArgumentParser(); p.add_argument('--root',default='.'); p.add_argument('--objects-zip',required=True); p.add_argument('-o',required=True); args=p.parse_args()
    print(json.dumps(build(args.root,args.o,args.objects_zip),ensure_ascii=False,indent=2))
