"""ReCall 2: automatic screen context, interpreted locally."""
import hashlib
import json
import math
import os
from pathlib import Path
import queue
import subprocess
import sys
import threading
import time
import tkinter as tk
from tkinter import ttk, messagebox
import uuid

from history_store import History
from local_brain import LocalBrain, BrainError, Cancelled, MODEL, MODELS
from window_capture import WindowsCapture, enable_dpi_awareness

DATA = Path(os.environ.get('LOCALAPPDATA', str(Path.home()))) / 'ReCall' / 'automatic'
BG='#f3f5f9'; INK='#172339'; MUTED='#64748b'; ACCENT='#355ce0'

def open_path(path):
    if sys.platform=='win32': os.startfile(str(path))
    elif sys.platform=='darwin': subprocess.Popen(['open',str(path)])
    else: subprocess.Popen(['xdg-open',str(path)])

class ReCall(tk.Tk):
    def __init__(self, directory=DATA, backend=None, brain=None):
        super().__init__()
        self.title('ReCall')
        self.geometry('1180x830'); self.minsize(980,720); self.configure(bg=BG)
        self.history=History(directory); self.history.prune()
        self.brain=brain or LocalBrain(directory)
        try: self.backend=backend or WindowsCapture()
        except OSError: self.backend=None
        self.events=queue.Queue(); self.cancel=threading.Event()
        self.busy=False; self.automatic=False; self.hidden=False; self.closed=False
        self.worker=None; self.next_capture=0; self.selected=None; self.rows=[]
        self.settings_file=Path(directory)/'settings.json'
        self.model=tk.StringVar(value=MODEL); self.interval=tk.StringVar(value='60')
        self.scope=tk.StringVar(value='Active window')
        self.exclusions=tk.StringVar(value='InPrivate;Incognito;1Password;Bitwarden;KeePass')
        self.search=tk.StringVar(); self.status=tk.StringVar(value='Capture paused')
        try:
            settings=json.loads(self.settings_file.read_text(encoding='utf-8'))
            if settings.get('model') in MODELS: self.model.set(settings['model'])
            if settings.get('interval') in ('30','60','120','300'): self.interval.set(settings['interval'])
            if settings.get('scope') in ('Active window','Entire desktop'): self.scope.set(settings['scope'])
            if isinstance(settings.get('exclusions'),str): self.exclusions.set(settings['exclusions'])
        except (OSError,ValueError,TypeError): pass
        self.build()
        self.search.trace_add('write',lambda *_:self.refresh())
        self.protocol('WM_DELETE_WINDOW',self.close)
        self.refresh(); self.welcome()
        self.after(150,self.poll)
        self.after(1000,self.tick)
    def build(self):
        style=ttk.Style(self); style.theme_use('clam')
        style.configure('TFrame',background=BG)
        style.configure('TLabel',background=BG,foreground=INK,font=('Segoe UI',11))
        style.configure('TButton',padding=(12,9),font=('Segoe UI',10))
        style.configure('Primary.TButton',background=ACCENT,foreground='white')
        style.map('Primary.TButton',background=[('active','#2547bb')])
        style.configure('TCombobox',padding=5,font=('Segoe UI',10))
        style.configure('Treeview',rowheight=45,font=('Segoe UI',10),background='white',fieldbackground='white')
        style.configure('Treeview.Heading',font=('Segoe UI',10,'bold'))
        head=ttk.Frame(self,padding=(24,18)); head.pack(fill='x')
        ttk.Label(head,text='ReCall',font=('Segoe UI',29,'bold')).pack(side='left')
        controls=ttk.Frame(self,padding=(24,0,24,14)); controls.pack(fill='x')
        self.auto_button=ttk.Button(controls,text='Start capture',style='Primary.TButton',command=self.start_auto)
        self.auto_button.pack(side='left')
        ttk.Button(controls,text='Pause',command=self.pause).pack(side='left',padx=8)
        self.capture_button=ttk.Button(controls,text='Capture now',command=self.capture_now)
        self.capture_button.pack(side='left')
        ttk.Button(controls,text='Setup & settings',command=self.settings).pack(side='right')
        footer=ttk.Frame(self,padding=(24,12)); footer.pack(side='bottom',fill='x')
        ttk.Label(footer,textvariable=self.status,foreground=MUTED,wraplength=1100).pack(anchor='w')
        body=ttk.Frame(self,padding=(24,0,24,0)); body.pack(fill='both',expand=True)
        sidebar=ttk.Frame(body,width=310); sidebar.pack(side='left',fill='y',padx=(0,22)); sidebar.pack_propagate(False)
        ttk.Label(sidebar,text='CAPTURE HISTORY',font=('Segoe UI',10,'bold'),foreground=MUTED).pack(anchor='w',pady=(0,10))
        ttk.Entry(sidebar,textvariable=self.search).pack(fill='x')
        ttk.Label(sidebar,text='Search your recent work',font=('Segoe UI',9),foreground=MUTED).pack(anchor='w',pady=(3,10))
        box=ttk.Frame(sidebar); box.pack(fill='both',expand=True)
        self.timeline=ttk.Treeview(box,columns=('when',),show='tree headings',selectmode='browse')
        self.timeline.heading('#0',text='Activity'); self.timeline.column('#0',width=205)
        self.timeline.heading('when',text='Time'); self.timeline.column('when',width=75,stretch=False)
        scroll=ttk.Scrollbar(box,orient='vertical',command=self.timeline.yview)
        self.timeline.configure(yscrollcommand=scroll.set)
        scroll.pack(side='right',fill='y'); self.timeline.pack(side='left',fill='both',expand=True)
        self.timeline.bind('<<TreeviewSelect>>',self.select)
        ttk.Label(sidebar,text='Keeps up to 100 captures for 7 days.\nAutomatic capture starts only when enabled.',foreground=MUTED,font=('Segoe UI',9),wraplength=290).pack(anchor='w',pady=12)
        ttk.Button(sidebar,text='Delete selected capture',command=self.delete).pack(fill='x',pady=3)
        ttk.Button(sidebar,text='Clear capture history',command=self.clear_history).pack(fill='x',pady=3)
        self.content=ttk.Frame(body); self.content.pack(side='left',fill='both',expand=True)
        self.heading=tk.StringVar(value='A clearer return to your task')
        ttk.Label(self.content,textvariable=self.heading,font=('Segoe UI',22,'bold'),wraplength=720).pack(anchor='w',pady=(0,6))
        self.meta=tk.StringVar()
        ttk.Label(self.content,textvariable=self.meta,foreground=MUTED,wraplength=700).pack(anchor='w',pady=(0,12))
        textframe=ttk.Frame(self.content); textframe.pack(fill='both',expand=True)
        self.detail=tk.Text(textframe,wrap='word',bg='white',fg=INK,relief='flat',padx=22,pady=20,font=('Segoe UI',12),state='disabled',cursor='arrow')
        bar=ttk.Scrollbar(textframe,command=self.detail.yview); self.detail.configure(yscrollcommand=bar.set)
        bar.pack(side='right',fill='y'); self.detail.pack(side='left',fill='both',expand=True)
        self.detail.tag_configure('section',foreground=ACCENT,font=('Segoe UI',10,'bold'),spacing1=18,spacing3=7)
        self.detail.tag_configure('body',spacing3=8,lmargin2=8)
        self.detail.tag_configure('quiet',foreground=MUTED,font=('Segoe UI',10),spacing3=12)
        bottom=ttk.Frame(self.content); bottom.pack(fill='x',pady=12)
        ttk.Button(bottom,text='View captured screenshot',command=self.preview).pack(side='left')
        ttk.Button(bottom,text='Show latest context',command=self.latest).pack(side='right')
    def display(self, sections):
        self.detail.configure(state='normal'); self.detail.delete('1.0','end')
        for title,body in sections:
            self.detail.insert('end',title+'\n','section')
            self.detail.insert('end',body+'\n','body')
        self.detail.configure(state='disabled'); self.detail.yview_moveto(0)
    def welcome(self):
        self.selected=None; self.heading.set('Pick up where you left off')
        self.meta.set('Automatic screen context • No task description needed')
        self.display([
            ('01  SET UP LOCAL AI','Install Ollama and run Setup-AI.bat once to download the vision model. Then use Check local AI in settings.'),
            ('02  WORK AS USUAL','Start capture, then switch to your work. ReCall reads the active window every 60 seconds by default. You can also take a single capture.'),
            ('03  RETURN WITH CONTEXT','Select a capture to see the inferred stage, earlier activity, visible evidence, and suggested next steps.'),
            ('WHAT RECALL CAN KNOW','ReCall only sees captured screens. It cannot recover activity before the first capture or reliably know your intention. Its summaries are AI inferences that may be wrong.'),
        ])
    def refresh(self):
        self.rows=self.history.recent()
        self.timeline.delete(*self.timeline.get_children())
        q=self.search.get().casefold()
        for r in self.rows:
            if q not in (r['window']+' '+json.dumps(r['analysis'],ensure_ascii=False)).casefold(): continue
            self.timeline.insert('', 'end',iid=r['id'],text=r['analysis']['title'],values=(time.strftime('%H:%M',time.localtime(r['created'])),))
    def select(self,event=None):
        ids=self.timeline.selection()
        if ids:
            row=next((r for r in self.rows if r['id']==ids[0]),None)
            if row: self.show(row)
    def latest(self):
        if self.rows: self.show(self.rows[0])
        else: self.welcome()
    def show(self,row):
        self.selected=row; a=row['analysis']
        self.heading.set(a['title'])
        self.meta.set(f"{row['time_label']}  •  {row['scope']}  •  Model confidence: {a['confidence']} (self-assessed)")
        bullets=lambda values: '\n'.join('• '+x for x in values) if values else 'Not enough visible evidence.'
        self.display([
            ('CURRENT STAGE · INFERRED',a['current_stage']),
            ('WHAT YOU WERE DOING BEFORE',a['previous_activity']),
            ('SUGGESTED NEXT STEPS',bullets(a['next_steps'])),
            ('VISIBLE EVIDENCE · AI-EXTRACTED',bullets(a['observations'])),
            ('WHAT IS UNCERTAIN',bullets(a['uncertainties']) if a['uncertainties'] else 'The model listed no specific uncertainty. Its interpretation can still be wrong.'),
            ('CAPTURE SOURCE',row['window']+'\nLocal model: '+row['model'])
        ])
    def settings(self):
        if self.busy: messagebox.showinfo('Please wait','Wait for the current analysis to finish before changing settings.',parent=self); return
        self.pause()
        win=tk.Toplevel(self); win.title('ReCall setup & settings'); win.geometry('710x700'); win.transient(self); win.grab_set()
        f=ttk.Frame(win,padding=24); f.pack(fill='both',expand=True)
        ttk.Label(f,text='Make ReCall work on your laptop',font=('Segoe UI',20,'bold')).pack(anchor='w')
        ttk.Label(f,text='One-time setup: install Ollama, then run Setup-AI.bat.\nThe model download needs internet. Daily use can be offline.',wraplength=650).pack(anchor='w',pady=14)
        for label,var,choices in [('Local vision model',self.model,MODELS),('Capture interval (seconds)',self.interval,('30','60','120','300')),('Capture area',self.scope,('Active window','Entire desktop'))]:
            ttk.Label(f,text=label).pack(anchor='w',pady=(8,4))
            ttk.Combobox(f,textvariable=var,values=choices,state='readonly').pack(fill='x')
        ttk.Label(f,text='Skip foreground windows containing (separate with semicolons)').pack(anchor='w',pady=(16,4))
        ttk.Entry(f,textvariable=self.exclusions).pack(fill='x')
        ttk.Label(f,text='Entire desktop includes all monitors and visible background windows.\nTitle exclusions check only the foreground window; Pause is the reliable way to stop capture.',foreground=MUTED,wraplength=650,font=('Segoe UI',10)).pack(anchor='w',pady=12)
        ttk.Button(f,text='Check local AI',command=lambda:self.check_setup(win)).pack(anchor='w',pady=5)
        ttk.Button(f,text='Open data folder',command=lambda:open_path(self.history.directory)).pack(anchor='w',pady=5)
        ttk.Label(f,text='The 2B model uses less memory but may be less accurate.\nIf you select it, first run: ollama pull qwen3-vl:2b-instruct',foreground=MUTED,wraplength=650,font=('Segoe UI',10)).pack(anchor='w',pady=10)
        def done():
            self.save_settings(); win.destroy()
        ttk.Button(f,text='Save settings',style='Primary.TButton',command=done).pack(anchor='e',pady=10)
        win.protocol('WM_DELETE_WINDOW',done)
    def save_settings(self):
        settings={k:getattr(self,k).get() for k in ('model','interval','scope','exclusions')}
        self.settings_file.write_text(json.dumps(settings,indent=2),encoding='utf-8')
    def check_setup(self,win=None):
        if self.busy: return
        if win: self.save_settings(); win.destroy()
        self.launch_check(False)
    def start_auto(self):
        if self.busy or self.automatic: return
        if not self.backend:
            messagebox.showerror('Windows required','Automatic screen capture requires Windows.',parent=self); return
        self.launch_check(True)
    def launch_check(self, start):
        self.busy=True; self.cancel=threading.Event(); cancel=self.cancel; model=self.model.get()
        self.status.set('Preparing analysis…'); self.update_buttons()
        def work():
            try:
                self.brain.check(model,cancel)
                self.events.put(('checked',start))
            except Cancelled: self.events.put(('cancelled',None))
            except Exception as e: self.events.put(('error',str(e)))
        self.worker=threading.Thread(target=work,daemon=True); self.worker.start()
    def pause(self):
        self.automatic=False; self.cancel.set(); self.next_capture=0
        self.status.set('Capture paused · Cancelling the current analysis' if self.busy else 'Capture paused')
        self.update_buttons()
    def update_buttons(self):
        self.auto_button.configure(state='disabled' if self.busy or self.automatic else 'normal',text='Capturing' if self.automatic else 'Start capture')
        self.capture_button.configure(state='disabled' if self.busy else 'normal')
    def tick(self):
        if self.closed: return
        if self.automatic and not self.busy and time.monotonic()>=self.next_capture: self.capture(False)
        self.after(1000,self.tick)
    def capture_now(self):
        if self.busy: return
        if not self.backend:
            messagebox.showerror('Windows required','Screen capture requires Windows.',parent=self); return
        self.busy=True; self.update_buttons()
        self.status.set('Capturing in 3 seconds · Switch to your activity')
        self.cancel=threading.Event(); self.hidden=True; self.withdraw()
        self.after(3000,lambda:self.capture(True,prepared=True))
    def capture(self,manual=False,prepared=False):
        if not prepared:
            if self.busy: return
            self.busy=True; self.cancel=threading.Event(); self.update_buttons()
        cancel=self.cancel
        if cancel.is_set(): self.events.put(('cancelled',None)); return
        model=self.model.get(); scope=self.scope.get()
        exclusions=[x.strip().casefold() for x in self.exclusions.get().split(';') if x.strip()]
        history=self.history.recent(4)
        folder=self.history.images
        self.status.set('Capturing your activity…')
        def work():
            path=None
            try:
                foreground=self.backend.foreground()
                if not foreground or foreground['pid']==os.getpid():
                    self.events.put(('skipped','Waiting for an activity · Switch to another window to continue capturing')); return
                if any(x in foreground['title'].casefold() for x in exclusions):
                    self.events.put(('skipped','Capture skipped · Excluded window')); return
                if cancel.is_set(): raise Cancelled()
                identifier=uuid.uuid4().hex; path=folder/(identifier+'.png')
                if scope=='Entire desktop': self.backend.capture_desktop(path)
                else: self.backend.capture(foreground['handle'],path)
                self.events.put(('captured',None))
                if cancel.is_set(): raise Cancelled()
                digest=hashlib.sha256(path.read_bytes()).hexdigest()
                if not manual and history and digest==history[0]['digest'] and foreground['title']==history[0]['window'] and scope==history[0]['scope']:
                    self.events.put(('skipped','No changes detected · Your latest activity is up to date')); return
                created=time.time()
                analysis=self.brain.analyze(model,path,foreground['title'],scope,history,cancel)
                if cancel.is_set(): raise Cancelled()
                analysis['_previous_capture_id'] = history[0]['id'] if history else None
                self.events.put(('result',dict(id=identifier,created=created,window=foreground['title'],scope=scope,image=str(path),digest=digest,model=model,analysis=analysis)))
                path=None  # Main thread owns it after successful handoff.
            except Cancelled: self.events.put(('cancelled',None))
            except Exception as e: self.events.put(('error',str(e)))
            finally:
                if path: path.unlink(missing_ok=True)
        self.worker=threading.Thread(target=work,daemon=True); self.worker.start()
    def reveal(self):
        if self.hidden: self.hidden=False; self.deiconify(); self.lift()
    def poll(self):
        if self.closed: return
        try:
            while True:
                kind,payload=self.events.get_nowait()
                if kind=='captured':
                    self.reveal()
                    if not self.cancel.is_set(): self.status.set('Creating your activity summary…')
                    continue
                self.reveal(); self.busy=False
                if self.cancel.is_set():
                    if kind=='result': Path(payload['image']).unlink(missing_ok=True)
                    self.status.set('Capture paused · Current analysis cancelled')
                elif kind=='checked':
                    self.automatic=payload
                    self.next_capture=time.monotonic()+5
                    self.status.set('Capture starts in 5 seconds · Switch to your activity' if payload else 'Analysis ready')
                elif kind=='result':
                    try:
                        self.history.add(payload); self.history.prune(); self.refresh(); self.latest()
                        self.status.set('Activity saved · Capture continues' if self.automatic else 'Activity saved · Capture paused')
                    except Exception as e:
                        self.automatic=False
                        self.status.set('Unable to save activity: '+str(e))
                elif kind=='error':
                    self.automatic=False; self.status.set('Capture paused · '+payload)
                    messagebox.showerror('Unable to complete analysis',payload,parent=self)
                elif kind=='skipped': self.status.set(payload)
                self.next_capture=time.monotonic()+int(self.interval.get())
                if kind=='checked' and payload: self.next_capture=time.monotonic()+5
                self.update_buttons()
        except queue.Empty: pass
        self.after(150,self.poll)
    def preview(self):
        if not self.selected: return
        path=Path(self.selected['image'])
        try:
            photo=tk.PhotoImage(file=str(path))
            ratio=max(1,math.ceil(photo.width()/950),math.ceil(photo.height()/650))
            image=photo.subsample(ratio,ratio)
            win=tk.Toplevel(self); win.title('Captured screen • '+self.selected['time_label']); win.configure(bg=BG)
            label=tk.Label(win,image=image,bg=BG); label.image=image; label.pack(padx=12,pady=12)
            ttk.Button(win,text='Open full-size image',command=lambda:open_path(path)).pack(pady=(0,12))
        except (tk.TclError,OSError) as e: messagebox.showerror('Image unavailable',str(e),parent=self)
    def delete(self):
        if self.busy: messagebox.showinfo('Analysis in progress','Pause and wait for the current analysis to finish before deleting.',parent=self); return
        if self.selected and messagebox.askyesno('Delete capture','Delete this screenshot and its summary?',parent=self):
            self.history.remove([self.selected['id']]); self.refresh(); self.latest()
    def clear_history(self):
        if self.busy: messagebox.showinfo('Analysis in progress','Pause and wait for the current analysis to finish before clearing history.',parent=self); return
        if messagebox.askyesno('Clear history','Delete all automatic screenshots and summaries? Your older manual tasks are kept.',parent=self):
            self.pause(); self.history.remove([r['id'] for r in self.history.recent(100000)]); self.refresh(); self.welcome()
    def close(self):
        if self.closed: return
        self.closed=True; self.automatic=False; self.cancel.set()
        self.save_settings()
        self.brain.close()
        self.history.close()
        for callback in self.tk.call('after','info'):
            self.after_cancel(callback)
        self.destroy()

if __name__=='__main__':
    from desktop import ReCall as DesktopApp
    enable_dpi_awareness()
    app=DesktopApp()
    app.mainloop()
