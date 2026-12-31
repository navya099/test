"""C03-2: audit existing FreeObj registrations and propose missing beam links."""
import argparse,csv,json,re,zipfile
from pathlib import Path
from collections import Counter
from decimal import Decimal
from openpyxl import load_workbook

def norm(x): return str(x or '').strip().replace('\\','/').casefold()
def write(p,rows):
    with p.open('w',encoding='utf-8-sig',newline='') as f:
        w=csv.DictWriter(f,fieldnames=list(rows[0]) if rows else ['status']);w.writeheader();w.writerows(rows)
def run(xlsx,archive,out):
    out=Path(out);out.mkdir(parents=True,exist_ok=True)
    wb=load_workbook(xlsx, read_only=True, data_only=True)
    try:
        sheet=next((n for n in wb.sheetnames if n.strip().casefold()=='freeobj'), None)
        if sheet is None:
            raise ValueError('FREEOBJ sheet not found')
        rows=list(wb[sheet].iter_rows(min_col=1,max_col=12,values_only=True))
    finally:
        wb.close()
    with zipfile.ZipFile(archive) as z: names=[n for n in z.namelist() if n.lower().endswith('.csv')]
    audit=[];excluded=[]; counts=Counter(str(r[0]) for r in rows[1:] if r[0] is not None)
    for i,r in enumerate(rows[1:],2):
        idx,path,name,comment,domain,c1,rail,structure,c2,c3,c4,definition=r[:12]
        if domain!='전차선':continue
        if c2 in ('전주조립체','빔조립체'):continue
        if c1=='지지물' and c2 in ('전주','빔'): component={'전주':'pole','빔':'beam'}[c2]
        elif c1=='브래킷' and '브래킷' in str(c2):component='bracket'
        else:continue
        d=dict(row=i,index=idx,component=component,railway=rail,structure=structure,category2=c2,category3=c3,category4=c4,path=path,filename=name,comment=comment,definition=definition,status='',candidates='')
        matches=[]
        if '조립체' in str(comment or ''):d['status']='ASSEMBLY_COMMENT_REVIEW'
        elif counts[str(idx)]>1:d['status']='DUPLICATE_INDEX'
        elif name and path:
            target=norm(path).rstrip('/')+'/'+norm(name);target+= '' if target.endswith('.csv') else '.csv'
            relative=target.split('/전철전력/',1)[-1]
            matches=[n for n in names if norm(n)==relative or norm(n).endswith('/'+relative)]
            if len(matches)==1:d['status']='PATH_MATCH'
            else:
                matches=[n for n in names if norm(n).split('/')[-1]==target.split('/')[-1]]
                d['status']='FILENAME_REVIEW' if matches else 'NOT_FOUND'
        elif component=='beam' and c3 in ('트러스','트러스라멘') and c4 is not None:
            try:
                length=Decimal(str(c4));prefix=norm(c3)+'빔-'
                for n in names:
                    m=re.fullmatch(re.escape(prefix)+r'(\d+(?:\.\d+)?)m\.csv',norm(n).split('/')[-1])
                    if norm(n).startswith('공통/빔/') and m and Decimal(m[1])==length:matches.append(n)
            except Exception:pass
            d['status']='BEAM_PROPOSAL' if len(matches)==1 else ('AMBIGUOUS_PROPOSAL' if matches else 'MISSING_FILENAME')
        else:d['status']='MISSING_FILENAME'
        d['candidates']=' | '.join(matches);audit.append(d)
    write(out/'audit.csv',audit);write(out/'beam_proposals.csv',[r for r in audit if r['status']=='BEAM_PROPOSAL']);write(out/'path_matched.csv',[r for r in audit if r['status']=='PATH_MATCH'])
    summary={'components':dict(Counter(r['component'] for r in audit)),'status':dict(Counter(r['status'] for r in audit)),'by_component':{c:dict(Counter(r['status'] for r in audit if r['component']==c)) for c in ('pole','beam','bracket')}}
    (out/'summary.json').write_text(json.dumps(summary,ensure_ascii=False,indent=2),encoding='utf8');return summary
if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('xlsx');p.add_argument('--objects-zip',required=True);p.add_argument('-o',default='results');a=p.parse_args();print(json.dumps(run(a.xlsx,a.objects_zip,a.o),ensure_ascii=False,indent=2))
