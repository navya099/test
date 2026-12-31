"""Run frozen modules in isolated directories; never overwrite a baseline."""
import argparse, csv, hashlib, json, os, shutil, subprocess, sys, time
from pathlib import Path
ROOT=Path(__file__).resolve().parent
DIRS=('results','geometry_results','pole_results','beam_results','bracket_results','integrated_results')
def compare(a,b):
    if not a.is_file() or not b.is_file(): return 'MISSING'
    x,y=a.read_bytes(),b.read_bytes()
    if x==y:return 'EXACT_MATCH'
    if x.replace(b'\r\n',b'\n')==y.replace(b'\r\n',b'\n'):return 'NEWLINE_ONLY'
    if a.suffix=='.json' and json.loads(x)==json.loads(y):return 'CONTENT_MATCH'
    return 'CONTENT_MISMATCH'
def normalize(folder):
    # Canonicalize legacy JSON before downstream source hashes are computed.
    for p in folder.glob('*.json'):
        p.write_bytes(p.read_bytes().replace(b'\r\n',b'\n'))
def manifest(root,dirs):
    return {p.relative_to(root) for d in dirs for p in (root/d).glob('*') if p.is_file()}
def comparisons(a,b,dirs):
    return [{'file':p.as_posix(),'status':compare(a/p,b/p)} for p in sorted(manifest(a,dirs)|manifest(b,dirs))]
def run(args):
    out=Path(args.o).resolve(); base=Path(args.baseline).resolve(); archive=Path(args.objects_zip).resolve()
    if out.exists():raise ValueError('Output must not exist')
    if args.repeat<1:raise ValueError('repeat must be positive')
    if not archive.is_file():raise ValueError('Archive missing')
    out.mkdir(parents=True); report=out/'regression';report.mkdir(); metrics=[]; checks=[]; repeats=[]; error=None
    env=dict(os.environ,PYTHONUTF8='1',PYTHONDONTWRITEBYTECODE='1')
    def stage(name,cmd,folder=None):
        start=time.perf_counter(); r=subprocess.run([sys.executable,*map(str,cmd)],cwd=ROOT,env=env,stdout=subprocess.PIPE,stderr=subprocess.STDOUT,encoding='utf-8',errors='replace'); elapsed=time.perf_counter()-start
        metrics.append({'stage':name,'seconds':round(elapsed,6),'exit_code':r.returncode,'peak_memory_bytes':None})
        with (report/'execution.log').open('a',encoding='utf8') as f:f.write(f'\n{name}\n{r.stdout}\n')
        if r.returncode:raise RuntimeError(f'{name} failed ({r.returncode})')
        if folder:normalize(folder)
    try:
        stage('unit_tests',['-m','unittest','discover','-s','tests','-v'])
        for n in range(args.repeat):
            r=out/f'run_{n+1:02}';r.mkdir(); ex=r/'extraction'; prefix=f'run_{n+1:02}/'
            if args.index_xlsx:stage(prefix+'extract',['catalog_extractor.py',Path(args.index_xlsx).resolve(),'--objects-zip',archive,'-o',ex],ex)
            else:
                shutil.copytree(Path(args.extraction_dir).resolve(),ex);normalize(ex)
            stage(prefix+'catalog',['catalog_builder.py',ex,'-o',r/'results'],r/'results')
            for c in ('geometry','pole','beam','bracket'):
                stage(prefix+c,[c+'_analyzer.py',r/'results/catalog.json','--objects-zip',archive,'-o',r/(c+'_results')],r/(c+'_results'))
            stage(prefix+'integration',['geometry_catalog_builder.py','--root',r,'--objects-zip',archive,'-o',r/'integrated_results'])
            checks.extend({'run':n+1,**v} for v in comparisons(base,r,DIRS))
            if n:repeats.extend({'run':n+1,**v} for v in comparisons(out/'run_01',r,('extraction',)+DIRS))
    except Exception as e:error=str(e)
    ok=not error and bool(checks) and all(v['status']=='EXACT_MATCH' for v in checks+repeats)
    summary={'status':'PASS' if ok else 'FAIL','input_mode':'xlsx' if args.index_xlsx else 'extraction_snapshot','error':error,'baseline_checks':len(checks),'repeat_checks':len(repeats),'peak_memory_supported':False}
    for name,data in [('pipeline_summary',summary),('reproducibility',repeats),('regression_report',{'summary':summary,'comparisons':checks,'metrics':metrics})]: (report/(name+'.json')).write_bytes(json.dumps(data,ensure_ascii=False,indent=2).encode('utf8'))
    for name,rows,fields in [('stage_metrics',metrics,['stage','seconds','exit_code','peak_memory_bytes']),('baseline_comparison',checks,['run','file','status'])]:
        with (report/(name+'.csv')).open('w',encoding='utf-8-sig',newline='') as f:w=csv.DictWriter(f,fieldnames=fields);w.writeheader();w.writerows(rows)
    return summary
if __name__=='__main__':
    p=argparse.ArgumentParser();g=p.add_mutually_exclusive_group(required=True);g.add_argument('--index-xlsx');g.add_argument('--extraction-dir');p.add_argument('--objects-zip',required=True);p.add_argument('--baseline',default='.');p.add_argument('--repeat',type=int,default=2);p.add_argument('-o',required=True);s=run(p.parse_args());print(json.dumps(s,indent=2));sys.exit(s['status']!='PASS')
