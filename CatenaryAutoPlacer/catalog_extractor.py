"""C03-1: FREEOBJ classification-based standalone catenary catalog extractor.
Requires: artifact_tool. No .Pole commands or assembly objects are selected.
"""
from __future__ import annotations
import argparse
import csv
import json
import re
import zipfile
from collections import Counter, defaultdict
from pathlib import Path, PurePosixPath
from artifact_tool import Blob, SpreadsheetFile

HEADERS = ['source_row','freeobj_index','component','object_path','filename','comment','domain','category1','railway','structure','category2','category3','category4','definition','zip_status','zip_match_count','zip_match']
COMPONENTS = {'전주': 'pole', '빔': 'beam'}
ASSEMBLIES = {'전주조립체', '빔조립체'}

def norm(s):
    return str(s or '').strip().replace('\\','/').replace('／','/').casefold()

def object_path(path, name):
    p = str(path or '').strip().replace('/','\\').rstrip('\\')
    n = str(name or '').strip()
    if not n.lower().endswith('.csv'): n += '.csv'
    return (p + '\\' if p else '') + n

def zip_index(zip_path):
    if not zip_path: return None
    with zipfile.ZipFile(zip_path) as z:
        names = [n for n in z.namelist() if n.lower().endswith('.csv')]
    by_name=defaultdict(list)
    for n in names: by_name[PurePosixPath(n).name.casefold()].append(n)
    return by_name

def match_zip(path, name, index):
    if index is None: return ('NOT_CHECKED',0,'')
    options=index.get(str(name).strip().casefold()+('.csv' if not str(name).lower().endswith('.csv') else ''),[])
    if not options: return ('NOT_FOUND',0,'')
    # Original library path and ZIP layout can differ. Only mark an exact suffix match as verified.
    target=norm(path)
    exact=[x for x in options if norm(x).endswith(target)]
    if len(exact)==1: return ('EXACT',1,exact[0])
    if len(exact)>1: return ('AMBIGUOUS_EXACT',len(exact),' | '.join(exact))
    if len(options)==1: return ('FILENAME_ONLY',1,options[0])
    return ('AMBIGUOUS_FILENAME',len(options),' | '.join(options))

def extract(xlsx, output_dir, zip_path=None):
    output_dir=Path(output_dir);output_dir.mkdir(parents=True,exist_ok=True)
    book=SpreadsheetFile.import_xlsx(Blob.load(str(xlsx)))
    sheet=book.worksheets.get_item('freeobj')
    rows=sheet.get_range('A1:L1789').values
    expected=['인덱스','경로','파일명','주석','분야','1차분류','철도구분','구조물','2차분류','3차분류','4차분류','취합']
    if [str(x or '').strip() for x in rows[0]]!=expected: raise ValueError('FREEOBJ 시트 열 구조가 예상과 다릅니다. 자동 추출 중단.')
    zidx=zip_index(zip_path)
    results=[]; excluded=Counter(); errors=[]; seen={}; placeholders=Counter()
    for rownum,r in enumerate(rows[1:],start=2):
        idx,path,name,comment,domain,cat1,railway,structure,cat2,cat3,cat4,definition=r
        if domain!='전차선': continue
        if cat2 in ASSEMBLIES:
            excluded[str(cat2)]+=1;continue
        if cat1=='지지물' and cat2 in COMPONENTS: component=COMPONENTS[cat2]
        elif cat1=='브래킷' and cat2=='브래킷': component='bracket'
        else:
            excluded['OTHER_CLASSIFICATION']+=1;continue
        if not isinstance(idx,(int,float)) or int(idx)!=idx:
            errors.append(f'row {rownum}: invalid index {idx!r}');continue
        idx=int(idx)
        if idx in seen:
            errors.append(f'row {rownum}: duplicate index {idx}, first row {seen[idx]}');continue
        seen[idx]=rownum
        if not name or not path:
            placeholders[component]+=1;continue
        obj=object_path(path,name)
        status,count,match=match_zip(obj,name,zidx)
        results.append([rownum,idx,component,obj,str(name),comment or '',domain,cat1,railway or '',structure or '',cat2,cat3 or '',cat4 if cat4 is not None else '',definition or '',status,count,match])
    results.sort(key=lambda r:r[1])
    with (output_dir/'catenary_catalog.csv').open('w',encoding='utf-8-sig',newline='') as f:
        w=csv.writer(f);w.writerow(HEADERS);w.writerows(results)
    for component in ('pole','beam','bracket'):
        with (output_dir/f'{component}_catalog.csv').open('w',encoding='utf-8-sig',newline='') as f:
            w=csv.writer(f);w.writerow(HEADERS);w.writerows(r for r in results if r[2]==component)
    summary={'source_xlsx':str(xlsx),'sheet':'freeobj','selected':len(results),'components':dict(Counter(r[2] for r in results)),'railway':dict(Counter(r[8] for r in results)),'structure':dict(Counter(r[9] for r in results)),'zip_status':dict(Counter(r[14] for r in results)),'excluded':dict(excluded),'empty_path_or_name_rows':dict(placeholders),'errors':errors,'rules':{'pole':'1차분류=지지물 AND 2차분류=전주','beam':'1차분류=지지물 AND 2차분류=빔','bracket':'1차분류=브래킷 AND 2차분류=브래킷','excluded':['전주조립체','빔조립체'],'format':'FreeObj only'}}
    (output_dir/'summary.json').write_text(json.dumps(summary,ensure_ascii=False,indent=2),encoding='utf-8')
    (output_dir/'validation.log').write_text('\n'.join(errors) + ('\n' if errors else 'No index/path validation errors.\n'),encoding='utf-8')
    return summary

def main():
    ap=argparse.ArgumentParser(description='Catenary AutoPlacer C03-1 catalog extractor')
    ap.add_argument('xlsx',type=Path)
    ap.add_argument('-o','--output',type=Path,default=Path('output_c03_1'))
    ap.add_argument('--objects-zip',type=Path,default=None)
    args=ap.parse_args()
    print(json.dumps(extract(args.xlsx,args.output,args.objects_zip),ensure_ascii=False,indent=2))
if __name__=='__main__':main()
