"""ReCall: local, native desktop context preservation prototype."""
import csv
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import time
import tkinter as tk
from tkinter import ttk, filedialog, messagebox
import uuid
import tempfile
from window_capture import WindowsCapture, enable_dpi_awareness

BG = '#f4f6fa'
INK = '#18243a'
BLUE = '#345de3'
DATA = Path(os.environ.get('LOCALAPPDATA', str(Path.home()))) / 'ReCall'

class Store:
    def __init__(self, directory=DATA):
        self.directory = Path(directory)
        self.directory.mkdir(parents=True, exist_ok=True)
        self.path = self.directory / 'tasks.json'
        self.tasks = json.loads(self.path.read_text(encoding='utf-8')) if self.path.exists() else []
        if not isinstance(self.tasks, list):
            raise ValueError('Task data must be a list')
    def save(self):
        temp = self.path.with_suffix('.tmp')
        temp.write_text(json.dumps(self.tasks, indent=2, ensure_ascii=False), encoding='utf-8')
        temp.replace(self.path)
    def event(self, task, event, seconds=''):
        p = self.directory / 'events.csv'
        new = not p.exists()
        with p.open('a', newline='', encoding='utf-8') as f:
            w = csv.writer(f)
            if new: w.writerow(['timestamp_utc', 'task_id', 'event', 'seconds'])
            w.writerow([time.strftime('%Y-%m-%dT%H:%M:%SZ', time.gmtime()), task['id'], event, seconds])
    def snapshot(self, title, goal, next_step, confusion, attachment='', task=None):
        if not title.strip() or not next_step.strip():
            raise ValueError('Add a task title and a next step.')
        copied = task.get('attachment', '') if task else ''
        if attachment and attachment != copied:
            source = Path(attachment)
            folder = self.directory / 'attachments'
            folder.mkdir(exist_ok=True)
            target = folder / (uuid.uuid4().hex + source.suffix)
            shutil.copy2(source, target)
            copied = str(target)
        if task is None:
            task = {'id': uuid.uuid4().hex}
            self.tasks.insert(0, task)
        task.update(title=title.strip(), goal=goal.strip(), next_step=next_step.strip(), confusion=confusion.strip(), attachment=copied, status='Paused', updated=time.time())
        self.save()
        return task

def open_file(path):
    if sys.platform == 'win32': os.startfile(path)
    elif sys.platform == 'darwin': subprocess.Popen(['open', path])
    else: subprocess.Popen(['xdg-open', path])

class App(tk.Tk):
    def __init__(self, store=None):
        super().__init__()
        self.title('ReCall — Pick up where you left off')
        self.geometry('1100x780')
        self.minsize(950, 720)
        self.configure(bg=BG)
        self.store = store or Store()
        self.selected = None
        self.dirty = False
        self.loading = False
        self.resume_start = None
        self.attachment = ''
        self.capture_temp = tempfile.TemporaryDirectory(prefix='ReCall-capture-')
        self.capture_pending = False
        style = ttk.Style(self)
        style.theme_use('clam')
        style.configure('TFrame', background=BG)
        style.configure('TLabel', background=BG, foreground=INK, font=('Segoe UI', 11))
        style.configure('TButton', font=('Segoe UI', 10), padding=(12, 9))
        style.configure('Primary.TButton', background=BLUE, foreground='white')
        style.map('Primary.TButton', background=[('active', '#2448bf')])
        style.configure('TEntry', padding=8, font=('Segoe UI', 11))
        style.configure('Treeview', rowheight=38, font=('Segoe UI', 11), background='white', fieldbackground='white')
        style.configure('Treeview.Heading', font=('Segoe UI', 10, 'bold'))
        header = ttk.Frame(self, padding=(28, 20))
        header.pack(fill='x')
        ttk.Label(header, text='ReCall', font=('Segoe UI', 27, 'bold')).pack(side='left')
        ttk.Label(header, text='A small pause. A clearer return.', foreground='#64748b').pack(side='left', padx=22)
        ttk.Button(header, text='Export study log', command=self.export).pack(side='right')
        body = ttk.Frame(self, padding=(28, 0, 28, 12))
        body.pack(fill='both', expand=True)
        left = ttk.Frame(body, width=290)
        left.pack(side='left', fill='y', padx=(0, 26))
        left.pack_propagate(False)
        ttk.Label(left, text='YOUR TASKS', font=('Segoe UI', 10, 'bold'), foreground='#64748b').pack(anchor='w', pady=(0, 12))
        ttk.Button(left, text='+  New snapshot', style='Primary.TButton', command=self.new).pack(fill='x')
        self.search = tk.StringVar()
        ttk.Entry(left, textvariable=self.search).pack(fill='x', pady=12)
        ttk.Label(left, text='Search by title or context', foreground='#64748b', font=('Segoe UI', 9)).pack(anchor='w')
        self.search.trace_add('write', lambda *_: self.refresh())
        self.filter = tk.StringVar(value='All tasks')
        combo = ttk.Combobox(left, textvariable=self.filter, values=['All tasks', 'Paused', 'Active', 'Completed'], state='readonly')
        combo.pack(fill='x', pady=12)
        combo.bind('<<ComboboxSelected>>', lambda e: self.refresh())
        self.list = ttk.Treeview(left, columns=('status',), show='tree headings', selectmode='browse')
        self.list.heading('#0', text='Task'); self.list.column('#0', width=190)
        self.list.heading('status', text='State'); self.list.column('status', width=85)
        self.list.pack(fill='both', expand=True)
        self.list.bind('<<TreeviewSelect>>', self.select)
        ttk.Button(left, text='Load example task', command=self.example).pack(fill='x', pady=(12, 4))
        self.panel = ttk.Frame(body)
        self.panel.pack(side='left', fill='both', expand=True)
        self.status = tk.StringVar(value='Ready • Saved on this device')
        ttk.Label(self, textvariable=self.status, foreground='#64748b', padding=(28, 8)).pack(fill='x')
        self.bind('<Control-n>', lambda e: self.new())
        self.bind('<Control-s>', lambda e: self.save())
        self.protocol('WM_DELETE_WINDOW', self.close)
        self.refresh(); self.editor()
    def clear(self):
        for w in self.panel.winfo_children(): w.destroy()
    def allow_leave(self):
        if self.dirty:
            return messagebox.askyesno('Unsaved snapshot', 'Discard the unsaved changes?', parent=self)
        return True
    def new(self):
        if not self.allow_leave(): return
        self.selected = None; self.dirty = False; self.editor()
    def refresh(self):
        for i in self.list.get_children(): self.list.delete(i)
        q = self.search.get().lower()
        for t in self.store.tasks:
            if self.filter.get() != 'All tasks' and t['status'] != self.filter.get(): continue
            if q not in ' '.join(t.get(k, '') for k in ('title','goal','next_step','confusion')).lower(): continue
            self.list.insert('', 'end', iid=t['id'], text=t['title'], values=(t['status'],))
    def select(self, event=None):
        ids = self.list.selection()
        if not ids or (self.selected and self.selected['id'] == ids[0]): return
        if not self.allow_leave(): return
        self.selected = next(t for t in self.store.tasks if t['id'] == ids[0])
        self.dirty = False
        self.review()
    def modified(self, event):
        widget = event.widget
        if widget.edit_modified():
            if not self.loading: self.dirty = True
            widget.edit_modified(False)
    def editor(self):
        self.clear(); self.loading = True
        t = self.selected or {}
        self.edit_start = time.monotonic()
        ttk.Label(self.panel, text='Leave yourself a way back', font=('Segoe UI', 23, 'bold')).pack(anchor='w')
        ttk.Label(self.panel, text='Capture just enough to make your next step obvious.', foreground='#64748b').pack(anchor='w', pady=(5, 16))
        ttk.Label(self.panel, text='Task name *').pack(anchor='w')
        self.title_var = tk.StringVar(value=t.get('title',''))
        entry = ttk.Entry(self.panel, textvariable=self.title_var)
        entry.pack(fill='x', pady=(5, 10))
        self.title_var.trace_add('write', lambda *_: setattr(self, 'dirty', True))
        self.fields = {}
        for key, label, hint in [('goal','What are you working on?','Current goal and where you stopped'), ('next_step','What will you do next? *','One concrete action for your return'), ('confusion','What is still unclear?','Optional question, blocker, or useful clue')]:
            ttk.Label(self.panel, text=label, font=('Segoe UI', 11, 'bold')).pack(anchor='w')
            text = tk.Text(self.panel, height=3, wrap='word', font=('Segoe UI', 11), bg='white', fg=INK, relief='solid', bd=1, padx=10, pady=7, undo=True)
            text.pack(fill='x', pady=(5, 3)); text.insert('1.0', t.get(key,'')); text.edit_modified(False)
            text.bind('<<Modified>>', self.modified)
            self.fields[key] = text
            ttk.Label(self.panel, text=hint, font=('Segoe UI', 9), foreground='#64748b').pack(anchor='w', pady=(0, 9))
        self.attachment = t.get('attachment','')
        self.attachment_label = tk.StringVar(value=Path(self.attachment).name if self.attachment else 'No screenshot attached')
        attach = ttk.Frame(self.panel); attach.pack(fill='x', pady=(0, 10))
        ttk.Button(attach, text='Take screenshot…', command=self.take_screenshot).pack(side='left')
        ttk.Label(attach, textvariable=self.attachment_label, font=('Segoe UI', 9), wraplength=350).pack(side='left', padx=10)
        ttk.Button(self.panel, text='Save snapshot & pause', style='Primary.TButton', command=self.save).pack(anchor='w')
        self.loading = False; self.dirty = False; entry.focus_set()
    def take_screenshot(self):
        if self.capture_pending: return
        try: backend = WindowsCapture()
        except OSError as e:
            messagebox.showerror('Screenshot unavailable', str(e), parent=self); return
        picker = tk.Toplevel(self)
        picker.title('Choose a window to capture')
        picker.geometry('660x430')
        picker.transient(self); picker.grab_set()
        frame = ttk.Frame(picker, padding=18); frame.pack(fill='both', expand=True)
        ttk.Label(frame, text='Which window are you working in?', font=('Segoe UI', 16, 'bold')).pack(anchor='w')
        ttk.Label(frame, text='ReCall will hide briefly and capture the visible part of that window.', wraplength=610).pack(anchor='w', pady=10)
        listing = ttk.Treeview(frame, columns=('title',), show='headings', selectmode='browse')
        listing.heading('title', text='Open window'); listing.column('title', width=560)
        listing.pack(fill='both', expand=True)
        handles = {}
        def refresh():
            listing.delete(*listing.get_children()); handles.clear()
            try:
                for index, (handle, title) in enumerate(backend.windows()):
                    key = str(index); handles[key] = (handle, title)
                    listing.insert('', 'end', iid=key, values=(title,))
                if handles: listing.selection_set('0')
                else: self.status.set('No other windows found. Open your task window and refresh.')
            except OSError as e: messagebox.showerror('Window list unavailable', str(e), parent=picker)
        def capture():
            ids = listing.selection()
            if not ids: return
            hwnd, title = handles[ids[0]]
            picker.grab_release(); picker.destroy()
            self.capture_pending = True
            self.withdraw()
            try: backend.activate(hwnd)
            except OSError as e:
                self.capture_pending = False; self.deiconify()
                messagebox.showerror('Screenshot failed', str(e), parent=self); return
            def finish():
                error = None
                try:
                    path = Path(self.capture_temp.name) / (uuid.uuid4().hex + '.png')
                    backend.capture(hwnd, path)
                    self.attachment = str(path)
                    self.attachment_label.set('Captured: ' + title[:40])
                    self.dirty = True
                    self.status.set('Screenshot attached • Save the snapshot to keep it')
                except (OSError, ValueError) as e: error = str(e)
                finally:
                    self.capture_pending = False; self.deiconify(); self.lift()
                if error: messagebox.showerror('Screenshot failed', error, parent=self)
            self.after(800, finish)
        buttons = ttk.Frame(frame); buttons.pack(fill='x', pady=(14, 0))
        ttk.Button(buttons, text='Refresh windows', command=refresh).pack(side='left')
        ttk.Button(buttons, text='Cancel', command=picker.destroy).pack(side='right')
        ttk.Button(buttons, text='Capture selected window', style='Primary.TButton', command=capture).pack(side='right', padx=8)
        listing.bind('<Double-1>', lambda e: capture())
        picker.bind('<Escape>', lambda e: picker.destroy())
        refresh()
    def save(self):
        if not hasattr(self, 'fields') or not self.fields: return
        try:
            values = {k:w.get('1.0','end').strip() for k,w in self.fields.items()}
            task = self.store.snapshot(self.title_var.get(), **values, attachment=self.attachment, task=self.selected)
            self.selected = task
            self.store.event(task, 'snapshot_saved', round(time.monotonic()-self.edit_start, 3))
        except (ValueError, OSError) as e:
            messagebox.showerror('Could not save', str(e)); return
        self.dirty = False; self.refresh(); self.review()
        self.status.set('Snapshot saved • Your context is ready for your return')
    def review(self):
        self.clear(); self.fields = {}
        t = self.selected
        self.resume_start = time.monotonic()
        self.store.event(t, 'context_opened')
        ttk.Label(self.panel, text='Pick up where you left off', font=('Segoe UI', 23, 'bold')).pack(anchor='w')
        ttk.Label(self.panel, text=t['title'], font=('Segoe UI', 15, 'bold'), wraplength=630).pack(anchor='w', pady=(10, 4))
        stamp = time.strftime('%b %d, %I:%M %p', time.localtime(t['updated']))
        ttk.Label(self.panel, text=f"{t['status']}  •  Last snapshot {stamp}", foreground='#64748b').pack(anchor='w', pady=(0, 20))
        for key, label in [('goal','WHERE YOU STOPPED'),('next_step','YOUR NEXT STEP'),('confusion','OPEN QUESTIONS')]:
            card = tk.Frame(self.panel, bg='white', padx=18, pady=15)
            card.pack(fill='x', pady=(0, 12))
            tk.Label(card, text=label, bg='white', fg=BLUE, font=('Segoe UI', 10, 'bold')).pack(anchor='w')
            tk.Label(card, text=t.get(key) or 'Nothing recorded.', bg='white', fg=INK, justify='left', anchor='w', wraplength=590, font=('Segoe UI', 12)).pack(fill='x', pady=(8, 0))
        if t.get('attachment'):
            ttk.Button(self.panel, text='Open attached screenshot', command=lambda: self.open_attachment(t)).pack(anchor='w', pady=(0, 10))
        actions = ttk.Frame(self.panel); actions.pack(fill='x', pady=6)
        ttk.Button(actions, text='I’m ready — resume task', style='Primary.TButton', command=self.resume).pack(side='left')
        ttk.Button(actions, text='Update / pause again', command=self.editor).pack(side='left', padx=10)
        bottom = ttk.Frame(self.panel); bottom.pack(fill='x', pady=16)
        ttk.Button(bottom, text='Mark completed', command=self.complete).pack(side='left')
        ttk.Button(bottom, text='Delete task', command=self.delete).pack(side='right')
        ttk.Label(self.panel, text='ReCall restores your notes. Switch back to your work when you’re ready.', foreground='#64748b', wraplength=620).pack(anchor='w', pady=8)
    def open_attachment(self, t):
        try:
            if not Path(t['attachment']).exists(): raise OSError('The attachment is no longer available.')
            open_file(t['attachment'])
        except OSError as e: messagebox.showerror('Attachment unavailable', str(e))
    def resume(self):
        t = self.selected
        if t['status'] == 'Active': self.status.set('Task is already active'); return
        self.store.event(t, 'ready_to_resume', round(time.monotonic()-self.resume_start, 3))
        t['status'] = 'Active'; self.store.save(); self.refresh(); self.review()
        self.status.set('Task active • Switch back to your work. Update your snapshot at the next interruption.')
    def complete(self):
        t = self.selected
        if t['status'] == 'Completed': return
        t['status'] = 'Completed'; self.store.save(); self.store.event(t, 'completed'); self.refresh(); self.review()
    def delete(self):
        if not messagebox.askyesno('Delete task', 'Delete this task and its saved context?'): return
        t = self.selected
        self.store.tasks.remove(t); self.store.save(); self.store.event(t, 'deleted')
        if t.get('attachment'): Path(t['attachment']).unlink(missing_ok=True)
        self.selected = None; self.refresh(); self.editor()
    def example(self):
        if not self.allow_leave(): return
        self.selected = self.store.snapshot('Example: CSE 518 literature review', 'Comparing two papers about interruptions. Finished notes on the first paper.', 'Read the second paper’s evaluation section and note how resumption time was measured.', 'Does their timer include reading the context notes?')
        self.dirty = False; self.refresh(); self.review()
    def export(self):
        source = self.store.directory / 'events.csv'
        if not source.exists(): messagebox.showinfo('Study log', 'Create or resume a snapshot first.'); return
        path = filedialog.asksaveasfilename(defaultextension='.csv', initialfile='ReCall-study-log.csv', filetypes=[('CSV', '*.csv')])
        if path:
            try:
                if Path(path).resolve() != source.resolve(): shutil.copy2(source, path)
                self.status.set('Study log exported')
            except OSError as e: messagebox.showerror('Export failed', str(e))
    def close(self):
        if self.capture_pending: return
        if self.allow_leave():
            self.capture_temp.cleanup()
            self.destroy()

if __name__ == '__main__':
    try:
        enable_dpi_awareness()
        app = App(); app.mainloop()
    except Exception as exc:
        messagebox.showerror('ReCall could not start', f'{exc}\n\nYour data is stored at {DATA}.')
        raise
