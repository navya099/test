import argparse, re, json, zipfile
from pathlib import Path
from collections import Counter

CATEGORIES = set('freeobj rail ground walll wallr dikel diker crackl crackr pole forml formr formcl formcr roofl roofr roofcl roofcr back background'.split())
BG = re.compile(r'(?:texture\.background|\.?background)\((\d+)\)\s+(.+)', re.I)
DEF = re.compile(r'\.?([\w]+)\((\d+(?:;\d+)?)\)\s+(.+)', re.I)
CMD = re.compile(r'\.?([\w]+)\s+(.+)', re.I)
INC = re.compile(r'\$Include\((.+)\)', re.I)
def read(p):
    b=p.read_bytes()
    for enc in (('utf-16',) if b.startswith((b'\xff\xfe',b'\xfe\xff')) else ('utf-8-sig','cp949','cp932')):
        try: return b.decode(enc)
        except UnicodeError: pass
    raise ValueError(f'Unknown encoding: {p}')
def analyze(root):
    defs={}; used={('rail',(0,)),('ground',(0,)),('back',(0,))}; issues=set(); visited=set(); counts=Counter(); active=set(); lookup={str(p.relative_to(root.parent)).casefold():p for p in root.parent.rglob('*') if p.is_file()}
    def add(k,*idx): used.add((k,tuple(idx)))
    def scan(p, section=''):
        p=p.resolve()
        if p in active: issues.add(f'Include cycle: {p}'); return section
        if not p.is_file(): issues.add(f'Missing Include: {p}'); return section
        active.add(p); visited.add(p)
        for line in read(p).splitlines():
            for token in line.split(','):
                t=token.strip()
                if t.startswith(';'): break
                if not t: continue
                if t.lower().startswith('with '): section=t[5:].strip().lower(); continue
                m=INC.fullmatch(t)
                if m:
                    ref=m[1].strip().replace('\\','/')
                    # Sample uses plain relative Include paths.
                    if ';' in ref: issues.add(f'Unsupported Include: {t}'); continue
                    ref=re.sub(r':[+-]?\d+(?:\.\d+)?$', '', ref)
                    target=lookup.get(ref.casefold(),root.parent/ref)
                    if not target.is_file(): target=p.parent/ref
                    if not target.is_file(): issues.add(f'Missing Include: {ref} (from {p.name})')
                    else: section=scan(target,section)
                    continue
                if t.lower().startswith('$include'): issues.add(f'Unparsed Include: {p.name}: {t}'); continue
                bg=BG.fullmatch(t)
                if bg and (t.lower().startswith("texture.") or section=="texture"):
                    defs[("back",(int(bg[1]),))]=bg[2].strip().strip('"').replace("\\","/"); continue
                m=DEF.fullmatch(t)
                if m and section=='structure' and m[1].lower() in CATEGORIES:
                    k=m[1].lower(); k='back' if k=='background' else k
                    key=(k,tuple(map(int,m[2].split(';')))); ref=m[3].strip().strip('"').replace('\\','/')
                    if key in defs and defs[key]!=ref: issues.add(f'Conflicting definition: {key}')
                    defs[key]=ref; continue
                m=CMD.fullmatch(t)
                if not m or section!='track': continue
                k=m[1].lower(); a=[x.strip() for x in m[2].strip().strip('()').split(';')]; counts[k]+=1
                def num(i,default=0): return int(a[i]) if i<len(a) and a[i] else default
                try:
                    if k=='freeobj': add(k,num(1))
                    elif k in ('rail','railstart'):
                        if len(a)>3 and a[3]: add('rail',num(3))
                        else: add('rail',0)
                    elif k=='railtype': add('rail',num(1))
                    elif k in ('ground','back','background'): add('back' if k=='background' else k,num(0))
                    elif k in ('wall','dike','crack'):
                        direction=a[1].lower() if len(a)>1 else ''
                        sides=('l',) if direction in ('-1','l') else ('r',) if direction in ('1','r') else ('l','r')
                        if k=='crack': sides=('l','r')
                        for side in sides: add(k+side,num(2))
                    elif k=='pole': add(k,num(1),num(4))
                    elif k=='form':
                        for side in ('l','r','cl','cr'):
                            add('form'+side,num(3))
                            if num(2)>0: add('roof'+side,num(2))
                    elif k in ('railsta','railstop'): issues.add(f'Unsupported command: {k}')
                    elif k in ('signal','sig','cycle','pattern','beacon'): issues.add(f'Unsupported command: {k}')
                except ValueError: issues.add(f'Invalid arguments: {p.name}: {t}')
        active.remove(p); return section
    scan(root)
    missing=used-defs.keys(); paths={defs[k] for k in used if k in defs}
    return paths, {'route':str(root),'files':len(visited),'definitions':len(defs),'matched':len(used & defs.keys()),'paths':len(paths),'unresolved':[str(k) for k in sorted(missing)],'issues':sorted(issues),'commands':dict(counts)}

# Dependency extraction for text-based models. Unsupported formats are reported.
EXT = r'(?:csv|b3d|animated|x|obj|mtl|png|bmp|jpg|jpeg|gif|dds|tga|tif|tiff|webp|wav|ace)'
def package(paths, object_dir, output):
    base=object_dir.resolve(); found={}; missing=set(); warnings=set(); pending=[(base,ref) for ref in paths]; seen=set()
    def resolve(parent, ref):
        p=(parent/ref.replace('\\','/')).resolve()
        if not p.is_relative_to(base): return None
        if p.is_file(): return p
        cur=base
        for part in p.relative_to(base).parts:
            if not cur.is_dir(): return p
            cur=next((x for x in cur.iterdir() if x.name.casefold()==part.casefold()),cur/part)
        return cur
    while pending:
        parent,ref=pending.pop(); p=resolve(parent,ref.strip().strip('"'))
        if p is None: warnings.add('Outside Object: '+ref); continue
        key=str(p).casefold()
        if key in seen: continue
        seen.add(key)
        if not p.is_file(): missing.add(str(p.relative_to(base))); continue
        found[key]=p; ext=p.suffix.lower()
        if ext not in ('.csv','.b3d','.animated','.x','.obj','.mtl'):
            if not re.fullmatch(EXT,ext[1:],re.I): warnings.add('Unsupported format: '+str(p.relative_to(base)))
            continue
        if ext=='.x' and p.read_bytes()[:16][8:12] != b'txt ': warnings.add('Non-text X: '+str(p.relative_to(base))); continue
        try: content=read(p)
        except ValueError: warnings.add('Unreadable: '+str(p.relative_to(base))); continue
        for line in content.splitlines():
            line=line.strip()
            if not line or line.startswith((';','#','//')): continue
            refs=[]
            if ext in ('.csv','.b3d'):
                m=re.match(r'(?:LoadTexture|Load)\s*[, ]\s*(.*)',line,re.I)
                if m: refs=re.split(r'[,;]',m[1])
            elif ext=='.animated':
                m=re.match(r'(?:States|FileName|File)\s*=\s*(.*)',line,re.I)
                if m: refs=re.split(r'[,;]',m[1])
            elif ext=='.x': refs=re.findall(r'"([^"\n]+)"',line)
            elif ext=='.obj':
                if line.lower().startswith('mtllib '): refs=[line[7:]]
            elif ext=='.mtl':
                m=re.match(r'(?:map_\w+|bump|disp|decal)\s+(.+)',line,re.I)
                if m:
                    if m[1].startswith('-'): warnings.add('MTL options require review: '+str(p.relative_to(base)))
                    else: refs=[m[1]]
            for ref in refs:
                ref=ref.strip().strip('"')
                if re.search(r'\.'+EXT+r'$',ref,re.I): pending.append((p.parent,ref))
    with zipfile.ZipFile(output,'w',zipfile.ZIP_DEFLATED) as z:
        for p in sorted(found.values()): z.write(p,'Object/'+p.relative_to(base).as_posix())
    return {'packaged':len(found),'missing':sorted(missing),'warnings':sorted(warnings)}

def compare_logs(original, candidate):
    def normalized(p):
        result=Counter()
        for line in read(p).splitlines():
            line=line.strip()
            if not line: continue
            line=re.sub(r'(?i)[a-z]:[\\/][^\r\n]*?[\\/]Railway[\\/](Route|Object|Sound)[\\/]',r'Railway/\1/',line)
            result[line]+=1
        return result
    a,b=normalized(original),normalized(candidate)
    def category(line):
        if re.search(r'(?i)\bTrack\.',line): return 'track'
        if line.startswith('FileName '): return 'filename'
        return 'other'
    added=b-a; removed=a-b
    return {'original':sum(a.values()),'candidate':sum(b.values()),'added':sum(added.values()),'removed':sum(removed.values()),'added_by_category':dict(Counter({k:sum(n for l,n in added.items() if category(l)==k) for k in ('track','filename','other')})), 'added_messages':dict(added),'removed_messages':dict(removed)}

def main():
    if __import__('sys').argv[1:2]==['compare']:
        ap=argparse.ArgumentParser(); ap.add_argument('mode'); ap.add_argument('original',type=Path); ap.add_argument('candidate',type=Path); ap.add_argument('-o',type=Path,required=True); args=ap.parse_args()
        result=compare_logs(args.original,args.candidate); args.o.parent.mkdir(parents=True,exist_ok=True); args.o.write_text(json.dumps(result,ensure_ascii=False,indent=2),encoding='utf-8'); print({k:v for k,v in result.items() if not k.endswith('_messages')}); return

    ap=argparse.ArgumentParser(); ap.add_argument('--route',type=Path,required=True); ap.add_argument('--object',type=Path); ap.add_argument('-o',type=Path,required=True); args=ap.parse_args()
    roots=sorted(args.route.glob('*.csv')) if args.route.is_dir() else [args.route]
    if not roots: ap.error('No root CSV files')
    paths=set(); reports=[]
    for root in roots:
        p,r=analyze(root); paths.update(p); reports.append(r)
    args.o.parent.mkdir(parents=True,exist_ok=True)
    args.o.with_suffix('.objects.txt').write_text('\n'.join(sorted(paths)),encoding='utf-8-sig')
    args.o.with_suffix('.report.json').write_text(json.dumps(reports,ensure_ascii=False,indent=2),encoding='utf-8')
    print(f'Routes: {len(roots)}, unique object paths: {len(paths)}')
    if args.object:
        if not args.object.is_dir(): ap.error('Object directory not found')
        result=package(paths,args.object,args.o)
        args.o.with_suffix('.package.json').write_text(json.dumps(result,ensure_ascii=False,indent=2),encoding='utf-8')
        print(f"Packaged: {result['packaged']}, missing: {len(result['missing'])}, warnings: {len(result['warnings'])}")
if __name__=='__main__': main()
