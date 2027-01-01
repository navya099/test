"""Tk GUI. 실행: python -m civil3d_bve.gui"""
from __future__ import annotations
import queue, threading, traceback
import tkinter as tk
from pathlib import Path
from tkinter import filedialog, messagebox, ttk

from .core import alignment_names, convert, split_paths
from .layout import convert_layout

class App(tk.Tk):
    def __init__(self):
        super().__init__()
        self.title('Civil 3D → BVE 선형 변환기')
        self.geometry('820x620'); self.minsize(760,560)
        self.q=queue.Queue(); self.worker=None
        self.landxml=tk.StringVar(); self.layout=tk.StringVar(); self.first_rail=tk.StringVar(value='1'); self.output=tk.StringVar(value=r'c:\temp\평면선형')
        self.use_turn=tk.BooleanVar(value=False); self.cant=tk.DoubleVar(value=0.0); self.offset=tk.StringVar(); self.alignment=tk.StringVar(); self.status=tk.StringVar(value='대기 중')
        self._build(); self.after(100,self._poll)

    def _build(self):
        root=ttk.Frame(self,padding=14); root.pack(fill='both',expand=True); root.columnconfigure(1,weight=1); root.rowconfigure(7,weight=1)
        ttk.Label(root,text='Civil 3D → BVE 실제선형 변환',font=('',16,'bold')).grid(row=0,column=0,columnspan=3,sticky='w',pady=(0,14))
        self._file_row(root,1,'LandXML (여러 개면 이어 붙임)',self.landxml,self._pick_landxml)
        self._file_row(root,2,'배선 LandXML (부본선, 없으면 비움)',self.layout,self._pick_layout)
        ttk.Label(root,text='출력 Prefix').grid(row=3,column=0,sticky='w',pady=6); ttk.Entry(root,textvariable=self.output).grid(row=3,column=1,sticky='ew',padx=8); ttk.Button(root,text='선택...',command=self._pick_output).grid(row=3,column=2)
        opt=ttk.LabelFrame(root,text='변환 옵션',padding=10); opt.grid(row=4,column=0,columnspan=3,sticky='ew',pady=10)
        ttk.Checkbutton(opt,text='.turn 보정 (곡선도 1 mm 이내, .switch 루트에는 사용 불가)',variable=self.use_turn).pack(side='left',padx=(0,20)); ttk.Label(opt,text='Cant').pack(side='left'); ttk.Entry(opt,textvariable=self.cant,width=10).pack(side='left',padx=6); ttk.Label(opt,text='첫 .rail 번호').pack(side='left',padx=(14,0)); ttk.Entry(opt,textvariable=self.first_rail,width=5).pack(side='left',padx=6)
        sel=ttk.Frame(opt); sel.pack(side='top',fill='x',pady=(0,8),before=opt.winfo_children()[0]); ttk.Label(sel,text='LandXML 선형').pack(side='left')
        self.names=ttk.Combobox(sel,textvariable=self.alignment,state='readonly',width=34); self.names.pack(side='left',padx=6)
        ttk.Label(sel,text='측점에 더할 값 (비우면 자동)').pack(side='left',padx=(14,0)); ttk.Entry(sel,textvariable=self.offset,width=10).pack(side='left',padx=6)
        bar=ttk.Frame(root); bar.grid(row=5,column=0,columnspan=3,sticky='ew',pady=(0,8)); bar.columnconfigure(1,weight=1)
        self.run_btn=ttk.Button(bar,text='변환 실행',command=self._run); self.run_btn.grid(row=0,column=0,padx=(0,10)); self.pb=ttk.Progressbar(bar,mode='indeterminate'); self.pb.grid(row=0,column=1,sticky='ew'); ttk.Label(bar,textvariable=self.status).grid(row=0,column=2,padx=(10,0))
        ttk.Label(root,text='실행 결과').grid(row=6,column=0,columnspan=3,sticky='w')
        self.log=tk.Text(root,height=20,wrap='word',font=('Consolas',10)); self.log.grid(row=7,column=0,columnspan=3,sticky='nsew',pady=(5,0)); sy=ttk.Scrollbar(root,orient='vertical',command=self.log.yview); sy.grid(row=7,column=3,sticky='ns'); self.log.configure(yscrollcommand=sy.set)

    def _file_row(self,parent,row,label,var,cmd):
        ttk.Label(parent,text=label).grid(row=row,column=0,sticky='w',pady=6); ttk.Entry(parent,textvariable=var).grid(row=row,column=1,sticky='ew',padx=8); ttk.Button(parent,text='찾기...',command=cmd).grid(row=row,column=2)
    def _pick_landxml(self):
        p=filedialog.askopenfilenames(title='LandXML (여러 개 선택하면 이어 붙입니다)',filetypes=[('LandXML','*.xml'),('All files','*.*')]);
        if p:self.landxml.set(' | '.join(p)); self._load_names()
    def _pick_layout(self):
        p=filedialog.askopenfilenames(title='배선 LandXML (든 선형을 모두 .rail 로 바꿉니다)',filetypes=[('LandXML','*.xml'),('All files','*.*')]);
        if p:self.layout.set(' | '.join(p))
    def _load_names(self):
        try: lists=[alignment_names(p) for p in split_paths(self.landxml.get())]
        except (OSError,ValueError): lists=[]
        names=list(dict.fromkeys(n for x in lists if len(lists)==1 or len(x)>1 for n in x))     # 이어 붙일 때는 골라야 하는 이름만
        self.names.configure(values=names)
        if self.alignment.get() not in names: self.alignment.set(names[0] if names else '')
    def _pick_output(self):
        p=filedialog.asksaveasfilename(title='출력 Prefix 선택',initialfile='평면선형',defaultextension='',filetypes=[('Output prefix','*.*')]);
        if p:self.output.set(str(Path(p).with_suffix('')))
    def _append(self,s): self.log.insert('end',s+'\n'); self.log.see('end')
    def _run(self):
        if self.worker and self.worker.is_alive(): return
        h,o=self.landxml.get().strip(),self.output.get().strip()
        if not h or not o: messagebox.showwarning('입력 확인','LandXML 파일과 출력 Prefix를 지정하세요.'); return
        if self.alignment.get() not in self.names.cget('values'): self._load_names()
        try: offset=float(self.offset.get()) if self.offset.get().strip() else None
        except ValueError: messagebox.showwarning('입력 확인','측점에 더할 값은 숫자여야 합니다.'); return
        name=self.alignment.get() or None; y=self.layout.get().strip()
        try: first=int(self.first_rail.get())
        except ValueError: messagebox.showwarning('입력 확인','첫 .rail 번호는 정수여야 합니다.'); return
        self.log.delete('1.0','end'); self.run_btn.state(['disabled']); self.pb.start(12); self.status.set('계산 중...')
        self.worker=threading.Thread(target=self._work,args=(h,o,name,offset,y,first),daemon=True); self.worker.start()
    def _work(self,h,o,name,offset,y,first):
        try:
            r=convert(h,o,use_turn=self.use_turn.get(),cant=self.cant.get(),progress=lambda s:self.q.put(('log',s)),alignment_name=name,offset=offset)
            y=convert_layout(r,y,Path(o).parent/'배선.txt',first_rail=first,progress=lambda s:self.q.put(('log',s))) if y else None
            self.q.put(('done',(r,y)))
        except Exception:
            self.q.put(('error',traceback.format_exc()))
    def _poll(self):
        try:
            while True:
                typ,data=self.q.get_nowait()
                if typ=='log': self._append(data)
                elif typ=='done':
                    data,layout=data
                    self.pb.stop(); self.run_btn.state(['!disabled']); self.status.set('완료')
                    self._append(''); self._append(f'nodes: {len(data.nodes)}  blocks: {len(data.blocks)}'); self._append(data.summary())
                    if layout: self._append(layout.summary())
                    [self._append('경고: '+w) for w in data.warnings+(layout.warnings if layout else [])]; self._append(''); self._append('출력 파일:'); [self._append('  '+p) for p in [*data.files.values(),*([layout.path] if layout else [])]]
                    messagebox.showinfo('완료','BVE 선형 변환이 완료되었습니다.')
                elif typ=='error':
                    self.pb.stop(); self.run_btn.state(['!disabled']); self.status.set('오류'); self._append(data); messagebox.showerror('변환 오류','변환 중 오류가 발생했습니다. 실행 결과 창을 확인하세요.')
        except queue.Empty: pass
        self.after(100,self._poll)

def main(): App().mainloop()

if __name__ == '__main__': main()
