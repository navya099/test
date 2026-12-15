"""RailwaySurvey LandXML GUI wrapper (stdlib/Tkinter; no engine modifications).

Builds a new authoring .railmap from two EXISTING horizontal alignments and
one reference design profile. Does not generate offset horizontal geometry.
Place beside bake_world.py, or select its actual location in the GUI.
"""
from __future__ import annotations

import json
import math
import os
from pathlib import Path
import queue
import re
import subprocess
import sys
import threading
import tkinter as tk
from tkinter import filedialog, messagebox, ttk
from tkinter.scrolledtext import ScrolledText
from xml.etree import ElementTree as ET


def list_alignments(path):
    root = ET.parse(path).getroot()
    if root.tag.rsplit('}', 1)[-1] != 'LandXML' or root.get('version') != '1.2':
        raise ValueError('LandXML 1.2 파일이 아닙니다.')
    result = []
    for i, item in enumerate(root.findall('{*}Alignments/{*}Alignment'), 1):
        start = float(item.get('staStart', 'nan'))
        length = float(item.get('length', 'nan'))
        if not math.isfinite(start) or not math.isfinite(length) or length <= 0:
            raise ValueError(f'선형 {i}: 측점/연장이 올바르지 않습니다.')
        result.append({'index': i, 'name': item.get('name', ''), 'start': start,
                       'end': start + length, 'profile': bool(item.findall('{*}Profile/{*}ProfAlign'))})
    if not result:
        raise ValueError('XML에 선형이 없습니다.')
    return result


def finite(text, label):
    try:
        value = float(text)
    except (TypeError, ValueError):
        raise ValueError(f'{label}: 숫자를 입력하세요.') from None
    if not math.isfinite(value):
        raise ValueError(f'{label}: 유한한 숫자를 입력하세요.')
    return value


def build_config(reference, tracks):
    """Inputs: path/index, and for tracks id/name/offset/trim. Absolute paths
    allow the saved recipe to be moved without breaking relative references."""
    def resolve(spec):
        path = Path(spec['path']).expanduser().resolve(strict=True)
        rows = list_alignments(path)
        idx = spec['index']
        if type(idx) is not int or not 1 <= idx <= len(rows):
            raise ValueError(f'{path.name}: 선형을 선택하세요.')
        return path, rows[idx - 1]

    ref_path, ref = resolve(reference)
    if not ref['profile']:
        raise ValueError('기준 종단 선형에 ProfAlign이 없습니다.')
    seen = {(ref_path, ref['index'])}
    ids = set()
    result = []
    for track in tracks:
        path, row = resolve(track)
        key = (path, row['index'])
        if key in seen:
            raise ValueError('기준선·상선·하선은 서로 다른 선형을 선택해야 합니다.')
        seen.add(key)
        route_id = track['id'].strip()
        name = track['name'].strip()
        if not re.fullmatch(r'[\w-]+', route_id) or route_id in ids or not name:
            raise ValueError('선로 ID는 고유한 문자/숫자/_/- 조합이며 이름은 필수입니다.')
        ids.add(route_id)
        offset = finite(track.get('offset', 0), f'{name} 표고 보정')
        # Offset belongs to the REFERENCE, not the target: apply_profile_edit
        # replaces the target vertical profile after target elevation offset.
        ref_spec = {'path': str(ref_path), 'alignment': ref['index']}
        if offset:
            ref_spec['elevation_offset_m'] = offset
        edit = {'profile': {'reference': ref_spec}}
        trim = track.get('trim')
        if trim is not None:
            a, b = (finite(v, f'{name} 절단 측점') for v in trim)
            if not row['start'] <= a < b <= row['end']:
                raise ValueError(f'{name}: 절단 범위는 {row["start"]:.3f}~{row["end"]:.3f}m 이내여야 합니다.')
            edit['trim'] = [a, b]
        result.append({'path': str(path), 'alignment': row['index'], 'id': route_id,
                       'name': name, 'in_game': True, 'edit': edit})
    if len(result) != 2:
        raise ValueError('상선과 하선 두 선형을 선택하세요.')
    return result


class AlignmentPicker(ttk.LabelFrame):
    def __init__(self, parent, title, *, route_id=None, name=None):
        super().__init__(parent, text=title, padding=8)
        self.columnconfigure(1, weight=1)
        self.path = tk.StringVar()
        self.selection = tk.StringVar()
        self.info = tk.StringVar(value='LandXML을 선택하세요.')
        self.rows = []
        self.id = tk.StringVar(value=route_id or '')
        self.name = tk.StringVar(value=name or '')
        self.offset = tk.StringVar(value='0')
        self.first = tk.StringVar()
        self.last = tk.StringVar()
        ttk.Label(self, text='LandXML').grid(row=0, column=0, sticky='w')
        entry = ttk.Entry(self, textvariable=self.path)
        entry.grid(row=0, column=1, sticky='ew', padx=4)
        entry.bind('<Return>', lambda e: self.reload())
        ttk.Button(self, text='찾기', command=self.browse).grid(row=0, column=2)
        ttk.Label(self, text='선형').grid(row=1, column=0, sticky='w')
        self.combo = ttk.Combobox(self, textvariable=self.selection, state='readonly')
        self.combo.grid(row=1, column=1, sticky='ew', padx=4, pady=3)
        self.combo.bind('<<ComboboxSelected>>', lambda e: self.describe())
        ttk.Button(self, text='목록 읽기', command=self.reload).grid(row=1, column=2)
        ttk.Label(self, textvariable=self.info, wraplength=680).grid(row=2, column=1, columnspan=2, sticky='w')
        if route_id is not None:
            fields = ttk.Frame(self)
            fields.grid(row=3, column=0, columnspan=3, sticky='ew', pady=(6,0))
            for i, (label, var, width) in enumerate([('ID', self.id, 14), ('이름', self.name, 15), ('표고 보정(m)', self.offset, 8), ('Trim 시작', self.first, 10), ('끝', self.last, 10)]):
                ttk.Label(fields, text=label).grid(row=0, column=2*i, padx=(0,3))
                ttk.Entry(fields, textvariable=var, width=width).grid(row=0, column=2*i+1, padx=(0,9))

    def browse(self):
        value = filedialog.askopenfilename(filetypes=[('LandXML', '*.xml'), ('모든 파일', '*.*')])
        if value:
            self.path.set(value)
            self.reload()

    def reload(self):
        self.rows = []
        self.combo['values'] = []
        self.selection.set('')
        self.info.set('')
        try:
            self.rows = list_alignments(Path(self.path.get().strip()))
            self.loaded_path = Path(self.path.get().strip()).resolve()
            self.combo['values'] = [f'{r["index"]}: {r["name"]}' for r in self.rows]
            self.combo.current(0)
            self.describe()
        except (OSError, ValueError, ET.ParseError) as error:
            self.info.set(str(error))

    def describe(self):
        i = self.combo.current()
        if i < 0:
            return
        r = self.rows[i]
        self.info.set(f'STA {r["start"]:.3f} ~ {r["end"]:.3f} m | L={r["end"]-r["start"]:.3f} m | 종단 {"있음" if r["profile"] else "없음"}')

    def spec(self, track=False):
        i = self.combo.current()
        path = Path(self.path.get().strip())
        if i < 0 or path.resolve() != getattr(self, 'loaded_path', None):
            raise ValueError(f'{self.cget("text")}: XML 목록을 읽고 선형을 선택하세요.')
        out = {'path': str(path), 'index': self.rows[i]['index']}
        if track:
            a, b = self.first.get().strip(), self.last.get().strip()
            if bool(a) != bool(b):
                raise ValueError('Trim 시작과 끝을 모두 입력하거나 모두 비워두세요.')
            out.update(id=self.id.get(), name=self.name.get(), offset=self.offset.get(), trim=(a,b) if a else None)
        return out


class App(tk.Tk):
    def __init__(self):
        super().__init__()
        self.title('RailwaySurvey | 상·하선 LandXML 제작 GUI v0.1')
        self.geometry('1050x850')
        self.minsize(950, 720)
        self.columnconfigure(0, weight=1)
        self.rowconfigure(5, weight=1)
        self.jobs = queue.Queue()
        self.proc = None
        self.busy = False
        self.cancel_requested = threading.Event()
        self.python = tk.StringVar(value=sys.executable)
        self.bake = tk.StringVar(value=str(Path(__file__).with_name('bake_world.py')))
        self.recipe = tk.StringVar()
        self.output = tk.StringVar()
        self.dem = []
        self.dem_label = tk.StringVar(value='없음 (선택 사항)')
        self.margin = tk.StringVar(value='2')
        self.tm = tk.BooleanVar(value=False)
        self.protocol('WM_DELETE_WINDOW', self.on_close)
        env = ttk.LabelFrame(self, text='실행 환경 / 출력', padding=8)
        env.grid(row=0,column=0,sticky='ew',padx=10,pady=6)
        env.columnconfigure(1,weight=1)
        for i, (label,var,kind) in enumerate([('Python (GDAL 환경)',self.python,'open'),('bake_world.py',self.bake,'open'),('설정 JSON',self.recipe,'json'),('신규 .railmap',self.output,'railmap')]):
            ttk.Label(env,text=label).grid(row=i,column=0,sticky='w')
            ttk.Entry(env,textvariable=var).grid(row=i,column=1,sticky='ew',padx=6,pady=2)
            ttk.Button(env,text='찾기',command=lambda v=var,k=kind:self.choose(v,k)).grid(row=i,column=2)
        ttk.Label(env,textvariable=self.dem_label,wraplength=600).grid(row=4,column=1,sticky='w',padx=6)
        ttk.Button(env,text='DEM 선택',command=self.choose_dem).grid(row=4,column=0,sticky='w')
        ttk.Button(env,text='DEM 해제',command=self.clear_dem).grid(row=4,column=2)
        opts=ttk.Frame(env); opts.grid(row=5,column=1,sticky='w',pady=4)
        ttk.Label(opts,text='지형 여유 타일').pack(side='left')
        ttk.Spinbox(opts,from_=0,to=8,width=4,textvariable=self.margin).pack(side='left',padx=6)
        ttk.Checkbutton(opts,text='Editor TM 메타데이터',variable=self.tm).pack(side='left')
        self.ref=AlignmentPicker(self,'1. 기준 복선 중심선 (종단 참조용, 출력 제외)')
        self.up=AlignmentPicker(self,'2. 상선 평면선형',route_id='up',name='상선')
        self.down=AlignmentPicker(self,'3. 하선 평면선형',route_id='down',name='하선')
        for i,picker in enumerate([self.ref,self.up,self.down],1):
            picker.grid(row=i,column=0,sticky='ew',padx=10,pady=3)
        actions=ttk.Frame(self,padding=5); actions.grid(row=4,column=0,sticky='ew',padx=10)
        self.buttons=[]
        for label,cmd in [('기준 XML을 상·하선에도 사용',self.copy_xml),('JSON 미리보기',self.preview),('JSON 저장',self.save),('맵 생성',self.run)]:
            b=ttk.Button(actions,text=label,command=cmd);b.pack(side='left',padx=4);self.buttons.append(b)
        self.stop=ttk.Button(actions,text='중단',command=self.cancel,state='disabled');self.stop.pack(side='left',padx=4)
        ttk.Label(actions,text='Trim 공란 = 전체 범위').pack(side='right')
        self.log=ScrolledText(self,height=10,wrap='word');self.log.grid(row=5,column=0,sticky='nsew',padx=10,pady=(0,10))
        self.write('기준선과 상·하선은 각각 존재하는 평면선형이어야 합니다. 이 GUI는 신규 오프셋 기하를 생성하지 않습니다.\n')
        self.after(100,self.drain)

    def choose(self,var,kind):
        if kind=='open': value=filedialog.askopenfilename()
        else: value=filedialog.asksaveasfilename(defaultextension='.'+kind,filetypes=[(kind,'*.'+kind)])
        if value: var.set(value)

    def choose_dem(self):
        files=filedialog.askopenfilenames(filetypes=[('GeoTIFF','*.tif *.tiff'),('모든 파일','*.*')])
        if files:
            self.dem=list(files);self.dem_label.set(', '.join(Path(p).name for p in files))

    def clear_dem(self):
        self.dem=[];self.dem_label.set('없음 (선택 사항)')

    def copy_xml(self):
        for picker in (self.up,self.down):
            picker.path.set(self.ref.path.get());picker.reload()
        chosen = self.ref.combo.current()
        available = [i for i in range(len(self.ref.rows)) if i != chosen]
        for picker,idx in zip((self.up,self.down),available):
            if len(picker.rows)>idx: picker.combo.current(idx);picker.describe()

    def config(self):
        return build_config(self.ref.spec(),[self.up.spec(True),self.down.spec(True)])

    def write(self,text):
        self.log.insert('end',text);self.log.see('end')

    def preview(self):
        try: self.write('\n'+json.dumps(self.config(),ensure_ascii=False,indent=2)+'\n')
        except (OSError,ValueError,ET.ParseError) as e: messagebox.showerror('입력 오류',str(e))

    def save_recipe(self):
        data=self.config()
        if not self.recipe.get().strip(): raise ValueError('설정 JSON 경로를 지정하세요.')
        path=Path(self.recipe.get()).expanduser().resolve()
        if path.suffix.lower()!='.json': raise ValueError('설정 파일은 .json이어야 합니다.')
        # Never overwrite any source XML or other recipe without confirmation.
        text=json.dumps(data,ensure_ascii=False,indent=2)+'\n'
        if path.exists() and path.read_text(encoding='utf-8-sig')!=text:
            if not messagebox.askyesno('덮어쓰기 확인',f'{path}\n기존 설정 파일을 덮어쓸까요?'): return None
        path.parent.mkdir(parents=True,exist_ok=True)
        path.write_text(text,encoding='utf-8')
        self.write(f'설정 저장: {path}\n')
        return path

    def save(self):
        try: self.save_recipe()
        except (OSError,ValueError,ET.ParseError) as e: messagebox.showerror('저장 오류',str(e))

    def run(self):
        if self.busy:return
        try:
            script=Path(self.bake.get()).expanduser().resolve(strict=True)
            python=Path(self.python.get()).expanduser().resolve(strict=True)
            if not self.output.get().strip():raise ValueError('출력 경로를 지정하세요.')
            output=Path(self.output.get()).expanduser().resolve()
            if output.suffix.lower()!='.railmap' or output.exists():raise ValueError('기존에 없는 신규 .railmap 파일을 지정하세요.')
            if not output.parent.is_dir():raise ValueError('출력 폴더가 존재하지 않습니다.')
            margin=int(self.margin.get())
            if not 0<=margin<=8:raise ValueError('지형 여유 타일은 0~8입니다.')
            recipe=self.save_recipe()
            if recipe is None:return
            cmd=[str(python),'-u',str(script),'--landxml-config',str(recipe),'--output',str(output),'--terrain-margin-tiles',str(margin)]
            for dem in self.dem:cmd+=['--dem',dem]
            if self.tm.get():cmd+=['--editor-tm']
        except (OSError,ValueError,ET.ParseError) as e:
            messagebox.showerror('실행 오류',str(e));return
        self.write('\n실행: '+subprocess.list2cmdline(cmd)+'\n')
        self.busy=True
        self.cancel_requested.clear()
        for b in self.buttons:b.configure(state='disabled')
        self.stop.configure(state='normal')
        threading.Thread(target=self.worker,args=(cmd,script.parent,output),daemon=True).start()

    def worker(self,cmd,cwd,output):
        try:
            env={**os.environ,'PYTHONIOENCODING':'utf-8','PYTHONUNBUFFERED':'1'}
            self.proc=subprocess.Popen(cmd,cwd=str(cwd),env=env,stdout=subprocess.PIPE,stderr=subprocess.STDOUT,text=True,encoding='utf-8',errors='replace')
            if self.cancel_requested.is_set(): self.proc.terminate()
            for line in self.proc.stdout:self.jobs.put(('log',line))
            rc=self.proc.wait()
            ok=rc==0 and output.is_file()
            self.jobs.put(('log',f'\n{"완료" if ok else "실패 또는 중단"}: 종료 코드 {rc}, 출력 파일 {"있음" if output.is_file() else "없음"}\n'))
        except Exception as e:self.jobs.put(('log',f'실행 오류: {e}\n'))
        finally:
            self.proc=None;self.jobs.put(('done',None))

    def drain(self):
        while True:
            try:kind,data=self.jobs.get_nowait()
            except queue.Empty:break
            if kind=='log':self.write(data)
            else:
                self.busy=False
                for b in self.buttons:b.configure(state='normal')
                self.stop.configure(state='disabled')
        self.after(100,self.drain)

    def cancel(self):
        self.cancel_requested.set()
        proc = self.proc
        if proc and proc.poll() is None:
            try: proc.terminate()
            except OSError: pass
        self.write('중단 요청. 생성 중인 출력 파일은 직접 확인하세요.\n')

    def on_close(self):
        if self.busy:
            messagebox.showinfo('실행 중','중단 버튼을 누르고 실행이 종료된 후 창을 닫으세요.');return
        self.destroy()


if __name__=='__main__':
    App().mainloop()
