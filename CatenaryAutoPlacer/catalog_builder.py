import argparse,csv,json
from pathlib import Path
from collections import Counter
from catalog.models import make_record,index_of
from catalog import load_catalog,select

def read(path):
    with open(path,encoding='utf-8-sig',newline='') as f: return list(csv.DictReader(f))

def build(audit,matched,summary,out):
    rows=read(audit); matches=read(matched)
    expected=[r for r in rows if r['status']=='PATH_MATCH']
    if Counter(tuple(sorted(r.items())) for r in expected)!=Counter(tuple(sorted(r.items())) for r in matches):
        raise ValueError('Audit and path_matched disagree')
    s=json.loads(Path(summary).read_text(encoding='utf-8-sig'))
    counts=dict(Counter(r['component'] for r in rows)); statuses=dict(Counter(r['status'] for r in rows))
    by={c:dict(Counter(r['status'] for r in rows if r['component']==c)) for c in counts}
    if (counts,statuses,by)!=(s['components'],s['status'],s['by_component']): raise ValueError('Summary mismatch')
    records=sorted((make_record(r) for r in matches),key=lambda r:r['index'])
    ids=Counter(index_of(r['index']) for r in rows)
    if any(ids[r['index']]!=1 for r in records): raise ValueError('Duplicate index in audit')
    excluded=[r for r in rows if r['status']!='PATH_MATCH']
    data={'schema_version':1,'geometry_verified':False,'objects':records}
    report={'input_rows':len(rows),'accepted':len(records),'excluded':len(excluded),'components':dict(Counter(r['component'] for r in records)),'duplicate_indices':0,'geometry_verified':False}
    out=Path(out);out.mkdir(parents=True,exist_ok=True)
    def save(name,obj): (out/name).write_text(json.dumps(obj,ensure_ascii=False,indent=2,allow_nan=False),encoding='utf-8')
    save('catalog.json',data)
    for c,name in [('pole','poles'),('beam','beams'),('bracket','brackets')]: save(name+'.json',{**data,'objects':select(data,component=c)})
    save('validation.json',report)
    with (out/'excluded.csv').open('w',encoding='utf-8-sig',newline='') as f:
        w=csv.DictWriter(f,fieldnames=list(rows[0]));w.writeheader();w.writerows(excluded)
    return report

if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('input_dir',help='Folder containing audit.csv, path_matched.csv, summary.json');p.add_argument('-o',default='results');a=p.parse_args();d=Path(a.input_dir);print(json.dumps(build(d/'audit.csv',d/'path_matched.csv',d/'summary.json',a.o),ensure_ascii=False,indent=2))
