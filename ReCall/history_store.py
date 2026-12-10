"""Durable offline capture history, separate from legacy manual snapshots."""
import json
from pathlib import Path
import sqlite3
import time

class History:
    def __init__(self, directory):
        self.directory = Path(directory)
        self.directory.mkdir(parents=True,exist_ok=True)
        self.images = self.directory/'screenshots'; self.images.mkdir(exist_ok=True)
        self.db = sqlite3.connect(self.directory/'history.sqlite3')
        self.db.row_factory = sqlite3.Row
        self.db.execute('PRAGMA journal_mode=WAL')
        self.db.execute('CREATE TABLE IF NOT EXISTS captures (id TEXT PRIMARY KEY, created REAL NOT NULL, window TEXT NOT NULL, scope TEXT NOT NULL, image TEXT NOT NULL, digest TEXT NOT NULL, model TEXT NOT NULL, analysis TEXT NOT NULL)')
        columns = {r[1] for r in self.db.execute('PRAGMA table_info(captures)')}
        if 'meta' not in columns:
            self.db.execute("ALTER TABLE captures ADD COLUMN meta TEXT NOT NULL DEFAULT '{}'")
        self.db.commit()
    def add(self, item):
        with self.db:
            self.db.execute('INSERT INTO captures (id,created,window,scope,image,digest,model,analysis) VALUES (?,?,?,?,?,?,?,?)', (item['id'],item['created'],item['window'],item['scope'],item['image'],item['digest'],item['model'],json.dumps(item['analysis'],ensure_ascii=False)))
    def recent(self, limit=100):
        rows = self.db.execute('SELECT * FROM captures ORDER BY created DESC LIMIT ?', (limit,)).fetchall()
        result=[]
        for row in rows:
            r=dict(row); r['analysis']=json.loads(r['analysis'])
            r['original_analysis']=dict(r['analysis'])
            r['meta']=json.loads(r['meta'])
            r['analysis'].update(r['meta'].get('correction', {}))
            r['group']=r['meta'].get('group') or r['analysis'].get('task_group') or 'Ungrouped'
            r['corrected']=bool(r['meta'].get('correction'))
            r['time_label']=time.strftime('%Y-%m-%d %H:%M:%S',time.localtime(r['created']))
            result.append(r)
        return result
    def remove(self, ids):
        for identifier in ids:
            row=self.db.execute('SELECT image FROM captures WHERE id=?',(identifier,)).fetchone()
            if row:
                path=Path(row['image'])
                if path.resolve().parent == self.images.resolve(): path.unlink(missing_ok=True)
                with self.db: self.db.execute('DELETE FROM captures WHERE id=?',(identifier,))
    def prune(self, keep=100, days=7):
        rows=self.recent(100000)
        cutoff=time.time()-days*86400
        self.remove([r['id'] for i,r in enumerate(rows) if i>=keep or r['created']<cutoff])
        # Remove incomplete captures left by a crash, never legacy task attachments.
        known={Path(r['image']).name for r in self.recent(100000)}
        for p in self.images.glob('*.png'):
            if p.name not in known: p.unlink(missing_ok=True)
    def update_meta(self, identifier, **changes):
        row = self.db.execute('SELECT meta FROM captures WHERE id=?', (identifier,)).fetchone()
        if row is None: raise ValueError('This activity is no longer available.')
        meta = json.loads(row['meta']); meta.update(changes)
        with self.db:
            self.db.execute('UPDATE captures SET meta=? WHERE id=?', (json.dumps(meta,ensure_ascii=False),identifier))
    def close(self): self.db.close()
