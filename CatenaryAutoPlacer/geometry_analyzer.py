import argparse, csv, json, zipfile, hashlib
from pathlib import Path
from collections import Counter
from geometry.parser import parse

def analyze(catalog, archive, output):
    objects = json.loads(Path(catalog).read_text(encoding='utf-8-sig'))['objects']
    rows = []
    with zipfile.ZipFile(archive) as z:
        names = {}
        for n in z.namelist():
            names.setdefault(n.replace('\\','/').casefold(), []).append(n)
        for obj in objects:
            row = {k: obj[k] for k in ('index','component','filename','candidates')}
            try:
                matches = names.get(obj['candidates'].replace('\\','/').casefold(), [])
                if len(matches) != 1:
                    raise ValueError(f'Expected unique archive path; found {len(matches)}')
                data = z.read(matches[0])
                row.update(parse(data), status='PARSED', sha256=hashlib.sha256(data).hexdigest())
            except (ValueError, OSError, zipfile.BadZipFile) as exc:
                row.update(status='REVIEW', error=str(exc))
            rows.append(row)
    out = Path(output); out.mkdir(parents=True, exist_ok=True)
    summary = {'objects':len(rows), 'status':dict(Counter(r['status'] for r in rows)), 'parsed_by_component':dict(Counter(r['component'] for r in rows if r['status']=='PARSED')), 'geometry_verified':False, 'installation_anchors_verified':False}
    for name, value in [('geometry_report',rows),('geometry_summary',summary)]:
        (out/(name+'.json')).write_text(json.dumps(value,ensure_ascii=False,indent=2),encoding='utf-8')
    with (out/'geometry_report.csv').open('w',encoding='utf-8-sig',newline='') as f:
        w=csv.DictWriter(f,fieldnames=list(dict.fromkeys(k for r in rows for k in r))); w.writeheader(); w.writerows(rows)
    return summary

if __name__=='__main__':
    p=argparse.ArgumentParser(); p.add_argument('catalog'); p.add_argument('--objects-zip',required=True); p.add_argument('-o',required=True); a=p.parse_args()
    s=analyze(a.catalog,a.objects_zip,a.o); print(json.dumps(s,ensure_ascii=False,indent=2)); raise SystemExit(1 if s['status'].get('REVIEW') else 0)
