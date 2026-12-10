"""Explicit return trials; readiness and observed performance are separate."""
import csv
import sqlite3
import time
import uuid

FIELDS=('trial_id','participant','task','condition','capture_id','started_at','ready_seconds','first_correct_seconds','errors','usefulness','status')
class Study:
    def __init__(self,directory):
        self.db=sqlite3.connect(directory/'study.sqlite3')
        self.db.execute('CREATE TABLE IF NOT EXISTS trials (trial_id TEXT PRIMARY KEY,participant TEXT,task TEXT,condition TEXT,capture_id TEXT,started_at REAL,ready_seconds REAL,first_correct_seconds REAL,errors INTEGER,usefulness INTEGER,status TEXT)')
        with self.db: self.db.execute("UPDATE trials SET status='interrupted' WHERE status='active'")
        self.active=None; self.clock=None
    def begin(self,participant,task,condition,capture_id='',clock=time.monotonic):
        if self.active: raise ValueError('Finish the current trial first.')
        if not participant.strip() or not task.strip(): raise ValueError('Enter a participant code and task label.')
        if condition not in ('ReCall','Without ReCall'): raise ValueError('Choose a study condition.')
        identifier=uuid.uuid4().hex
        with self.db:
            self.db.execute('INSERT INTO trials VALUES (?,?,?,?,?,?,NULL,NULL,NULL,NULL,?)',(identifier,participant.strip(),task.strip(),condition,capture_id,time.time(),'active'))
        self.active=identifier; self.clock=clock; self.start=clock()
        return identifier
    def mark(self,kind):
        if not self.active: raise ValueError('Start a return trial first.')
        if kind not in ('ready_seconds','first_correct_seconds'): raise ValueError('Unknown event.')
        seconds=round(self.clock()-self.start,3)
        with self.db: self.db.execute(f'UPDATE trials SET {kind}=? WHERE trial_id=? AND {kind} IS NULL',(seconds,self.active))
        return self.db.execute(f'SELECT {kind} FROM trials WHERE trial_id=?',(self.active,)).fetchone()[0]
    def finish(self,errors=None,usefulness=None,aborted=False):
        if not self.active: return
        if errors is not None and (type(errors) is not int or errors<0): raise ValueError('Errors must be a nonnegative whole number.')
        if usefulness is not None and (type(usefulness) is not int or usefulness not in range(1,6)): raise ValueError('Choose a rating from 1 to 5.')
        with self.db: self.db.execute('UPDATE trials SET errors=?,usefulness=?,status=? WHERE trial_id=?',(errors,usefulness,'aborted' if aborted else 'completed',self.active))
        self.active=None
    def export(self,path):
        with open(path,'w',newline='',encoding='utf-8-sig') as f:
            writer=csv.writer(f); writer.writerow(FIELDS)
            for row in self.db.execute('SELECT * FROM trials ORDER BY started_at'):
                # Protect user-supplied labels when CSV is opened in a spreadsheet.
                writer.writerow(["'"+v if isinstance(v,str) and v.startswith(('=','+','-','@')) else v for v in row])
    def close(self):
        if self.active: self.finish(aborted=True)
        self.db.close()
