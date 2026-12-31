"""Independent review ledger and local-coordinate wireframe previews; no placement approval."""
import argparse, csv, hashlib, json, math, zipfile
from pathlib import Path
from xml.sax.saxutils import escape
from catalog.geometry_loader import GeometryCatalog
from geometry.parser import parse_meshes

def digest(data): return hashlib.sha256(data).hexdigest()
def write_json(path,data): path.write_bytes((json.dumps(data,ensure_ascii=False,indent=2,allow_nan=False)+'\n').encode('utf-8'))
def identity(row):
    c=row['catalog']; return dict(index=row['index'],component=row['component'],path=c['candidates'],definition=c['definition'],sha256=row['parsed_geometry']['sha256'])
def preview(meshes,row):
    vertices=[v for m in meshes for v in m['vertices']]
    if not vertices: raise ValueError('Empty mesh')
    parts=['<svg xmlns="http://www.w3.org/2000/svg" width="1200" height="480" viewBox="0 0 1200 480">','<rect width="1200" height="480" fill="white"/>',f'<text x="20" y="24" font-size="16">{row["index"]} {escape(row["catalog"]["filename"])} — local coordinates (m)</text>']
    for n,(a,b,label) in enumerate([(0,1,'Front X/Y'),(2,1,'Side Z/Y'),(0,2,'Top X/Z')]):
        lo=[min(v[k] for v in vertices+[ (0,0,0) ]) for k in (a,b)]; hi=[max(v[k] for v in vertices+[(0,0,0)]) for k in (a,b)]
        scale=min(340/max(hi[0]-lo[0],1e-9),340/max(hi[1]-lo[1],1e-9)); cx=n*400+200; cy=250
        def xy(v): return cx+(v[a]-(lo[0]+hi[0])/2)*scale,cy-(v[b]-(lo[1]+hi[1])/2)*scale
        parts.append(f'<text x="{n*400+20}" y="52" font-size="14">{label} | {scale:.2f} px/m</text>')
        edges=[]
        for m in meshes:
            seen=set()
            for f in m['faces']:
                for i,j in zip(f,f[1:]+f[:1]):
                    key=tuple(sorted((i,j)))
                    if key in seen: continue
                    seen.add(key); x,y=xy(m['vertices'][i]); u,v=xy(m['vertices'][j]); edges.append(f'M{x:.2f},{y:.2f}L{u:.2f},{v:.2f}')
        parts.append('<path d="'+' '.join(edges)+'" fill="none" stroke="#334155" stroke-width="0.6" opacity="0.65"/>')
        x,y=xy((0,0,0)); parts.append(f'<circle cx="{x}" cy="{y}" r="4" fill="red"/><text x="{x+6}" y="{y-6}" font-size="11">0</text>')
        parts.append(f'<text x="{n*400+20}" y="460" font-size="12">Range: {lo[0]:.3f}..{hi[0]:.3f}, {lo[1]:.3f}..{hi[1]:.3f}</text>')
    return '\n'.join(parts+['</svg>'])

def build(catalog,archive,out):
    rows=GeometryCatalog(catalog).select(); out=Path(out); out.mkdir(parents=True,exist_ok=False); (out/'views').mkdir()
    records=[]
    with zipfile.ZipFile(archive) as z:
        names={}
        for name in z.namelist(): names.setdefault(name.replace('\\','/').casefold(),[]).append(name)
        for row in rows:
            ident=identity(row); matches=names.get(ident['path'].replace('\\','/').casefold(),[])
            if len(matches)!=1: raise ValueError(f'ZIP path missing/ambiguous: {ident["index"]}')
            data=z.read(matches[0]); actual=digest(data)
            if actual!=ident['sha256']: raise ValueError(f'Object changed: {ident["index"]}; rebuild catalog and review')
            name=f'{ident["index"]}.svg'; (out/'views'/name).write_bytes(preview(parse_meshes(data),row).encode('utf-8'))
            records.append(dict(**ident,filename=row['catalog']['filename'],railway=row['catalog']['railway'],structure=row['catalog']['structure'],bounds=row['measurement']['bounds'],review_flags=row['review_flags'],status='PENDING',anchors={},notes='',placement_ready=False,preview='views/'+name))
    write_json(out/'review.json',{'schema_version':1,'catalog_sha256':digest(Path(catalog).read_bytes()),'objects':records})
    summary={'objects':len(records),'pending':len(records),'special_review':sum(bool(r['review_flags']) for r in records),'placement_ready':0,'previews':len(records)}
    write_json(out/'summary.json',summary)
    with (out/'review.csv').open('w',encoding='utf-8-sig',newline='') as f:
        w=csv.writer(f); w.writerow(['index','component','filename','status','review_flags','preview']); w.writerows([r['index'],r['component'],r['filename'],r['status'],';'.join(r['review_flags']),r['preview']] for r in records)
    html=['<!doctype html><meta charset="utf-8"><title>Object review</title><h1>Object review — pending</h1><p>Red dot = local origin, not installation anchor.</p><table><tr><th>Index</th><th>Component</th><th>Filename</th><th>Flags</th><th>Preview</th></tr>']
    for r in records: html.append(f'<tr><td>{r["index"]}</td><td>{r["component"]}</td><td>{escape(r["filename"])}</td><td>{escape(", ".join(r["review_flags"]))}</td><td><a href="{r["preview"]}">SVG</a></td></tr>')
    (out/'index.html').write_bytes(('\n'.join(html+['</table>'])).encode('utf-8'))
    return summary

def main():
    p=argparse.ArgumentParser(); p.add_argument('catalog'); p.add_argument('--objects-zip',required=True); p.add_argument('-o',required=True); a=p.parse_args()
    try: print(json.dumps(build(a.catalog,a.objects_zip,a.o),indent=2))
    except (ValueError,OSError,KeyError,zipfile.BadZipFile) as e: p.exit(1,str(e)+'\n')
if __name__=='__main__': main()
