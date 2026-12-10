"""ReCall desktop experience: activity continuity, evidence, feedback and studies."""
import json
import math
from pathlib import Path
import time
import tkinter as tk
from tkinter import ttk, messagebox, filedialog, simpledialog
from tkinter import font as tkfont

from recall_ai import ReCall as CaptureApp, open_path
from local_brain import MODEL, MODELS
from window_capture import enable_dpi_awareness
from study import Study

PALETTES={
 'light':dict(bg='#F3F5F9',surface='#FFFFFF',ink='#19263B',muted='#596B82',accent='#3459D9',line='#D5DDE8',select='#DFE7FF'),
 'dark':dict(bg='#111823',surface='#1C2635',ink='#E9EEF7',muted='#A6B5C9',accent='#9BB8FF',line='#35435A',select='#344971')}
MODES={'Balanced':MODELS[0],'Lightweight':MODELS[1]}
INTERVALS={'30 seconds':'30','1 minute':'60','2 minutes':'120','5 minutes':'300'}

def short(text,limit=70):
    return text if len(text)<=limit else text[:limit-1].rstrip()+'…'

def bullets(values,empty='No additional details available.'):
    return '\n'.join('• '+x for x in values) if values else empty

class ReCall(CaptureApp):
    def build(self):
        self.dark=tk.BooleanVar(value=False)
        try: self.dark.set(bool(json.loads(self.settings_file.read_text()).get('dark_mode',False)))
        except (OSError,ValueError,TypeError,AttributeError): pass
        self.study=Study(self.history.directory)
        self.study_condition=None; self.pause_until=None; self.resume_notice=None
        self.style=ttk.Style(self); self.style.theme_use('clam')
        self.theme()
        self.title('ReCall'); self.minsize(900,650)
        self.grid_columnconfigure(0,weight=1); self.grid_rowconfigure(2,weight=1)
        head=ttk.Frame(self,padding=(24,16)); head.grid(row=0,column=0,sticky='ew')
        ttk.Label(head,text='ReCall',style='Brand.TLabel').pack(side='left')
        ttk.Button(head,text='Settings',command=self.settings).pack(side='right')
        ttk.Button(head,text='Study',command=self.study_dialog).pack(side='right',padx=8)
        controls=ttk.Frame(self,padding=(24,0,24,14)); controls.grid(row=1,column=0,sticky='ew')
        self.auto_button=ttk.Button(controls,text='Start capture',style='Primary.TButton',command=self.start_auto); self.auto_button.pack(side='left')
        self.pause_button=ttk.Button(controls,text='Pause',command=self.pause); self.pause_button.pack(side='left',padx=8)
        ttk.Button(controls,text='Pause for 5 min',command=self.pause_five).pack(side='left')
        self.capture_button=ttk.Button(controls,text='Capture now',command=self.capture_now); self.capture_button.pack(side='left',padx=8)
        ttk.Button(controls,text='Welcome back',command=self.latest).pack(side='right')
        body=ttk.Frame(self,padding=(24,0,24,0)); body.grid(row=2,column=0,sticky='nsew')
        body.grid_rowconfigure(0,weight=1); body.grid_columnconfigure(1,weight=1)
        side=ttk.Frame(body,width=280); side.grid(row=0,column=0,sticky='nsew',padx=(0,20)); side.grid_propagate(False)
        side.grid_columnconfigure(0,weight=1); side.grid_rowconfigure(3,weight=1)
        ttk.Label(side,text='Activity history',style='Section.TLabel').grid(row=0,column=0,sticky='w',pady=(0,10))
        ttk.Entry(side,textvariable=self.search).grid(row=1,column=0,sticky='ew')
        ttk.Label(side,text='Search activities and details',style='Muted.TLabel').grid(row=2,column=0,sticky='w',pady=(4,10))
        box=ttk.Frame(side); box.grid(row=3,column=0,sticky='nsew'); box.grid_rowconfigure(0,weight=1); box.grid_columnconfigure(0,weight=1)
        self.timeline=ttk.Treeview(box,columns=('when',),show='tree headings',selectmode='browse',height=4)
        self.timeline.heading('#0',text='Task / activity'); self.timeline.column('#0',width=183,minwidth=100)
        self.timeline.heading('when',text='Time'); self.timeline.column('when',width=65,stretch=False)
        self.timeline.grid(row=0,column=0,sticky='nsew')
        bar=ttk.Scrollbar(box,command=self.timeline.yview); bar.grid(row=0,column=1,sticky='ns'); self.timeline.configure(yscrollcommand=bar.set)
        self.timeline.bind('<<TreeviewSelect>>',self.select)
        ttk.Label(side,text='Up to 100 activities · 7-day history',style='Muted.TLabel').grid(row=4,column=0,sticky='w',pady=10)
        for row,(label,cmd) in enumerate([('Organize task',self.organize),('Delete activity',self.delete),('Clear history',self.clear_history)],5):
            ttk.Button(side,text=label,command=cmd).grid(row=row,column=0,sticky='ew',pady=3)
        self.content=ttk.Frame(body); self.content.grid(row=0,column=1,sticky='nsew')
        self.content.grid_columnconfigure(0,weight=1); self.content.grid_rowconfigure(2,weight=1)
        self.heading=tk.StringVar(); self.meta=tk.StringVar(); self.full_heading='Welcome to ReCall'
        self.heading_label=ttk.Label(self.content,textvariable=self.heading,style='Title.TLabel',width=1)
        self.heading_label.grid(row=0,column=0,sticky='ew',pady=(0,7))
        self.meta_label=ttk.Label(self.content,textvariable=self.meta,style='Muted.TLabel',wraplength=580)
        self.meta_label.grid(row=1,column=0,sticky='ew',pady=(0,12))
        self.content.bind('<Configure>',self.resize_content)
        self.tabs=ttk.Notebook(self.content); self.tabs.grid(row=2,column=0,sticky='nsew')
        self.views={}
        for name in ('Overview','Details','Timeline'):
            frame=ttk.Frame(self.tabs); self.tabs.add(frame,text=name)
            frame.grid_rowconfigure(0,weight=1); frame.grid_columnconfigure(0,weight=1)
            text=tk.Text(frame,wrap='word',relief='flat',padx=20,pady=16,font=('Segoe UI',11),state='disabled',height=5,width=1)
            text.grid(row=0,column=0,sticky='nsew'); bar=ttk.Scrollbar(frame,command=text.yview); bar.grid(row=0,column=1,sticky='ns'); text.configure(yscrollcommand=bar.set)
            self.views[name]=text
        self.detail=self.views['Overview']
        actions=ttk.Frame(self.content); actions.grid(row=3,column=0,sticky='ew',pady=10)
        for i,(label,cmd) in enumerate([('View screenshot',self.preview),('Compare captures',self.compare),('Review summary',self.correct)]):
            ttk.Button(actions,text=label,command=cmd).grid(row=0,column=i,sticky='ew',padx=(0,6)); actions.grid_columnconfigure(i,weight=1)
        resume=ttk.Frame(self.content); resume.grid(row=4,column=0,sticky='ew',pady=(0,8))
        self.ready_button=ttk.Button(resume,text='Ready to continue',style='Primary.TButton',command=self.ready); self.ready_button.pack(side='left')
        self.ready_label=tk.StringVar(value='')
        ttk.Label(resume,textvariable=self.ready_label,style='Muted.TLabel').pack(side='left',padx=12)
        footer=ttk.Frame(self,padding=(24,10)); footer.grid(row=3,column=0,sticky='ew')
        self.status_label=ttk.Label(footer,textvariable=self.status,style='Muted.TLabel',wraplength=1050); self.status_label.pack(anchor='w')
        self.theme()
        self.bind('<FocusIn>',self.on_return)
    def theme(self):
        p=PALETTES['dark' if self.dark.get() else 'light']; self.palette=p
        self.configure(bg=p['bg'])
        s=getattr(self,'style',ttk.Style(self))
        s.configure('.',background=p['bg'],foreground=p['ink'],font=('Segoe UI',10),bordercolor=p['line'],lightcolor=p['line'],darkcolor=p['line'])
        s.configure('TFrame',background=p['bg']); s.configure('TLabel',background=p['bg'],foreground=p['ink'])
        s.configure('Muted.TLabel',foreground=p['muted'],font=('Segoe UI',9))
        s.configure('Section.TLabel',foreground=p['muted'],font=('Segoe UI',10,'bold'))
        s.configure('Brand.TLabel',font=('Segoe UI',28,'bold'))
        s.configure('Title.TLabel',font=('Segoe UI',19,'bold'))
        s.configure('TButton',background=p['surface'],foreground=p['ink'],padding=(10,8),bordercolor=p['line'])
        s.map('TButton',background=[('active',p['select']),('disabled',p['bg'])],foreground=[('disabled',p['muted'])])
        s.configure('Primary.TButton',background='#3459D9',foreground='#FFFFFF')
        s.map('Primary.TButton',background=[('active','#2949B9'),('disabled',p['surface'])],foreground=[('disabled',p['muted'])])
        for kind in ('TEntry','TCombobox','TSpinbox'):
            s.configure(kind,fieldbackground=p['surface'],foreground=p['ink'],insertcolor=p['ink'],padding=6)
            s.map(kind,fieldbackground=[('readonly',p['surface'])],foreground=[('readonly',p['ink'])],selectbackground=[('readonly',p['select'])],selectforeground=[('readonly',p['ink'])])
        s.configure('TCheckbutton',background=p['bg'],foreground=p['ink'])
        s.map('TCheckbutton',background=[('active',p['bg'])])
        s.configure('Treeview',background=p['surface'],fieldbackground=p['surface'],foreground=p['ink'],rowheight=34,bordercolor=p['line'])
        s.configure('Treeview.Heading',background=p['bg'],foreground=p['muted'],font=('Segoe UI',9,'bold'))
        s.map('Treeview',background=[('selected',p['select'])],foreground=[('selected',p['ink'])])
        s.configure('TNotebook',background=p['bg'],borderwidth=0)
        s.configure('TNotebook.Tab',background=p['bg'],foreground=p['muted'],padding=(16,9))
        s.map('TNotebook.Tab',background=[('selected',p['surface'])],foreground=[('selected',p['ink'])])
        s.configure('Vertical.TScrollbar',background=p['surface'],troughcolor=p['bg'],arrowcolor=p['muted'])
        self.option_add('*TCombobox*Listbox.background',p['surface']); self.option_add('*TCombobox*Listbox.foreground',p['ink'])
        def walk(widget):
            if isinstance(widget,(tk.Toplevel,tk.Canvas,tk.Frame,tk.Label)): widget.configure(bg=p['bg'])
            if isinstance(widget,tk.Label): widget.configure(fg=p['ink'])
            if isinstance(widget,tk.Text):
                widget.configure(bg=p['surface'],fg=p['ink'],insertbackground=p['ink'],selectbackground=p['select'],selectforeground=p['ink'])
                widget.tag_configure('section',foreground=p['accent'],font=('Segoe UI',10,'bold'),spacing1=14,spacing3=7)
                widget.tag_configure('body',spacing3=10)
            for child in widget.winfo_children(): walk(child)
        walk(self)
    def resize_content(self,event=None):
        width=max(220,self.content.winfo_width()-12)
        self.meta_label.configure(wraplength=width)
        font=tkfont.Font(font=self.style.lookup('Title.TLabel','font')); title=self.full_heading
        while len(title)>1 and font.measure(title)>width: title=title[:-2].rstrip()+'…'
        self.heading.set(title)
        if hasattr(self,'status_label'): self.status_label.configure(wraplength=max(300,self.winfo_width()-60))
    def set_text(self,name,sections):
        widget=self.views[name]; widget.configure(state='normal'); widget.delete('1.0','end')
        for heading,body in sections:
            widget.insert('end',heading+'\n','section'); widget.insert('end',body+'\n','body')
        widget.configure(state='disabled'); widget.yview_moveto(0)
    def welcome(self):
        if self.rows: self.show(self.rows[0]); return
        self.selected=None; self.full_heading='Welcome to ReCall'; self.resize_content()
        self.meta.set('Keep track of your work and return with context.')
        self.set_text('Overview',[
            ('Start your activity history','Select Start capture, then switch to your work. ReCall saves screenshots and creates activity summaries as you go.'),
            ('Pick up where you left off','Return here for a brief overview and a suggested next step. Open Details for more context or view the original screenshot.'),
            ('Stay in control','Pause at any time. Manage capture preferences and appearance in Settings.'),
            ('About your summaries','Summaries and next steps are AI-generated interpretations of captured screens. Review the evidence when details matter.')])
        self.set_text('Details',[('No activity selected','Your first capture will appear here.')]); self.set_text('Timeline',[('Your timeline starts here','Related captures will appear together in Activity history.')])
        self.ready_label.set(''); self.tabs.select(0)
    def refresh(self):
        self.rows=self.history.recent(); self.groups={}
        if not hasattr(self,'timeline'): return
        opened={self.timeline.item(i,'text') for i in self.timeline.get_children() if self.timeline.item(i,'open')}
        self.timeline.delete(*self.timeline.get_children())
        if self.study.active and self.study_condition=='Without ReCall': return
        q=self.search.get().casefold()
        for row in self.rows:
            if q not in (row['group']+' '+row['window']+' '+json.dumps(row['analysis'],ensure_ascii=False)).casefold(): continue
            group=row['group']
            if group not in self.groups:
                key='group-'+str(len(self.groups)); self.groups[group]=key
                self.timeline.insert('','end',iid=key,text=group,open=(not opened or group in opened))
            self.timeline.insert(self.groups[group],'end',iid=row['id'],text=short(row['analysis']['title'],45),values=(time.strftime('%H:%M',time.localtime(row['created'])),))
    def select(self,event=None):
        if self.study.active: return
        ids=self.timeline.selection()
        if not ids:return
        row=next((r for r in self.rows if r['id']==ids[0]),None)
        if row is None:
            group=next((g for g,i in self.groups.items() if i==ids[0]),None)
            row=next((r for r in self.rows if r['group']==group),None)
        if row:self.show(row)
    def latest(self):
        if self.study.active:return
        self.resume_notice=time.monotonic()
        if self.rows:self.show(self.rows[0]); self.tabs.select(0)
        else:self.welcome()
    def show(self,row):
        self.selected=row; a=row['analysis']; self.full_heading=a['title']; self.resize_content()
        self.meta.set(f"{row['time_label']} · {row['group']}"+(' · Edited by you' if row['corrected'] else ' · AI summary'))
        self.set_text('Overview',[
            ('Where you left off',a['current_stage']),
            ('Previously',a['previous_activity']),
            ('Suggested next step',a['next_steps'][0] if a['next_steps'] else 'Review the screenshot to decide how to continue.'),
            ('What changed',bullets(a.get('changes',[]),'No comparison is available for this capture.'))])
        self.set_text('Details',[
            ('Activity',a['title']),('Activity summary',a.get('summary') or a['current_stage']),
            ('What changed',bullets(a.get('changes',[]),'No comparison was generated for this capture.')),
            ('Suggested next steps',bullets(a['next_steps'],'No next steps could be inferred from this capture.')),
            ('Visible details',bullets(a.get('visible_details',[]))),
            ('Screen evidence',bullets(a['observations'])),
            ('Uncertainty',bullets(a['uncertainties'],'No specific uncertainty was identified. The summary may still contain errors.')),
            ('Summary confidence',a['confidence'].capitalize()+' · Estimated by the AI, not a measured accuracy score.'),
            ('Source',row['window']+'\n'+row['scope']+' · '+row['time_label']),
            ('Your feedback',row['meta'].get('feedback','Not reviewed'))])
        group_rows=[r for r in reversed(self.rows) if r['group']==row['group'] and r['created']<=row['created']]
        self.set_text('Timeline',[(r['time_label'],r['analysis']['title']+'\n'+r['analysis']['current_stage']) for r in group_rows])
        if not self.study.active:self.ready_label.set('')
    def on_return(self,event):
        if event.widget is self and not self.study.active:self.resume_notice=time.monotonic()
    def ready(self):
        if not self.selected and not self.study.active:return
        if self.study.active:
            seconds=self.study.mark('ready_seconds'); self.ready_label.set(f'Ready after {seconds:.1f}s')
        else:self.ready_label.set('You’re ready to continue')
        self.status.set('Return to your activity when you’re ready.')
    def start_auto(self):
        if self.study.active:return
        self.pause_until=None
        super().start_auto()
    def capture_now(self):
        if self.study.active:return
        super().capture_now()
    def pause(self):
        self.pause_until=None
        super().pause()
    def pause_five(self):
        if not self.automatic:
            self.status.set('Capture is already paused. Select Start capture to begin.'); return
        super().pause(); self.pause_until=time.monotonic()+300
        self.status.set('Capture paused · Resumes in 5 minutes')
    def tick(self):
        if self.closed:return
        if self.pause_until and time.monotonic()>=self.pause_until and not self.busy:
            self.pause_until=None; self.start_auto()
        super().tick()
    def idle_required(self):
        if self.busy or self.study.active:
            messagebox.showinfo('Activity in progress','Finish the current analysis or study trial before making this change.',parent=self);return False
        return True
    def settings(self):
        if not self.idle_required():return
        self.pause()
        win=tk.Toplevel(self); win.title('ReCall · Settings'); win.geometry('680x650'); win.minsize(640,650); win.transient(self); win.grab_set()
        win.grid_columnconfigure(0,weight=1); win.grid_rowconfigure(1,weight=1)
        header=ttk.Frame(win,padding=20); header.grid(row=0,column=0,sticky='ew')
        ttk.Label(header,text='Settings',style='Title.TLabel').pack(anchor='w')
        ttk.Label(header,text='Personalize how ReCall captures and presents your work.',style='Muted.TLabel').pack(anchor='w',pady=(6,0))
        notebook=ttk.Notebook(win);notebook.grid(row=1,column=0,sticky='nsew',padx=20)
        frames={}
        for name in ('General','Analysis','Help'):
            frame=ttk.Frame(notebook,padding=16); notebook.add(frame,text=name); frames[name]=frame
        f=frames['General']
        ttk.Checkbutton(f,text='Dark mode',variable=self.dark,command=self.theme).pack(anchor='w',pady=(0,18))
        display_interval=tk.StringVar(value=next(k for k,v in INTERVALS.items() if v==self.interval.get()))
        def field(parent,label,var,options):
            ttk.Label(parent,text=label,style='Section.TLabel').pack(anchor='w',pady=(8,5))
            box=ttk.Combobox(parent,textvariable=var,values=options,state='readonly');box.pack(fill='x');return box
        field(f,'Time between captures',display_interval,tuple(INTERVALS)).bind('<<ComboboxSelected>>',lambda e:self.interval.set(INTERVALS[display_interval.get()]))
        ttk.Label(f,text='The interval begins when the previous analysis finishes.',style='Muted.TLabel').pack(anchor='w',pady=5)
        field(f,'Capture area',self.scope,('Active window','Entire desktop'))
        ttk.Label(f,text='Entire desktop includes every monitor and visible background window.',style='Muted.TLabel',wraplength=560).pack(anchor='w',pady=5)
        ttk.Label(f,text='Excluded window titles',style='Section.TLabel').pack(anchor='w',pady=(16,5))
        ttk.Entry(f,textvariable=self.exclusions).pack(fill='x')
        ttk.Label(f,text='Separate words or phrases with semicolons. Matches are checked against the active window title. Pause capture to exclude all screen activity.',style='Muted.TLabel',wraplength=550).pack(anchor='w',pady=8)
        a=frames['Analysis']; mode=tk.StringVar(value=next(k for k,v in MODES.items() if v==self.model.get()))
        field(a,'Analysis mode',mode,tuple(MODES)).bind('<<ComboboxSelected>>',lambda e:self.model.set(MODES[mode.get()]))
        ttk.Label(a,text='Balanced uses the standard model. Lightweight uses less memory and may miss more detail. Each mode requires its model to be installed.',wraplength=550,style='Muted.TLabel').pack(anchor='w',pady=12)
        ttk.Button(a,text='Check analysis service',command=lambda:self.check_setup(win)).pack(anchor='w',pady=6)
        ttk.Label(a,text='Storage',style='Section.TLabel').pack(anchor='w',pady=(24,8))
        ttk.Label(a,text='Screenshots and summaries are stored on this device. ReCall keeps up to 100 activities from the past 7 days.',wraplength=550).pack(anchor='w')
        ttk.Button(a,text='Open storage folder',command=lambda:open_path(self.history.directory)).pack(anchor='w',pady=12)
        h=frames['Help']
        helptext=tk.Text(h,wrap='word',relief='flat',font=('Segoe UI',10),height=8,width=1,padx=12,pady=12)
        helptext.pack(side='left',fill='both',expand=True)
        helpbar=ttk.Scrollbar(h,command=helptext.yview);helpbar.pack(side='right',fill='y');helptext.configure(yscrollcommand=helpbar.set)
        helptext.insert('1.0','Analysis setup\n\nReCall uses Ollama to create summaries on your device. Install Ollama, then run Setup-AI.bat from the application folder once. The initial model download requires internet.\n\nLightweight mode\n\nTo install the optional model, run:\nollama pull qwen3-vl:2b-instruct\n\nAfter installation, choose Check analysis service in the Analysis tab.\n\nYour summaries\n\nAI summaries can contain errors. Use View screenshot to check the evidence and Review summary to make corrections. Corrections are included in recent context; they do not retrain the model.')
        helptext.configure(state='disabled')
        buttons=ttk.Frame(win,padding=20);buttons.grid(row=2,column=0,sticky='ew')
        ttk.Label(buttons,text='Capture stays paused until you start it again.',style='Muted.TLabel').pack(side='left')
        def done():
            try:self.save_settings()
            except OSError as e:messagebox.showerror('Unable to save settings',str(e),parent=win);return
            win.destroy();self.status.set('Settings saved · Capture paused')
        ttk.Button(buttons,text='Done',style='Primary.TButton',command=done).pack(side='right')
        win.protocol('WM_DELETE_WINDOW',done);self.theme()
    def save_settings(self):
        data={k:getattr(self,k).get() for k in ('model','interval','scope','exclusions')}
        data['dark_mode']=self.dark.get()
        temp=self.settings_file.with_suffix('.tmp');temp.write_text(json.dumps(data,indent=2),encoding='utf-8');temp.replace(self.settings_file)
    def organize(self):
        if not self.selected or not self.idle_required():return
        row=self.selected
        win=tk.Toplevel(self);win.title('ReCall · Organize task');win.geometry('500x240');win.transient(self);win.grab_set()
        f=ttk.Frame(win,padding=20);f.pack(fill='both',expand=True)
        ttk.Label(f,text='Move this activity to a task',style='Section.TLabel').pack(anchor='w',pady=8)
        group=tk.StringVar(value=row['group']);box=ttk.Combobox(f,textvariable=group,values=sorted({r['group'] for r in self.rows}));box.pack(fill='x')
        whole=tk.BooleanVar(value=False);ttk.Checkbutton(f,text='Rename the entire current task group',variable=whole).pack(anchor='w',pady=12)
        def save():
            name=group.get().strip()[:100]
            if not name:return
            ids=[r['id'] for r in self.rows if r['group']==row['group']] if whole.get() else [row['id']]
            for identifier in ids:self.history.update_meta(identifier,group=name)
            self.refresh();self.show(next(r for r in self.rows if r['id']==row['id']));win.destroy()
        ttk.Button(f,text='Save task',style='Primary.TButton',command=save).pack(anchor='e');self.theme()
    def correct(self):
        if not self.selected or not self.idle_required():return
        row=self.selected;win=tk.Toplevel(self);win.title('ReCall · Review summary');win.geometry('660x660');win.minsize(560,580);win.transient(self);win.grab_set()
        win.grid_rowconfigure(0,weight=1);win.grid_columnconfigure(0,weight=1)
        f=ttk.Frame(win,padding=20);f.grid(row=0,column=0,sticky='nsew');f.grid_columnconfigure(0,weight=1)
        ttk.Label(f,text='Review this activity',style='Title.TLabel').grid(row=0,column=0,sticky='w')
        feedback=tk.StringVar(value=row['meta'].get('feedback','Not reviewed'))
        ttk.Combobox(f,textvariable=feedback,values=('Not reviewed','Correct','Partly correct','Incorrect'),state='readonly').grid(row=1,column=0,sticky='ew',pady=12)
        fields={}
        for i,(key,label) in enumerate([('current_stage','Where you left off'),('previous_activity','Previously'),('next_steps','Suggested next steps · one per line'),('summary','Activity summary')]):
            ttk.Label(f,text=label).grid(row=2+i*2,column=0,sticky='w',pady=(6,3))
            text=tk.Text(f,height=3,wrap='word',font=('Segoe UI',10),relief='flat',padx=8,pady=6)
            text.grid(row=3+i*2,column=0,sticky='nsew');f.grid_rowconfigure(3+i*2,weight=1)
            value=row['analysis'].get(key,'');text.insert('1.0','\n'.join(value) if isinstance(value,list) else value);fields[key]=text
        bar=ttk.Frame(win,padding=20);bar.grid(row=1,column=0,sticky='ew')
        def save():
            correction=dict(row['meta'].get('correction',{}))
            for key,widget in fields.items():
                value=widget.get('1.0','end').strip();value=[x.strip() for x in value.splitlines() if x.strip()] if key=='next_steps' else value
                if value!=row['analysis'].get(key,''):correction[key]=value
            if not fields['current_stage'].get('1.0','end').strip():messagebox.showinfo('Add a summary','Where you left off cannot be empty.',parent=win);return
            self.history.update_meta(row['id'],feedback=feedback.get(),correction=correction)
            self.refresh();self.show(next(r for r in self.rows if r['id']==row['id']));win.destroy()
        ttk.Button(bar,text='Cancel',command=win.destroy).pack(side='left')
        ttk.Button(bar,text='Save review',style='Primary.TButton',command=save).pack(side='right');self.theme()
    def evidence_allowed(self):
        return not (self.study.active and self.study_condition=='Without ReCall')
    def preview(self):
        if self.selected and self.evidence_allowed():self.evidence([self.selected])
    def compare(self):
        if not self.selected or not self.evidence_allowed():return
        current=self.selected;previous_id=current['original_analysis'].get('_previous_capture_id')
        previous=next((r for r in self.rows if r['id']==previous_id),None)
        if previous_id is None:
            previous=next((r for r in self.rows if r['created']<current['created']),None)
        if previous is None:
            messagebox.showinfo('No earlier capture','The earlier capture is unavailable or has been removed from history.',parent=self);return
        self.evidence([previous,current])
    def evidence(self,rows):
        win=tk.Toplevel(self);win.title('ReCall · Compare captures' if len(rows)==2 else 'ReCall · Screenshot')
        win.geometry('1050x740');win.minsize(740,520)
        win.grid_rowconfigure(1,weight=1)
        ttk.Label(win,text='Drag on the selected image to highlight an area. Highlights are your annotations.',style='Muted.TLabel').grid(row=0,column=0,columnspan=len(rows),sticky='w',padx=16,pady=12)
        annotations=list(rows[-1]['meta'].get('highlights',[]));images=[];canvases=[];sizes=[]
        for index,row in enumerate(rows):
            win.grid_columnconfigure(index,weight=1)
            frame=ttk.Frame(win,padding=12);frame.grid(row=1,column=index,sticky='nsew');frame.grid_rowconfigure(1,weight=1);frame.grid_columnconfigure(0,weight=1)
            label=('Earlier' if index==0 and len(rows)==2 else 'Selected')+' · '+row['time_label']
            ttk.Label(frame,text=label,style='Section.TLabel').grid(row=0,column=0,sticky='w',pady=(0,8))
            canvas=tk.Canvas(frame,highlightthickness=0,width=1,height=1);canvas.grid(row=1,column=0,sticky='nsew');canvases.append(canvas)
            try:original=tk.PhotoImage(file=row['image'])
            except tk.TclError:original=None
            images.append(original);sizes.append((1,1))
            ttk.Button(frame,text='Open original image',command=lambda p=row['image']:open_path(p)).grid(row=2,column=0,sticky='w',pady=8)
        refs={}
        def redraw(index,event=None):
            canvas=canvases[index];canvas.delete('all');original=images[index]
            if original is None:
                canvas.create_text(16,20,text='This screenshot is no longer available.',anchor='nw',fill=self.palette['ink']);return
            ratio=max(1,math.ceil(original.width()/max(100,canvas.winfo_width()-12)),math.ceil(original.height()/max(100,canvas.winfo_height()-12)))
            photo=original.subsample(ratio,ratio);refs[index]=photo;sizes[index]=(photo.width(),photo.height());canvas.create_image(0,0,image=photo,anchor='nw')
            marks=annotations if index==len(rows)-1 else rows[index]['meta'].get('highlights',[])
            for x1,y1,x2,y2 in marks:canvas.create_rectangle(x1*photo.width(),y1*photo.height(),x2*photo.width(),y2*photo.height(),outline='#FFB74D',width=3)
        for index,canvas in enumerate(canvases):canvas.bind('<Configure>',lambda e,i=index:redraw(i))
        last=len(rows)-1;canvas=canvases[last];anchor=[None]
        def down(e):
            w,h=sizes[last]
            if images[last] is not None and 0<=e.x<w and 0<=e.y<h:anchor[0]=(e.x/w,e.y/h)
        def up(e):
            if anchor[0] is None:return
            w,h=sizes[last];x,y=anchor[0];anchor[0]=None;x2=max(0,min(1,e.x/w));y2=max(0,min(1,e.y/h))
            if abs(x-x2)*w>5 and abs(y-y2)*h>5:annotations.append([min(x,x2),min(y,y2),max(x,x2),max(y,y2)])
            redraw(last)
        canvas.bind('<ButtonPress-1>',down);canvas.bind('<ButtonRelease-1>',up)
        bottom=ttk.Frame(win,padding=16);bottom.grid(row=2,column=0,columnspan=len(rows),sticky='ew')
        def undo():
            if annotations:annotations.pop();redraw(last)
        def save():
            try:self.history.update_meta(rows[-1]['id'],highlights=annotations)
            except ValueError as e:messagebox.showinfo('Activity unavailable',str(e),parent=win);return
            self.refresh()
            if self.selected:self.show(next((r for r in self.rows if r['id']==self.selected['id']),self.selected))
            self.status.set('Screenshot highlights saved');win.destroy()
        ttk.Button(bottom,text='Undo highlight',command=undo).pack(side='left')
        ttk.Button(bottom,text='Close',command=win.destroy).pack(side='right')
        ttk.Button(bottom,text='Save highlights',style='Primary.TButton',command=save).pack(side='right',padx=8)
        self.theme()
    def study_dialog(self):
        existing=getattr(self,'study_window',None)
        if existing is not None and existing.winfo_exists():existing.lift();return
        if self.busy:
            messagebox.showinfo('Analysis in progress','Wait for the current analysis to finish before opening Study.',parent=self);return
        self.pause()
        win=tk.Toplevel(self);win.title('ReCall · Study');win.geometry('600x600');win.minsize(560,560);win.transient(self)
        self.study_window=win
        f=ttk.Frame(win,padding=20);f.pack(fill='both',expand=True)
        ttk.Label(f,text='Return-to-task study',style='Title.TLabel').pack(anchor='w')
        ttk.Label(f,text='Measure perceived readiness and observed task resumption separately.',style='Muted.TLabel',wraplength=540).pack(anchor='w',pady=10)
        participant=tk.StringVar(value='');task=tk.StringVar(value='');condition=tk.StringVar(value='ReCall')
        if not self.study.active:
            for label,var in [('Participant code',participant),('Task label',task)]:
                ttk.Label(f,text=label).pack(anchor='w',pady=(8,3));ttk.Entry(f,textvariable=var).pack(fill='x')
            ttk.Label(f,text='Condition').pack(anchor='w',pady=(10,3))
            ttk.Combobox(f,textvariable=condition,values=('ReCall','Without ReCall'),state='readonly').pack(fill='x')
            ttk.Label(f,text='Begin when the participant returns from the interruption. For a ReCall trial, select the relevant activity first.',style='Muted.TLabel',wraplength=540).pack(anchor='w',pady=14)
            def begin():
                if condition.get()=='ReCall' and not self.selected:
                    messagebox.showinfo('Select an activity','Choose an activity before starting a ReCall trial.',parent=win);return
                try:
                    if not participant.get().strip() or not task.get().strip():raise ValueError('Enter a participant code and task label.')
                    if condition.get()=='Without ReCall':
                        for name in self.views:self.set_text(name,[('Study in progress','Continue in your normal workspace. Activity summaries are hidden for this condition.')])
                        self.full_heading='Return-to-task study';self.resize_content();self.meta.set('Without ReCall · Activity history is hidden during this trial')
                    else:self.show(self.selected);self.tabs.select(0)
                    for child in self.winfo_children():
                        if isinstance(child,tk.Toplevel) and child is not win:child.destroy()
                    self.update_idletasks()
                    self.study.begin(participant.get(),task.get(),condition.get(),self.selected['id'] if self.selected else '')
                    self.study_condition=condition.get();self.refresh();self.ready_label.set('Return trial in progress');self.status.set('Study running · Capture paused');win.destroy()
                except ValueError as e:messagebox.showinfo('Complete study details',str(e),parent=win)
            ttk.Button(f,text='Begin return trial',style='Primary.TButton',command=begin).pack(anchor='w')
        else:
            ttk.Label(f,text='Trial in progress · '+self.study_condition,style='Section.TLabel').pack(anchor='w',pady=10)
            ttk.Button(f,text='Ready to continue',command=self.ready).pack(anchor='w',pady=6)
            def observed():
                seconds=self.study.mark('first_correct_seconds');self.status.set(f'First correct action recorded at {seconds:.1f}s')
            ttk.Button(f,text='Observer: mark first correct action',command=observed).pack(anchor='w',pady=6)
            ttk.Label(f,text='Only mark a correct action when it is observed. Readiness is self-reported and does not measure correctness.',style='Muted.TLabel',wraplength=540).pack(anchor='w',pady=10)
            errors=tk.StringVar(value='');rating=tk.StringVar(value='Not rated')
            ttk.Label(f,text='Observed errors · leave blank if not measured').pack(anchor='w');ttk.Entry(f,textvariable=errors).pack(fill='x',pady=5)
            ttk.Label(f,text='Usefulness · 1 = not useful, 5 = very useful').pack(anchor='w',pady=(8,3))
            ttk.Combobox(f,textvariable=rating,values=('Not rated','1','2','3','4','5'),state='readonly').pack(fill='x')
            def finish(aborted=False):
                try:
                    count=int(errors.get()) if not aborted and errors.get().strip() else None
                    self.study.finish(count,int(rating.get()) if not aborted and rating.get()!='Not rated' else None,aborted)
                except ValueError as e:messagebox.showinfo('Check study results',str(e),parent=win);return
                self.study_condition=None;win.destroy();self.refresh();self.latest();self.status.set('Study trial saved · Capture paused')
            ttk.Button(f,text='Finish trial',style='Primary.TButton',command=finish).pack(anchor='w',pady=12)
            ttk.Button(f,text='Abort trial',command=lambda:finish(True)).pack(anchor='w')
        def export():
            path=filedialog.asksaveasfilename(parent=win,initialfile='ReCall-study.csv',defaultextension='.csv',filetypes=[('CSV','*.csv')])
            if path:
                try:self.study.export(path);self.status.set('Study results exported')
                except OSError as e:messagebox.showerror('Unable to export',str(e),parent=win)
        ttk.Button(f,text='Export study results',command=export).pack(side='bottom',anchor='w',pady=10);self.theme()
    def delete(self):
        if not self.selected or not self.idle_required():return
        if messagebox.askyesno('Delete activity','Delete this activity and its screenshot? This cannot be undone.',parent=self):
            self.history.remove([self.selected['id']]);self.refresh();self.latest()
    def clear_history(self):
        if not self.idle_required():return
        if messagebox.askyesno('Clear activity history','Delete all activity summaries and screenshots? Study results and manual notes will be kept.',parent=self):
            self.pause();self.history.remove([r['id'] for r in self.history.recent(100000)]);self.refresh();self.welcome()
    def close(self):
        if self.study.active and not messagebox.askyesno('Study in progress','Exit ReCall and mark the current trial as aborted?',parent=self):return
        try:self.save_settings()
        except OSError as e:messagebox.showerror('Unable to save settings',str(e),parent=self);return
        self.study.close();super().close()

if __name__=='__main__':
    enable_dpi_awareness()
    app=ReCall();app.mainloop()
