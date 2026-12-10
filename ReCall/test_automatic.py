import base64
import copy
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import os
from pathlib import Path
import queue
import tempfile
import threading
import time
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from history_store import History
from local_brain import LocalBrain, BrainError, Cancelled, MODEL, validate_analysis
from recall_ai import ReCall
from window_capture import write_png

VALID={'title':'Parser work','observations':['An editor and a failed test are visible.'],'current_stage':'Likely debugging a parser.','previous_activity':'A previous editor view was shown.','next_steps':['Inspect the failing assertion.'],'uncertainties':['The intended final behavior is not visible.'],'confidence':'medium'}

class ValidationTests(unittest.TestCase):
    def test_first_capture_accepts_empty_previous_activity(self):
        for previous in ('',None,42):
            data=copy.deepcopy(VALID);data['previous_activity']=previous
            self.assertIn('No earlier capture',validate_analysis(data,False)['previous_activity'])
    def test_unknown_previous_activity_does_not_discard_current_capture(self):
        data=copy.deepcopy(VALID);data.pop('previous_activity')
        result=validate_analysis(data,True)
        self.assertEqual(result['current_stage'],VALID['current_stage'])
        self.assertIn('could not be determined',result['previous_activity'])
    def test_first_capture_cannot_invent_history(self):
        result=validate_analysis(VALID,False)
        self.assertIn('No earlier capture',result['previous_activity'])
    def test_no_observations_removes_suggestions(self):
        value=copy.deepcopy(VALID); value['observations']=[]
        result=validate_analysis(value,True)
        self.assertEqual(result['confidence'],'low'); self.assertEqual(result['next_steps'],[])
    def test_invalid_schema_is_rejected(self):
        for field,value in [('observations','not a list'),('current_stage',''),('confidence','certain')]:
            data=copy.deepcopy(VALID); data[field]=value
            with self.assertRaises(BrainError): validate_analysis(data,True)

class HistoryTests(unittest.TestCase):
    def test_retention_persistence_and_image_cleanup(self):
        with tempfile.TemporaryDirectory() as d:
            store=History(d)
            for i in range(4):
                image=store.images/f'{i}.png'; image.write_bytes(b'example')
                store.add(dict(id=str(i),created=time.time()-i,window='Editor',scope='Active window',image=str(image),digest=str(i),model=MODEL,analysis=VALID))
            store.prune(keep=2)
            self.assertEqual(len(store.recent()),2)
            self.assertEqual(len(list(store.images.glob('*.png'))),2)
            store.close(); store=History(d)
            self.assertEqual(store.recent()[0]['analysis']['title'],'Parser work')
            store.remove(['0']); self.assertFalse((store.images/'0.png').exists())
            store.close()
    def test_old_and_orphaned_captures_removed(self):
        with tempfile.TemporaryDirectory() as d:
            store=History(d); image=store.images/'old.png'; image.write_bytes(b'example')
            store.add(dict(id='old',created=time.time()-8*86400,window='Editor',scope='Active window',image=str(image),digest='x',model=MODEL,analysis=VALID))
            orphan=store.images/'orphan.png'; orphan.write_bytes(b'x')
            store.prune(); self.assertEqual(store.recent(),[]); self.assertFalse(image.exists()); self.assertFalse(orphan.exists())
            store.close()

class TransportTests(unittest.TestCase):
    def setUp(self):
        self.requests=[]; outer=self
        class Handler(BaseHTTPRequestHandler):
            def do_POST(self):
                data=json.loads(self.rfile.read(int(self.headers['Content-Length'])))
                outer.requests.append((self.path,data))
                if self.path=='/api/show': result={'capabilities':['vision']}
                else: result={'message':{'content':json.dumps(VALID)}}
                self.send_response(200); self.send_header('Content-Type','application/json'); self.end_headers(); self.wfile.write(json.dumps(result).encode())
            def log_message(self,*args): pass
        self.server=ThreadingHTTPServer(('127.0.0.1',0),Handler)
        self.thread=threading.Thread(target=self.server.serve_forever,daemon=True); self.thread.start()
        self.urlpatch=patch('local_brain.ORIGIN',f'http://127.0.0.1:{self.server.server_port}'); self.urlpatch.start()
        self.temp=tempfile.TemporaryDirectory(); self.brain=LocalBrain(self.temp.name)
        self.brain.start=lambda cancel: None
        self.image=Path(self.temp.name)/'image.png'; write_png(self.image,1,1,bytes([0,0,255,0]))
    def tearDown(self):
        self.server.shutdown(); self.server.server_close(); self.urlpatch.stop(); self.temp.cleanup()
    def test_image_and_history_sent_to_local_service(self):
        history=[{'time_label':'2026-10-25 10:00:00','window':'Editor','image':str(self.image),'analysis':VALID}]
        result=self.brain.analyze(MODEL,self.image,'Editor','Active window',history,threading.Event())
        self.assertEqual(result['title'],VALID['title'])
        payload=self.requests[-1][1]
        self.assertEqual(payload['model'],MODEL)
        self.assertEqual(base64.b64decode(payload['messages'][-1]['images'][0]),self.image.read_bytes())
        self.assertIn('PRIOR capture',payload['messages'][1]['content'])
        self.assertIsInstance(payload['format'],dict)
    def test_cloud_model_is_rejected_before_any_request(self):
        with self.assertRaises(BrainError): self.brain.check('qwen3-vl:235b-cloud',threading.Event())
        self.assertEqual(self.requests,[])
    def test_incomplete_response_retries_with_same_image(self):
        broken=copy.deepcopy(VALID);broken['current_stage']=''
        with patch.object(self.brain,'check'),patch.object(self.brain,'request',side_effect=[{'message':{'content':json.dumps(broken)}},{'message':{'content':json.dumps(VALID)}}]) as request:
            result=self.brain.analyze(MODEL,self.image,'Editor','Active window',[],threading.Event())
        self.assertEqual(result['current_stage'],VALID['current_stage'])
        self.assertEqual(request.call_count,2)
        first,second=[call.args[1] for call in request.call_args_list]
        self.assertEqual(first['messages'][-1]['images'],second['messages'][-2]['images'])
    def test_invalid_json_retry_is_bounded_and_reports_failure(self):
        with patch.object(self.brain,'check'),patch.object(self.brain,'request',return_value={'message':{'content':'{'}}) as request:
            with self.assertRaisesRegex(BrainError,'retried once'):
                self.brain.analyze(MODEL,self.image,'Editor','Active window',[],threading.Event())
        self.assertEqual(request.call_count,2)
        self.assertTrue((Path(self.temp.name)/'analysis-errors.log').exists())
    def test_cancel_before_retry_prevents_second_request(self):
        cancel=threading.Event()
        def bad_response(*args,**kwargs):
            cancel.set();return {'message':{'content':'{'}}
        with patch.object(self.brain,'check'),patch.object(self.brain,'request',side_effect=bad_response) as request:
            with self.assertRaises(Cancelled):
                self.brain.analyze(MODEL,self.image,'Editor','Active window',[],cancel)
        self.assertEqual(request.call_count,1)
    def test_user_edits_and_feedback_reach_next_analysis(self):
        analysis=copy.deepcopy(VALID)
        analysis.update(current_stage='Reviewing the lexer.',summary='Checking token boundaries.')
        history=[dict(time_label='2026-11-11 10:00:00',window='Editor',image=str(self.image),analysis=analysis,group='Lexer',corrected=True,meta={'feedback':'Partly correct','correction':{'current_stage':analysis['current_stage'],'summary':analysis['summary']}})]
        self.brain.analyze(MODEL,self.image,'Editor','Active window',history,threading.Event())
        context=json.loads(self.requests[-1][1]['messages'][-1]['content'])['recent_history'][0]
        self.assertEqual(context['current_stage'],'Reviewing the lexer.')
        self.assertEqual(context['summary'],'Checking token boundaries.')
        self.assertEqual(context['task_group'],'Lexer')
        self.assertEqual(context['feedback'],'Partly correct')
        self.assertEqual(set(context['user_corrected_fields']),{'current_stage','summary'})
    def test_remote_metadata_is_rejected(self):
        with patch.object(self.brain,'request',return_value={'remote_host':'example.com','capabilities':['vision']}):
            with self.assertRaises(BrainError): self.brain.check(MODEL,threading.Event())
    def test_cancelled_analysis_does_not_send_image(self):
        cancel=threading.Event(); cancel.set()
        with self.assertRaises(Cancelled): self.brain.analyze(MODEL,self.image,'Editor','Active window',[],cancel)
        self.assertEqual(self.requests,[])
    def test_redirect_is_blocked(self):
        from local_brain import NoRedirect
        with self.assertRaises(BrainError): NoRedirect().redirect_request(None,None,302,'',{},'https://example.com')

class Var:
    def __init__(self,value): self.value=value
    def get(self): return self.value
    def set(self,value): self.value=value

class PipelineTests(unittest.TestCase):
    def make_app(self,d,title='Editor',own=False,fail=False):
        store=History(d)
        def capture(hwnd,path): write_png(path,1,1,bytes([0,0,255,0]))
        backend=SimpleNamespace(foreground=lambda:{'handle':99,'pid':os.getpid() if own else -1,'title':title},capture=capture)
        def analyze(*args):
            if fail: raise BrainError('Model unavailable')
            return copy.deepcopy(VALID)
        app=SimpleNamespace(busy=False,cancel=threading.Event(),model=Var(MODEL),scope=Var('Active window'),exclusions=Var('Incognito'),history=store,backend=backend,brain=SimpleNamespace(analyze=analyze),events=queue.Queue(),status=Var(''),update_buttons=lambda:None)
        return app
    def run_capture(self,app):
        ReCall.capture(app)
        app.worker.join(timeout=3)
        self.assertFalse(app.worker.is_alive())
        events=[]
        while not app.events.empty(): events.append(app.events.get())
        return events
    def test_pipeline_produces_real_png_and_summary(self):
        with tempfile.TemporaryDirectory() as d:
            app=self.make_app(d); events=self.run_capture(app)
            result=next(value for kind,value in events if kind=='result')
            self.assertTrue(Path(result['image']).read_bytes().startswith(b'\x89PNG'))
            app.history.add(result)
            self.assertEqual(len(app.history.recent()),1)
            app.busy=False  # The UI event handler releases the completed job.
            events=self.run_capture(app)
            self.assertIn('skipped',[kind for kind,value in events])
            self.assertEqual(len(list(app.history.images.glob('*.png'))),1)
            app.history.close()
    def test_own_or_excluded_window_is_not_captured(self):
        for title,own in [('ReCall',True),('Incognito - browser',False)]:
            with tempfile.TemporaryDirectory() as d:
                app=self.make_app(d,title,own); events=self.run_capture(app)
                self.assertEqual(events[0][0],'skipped')
                self.assertEqual(list(app.history.images.glob('*.png')),[])
                app.history.close()
    def test_failed_analysis_leaves_no_orphan_image(self):
        with tempfile.TemporaryDirectory() as d:
            app=self.make_app(d,fail=True); events=self.run_capture(app)
            self.assertEqual(events[-1][0],'error')
            self.assertEqual(list(app.history.images.glob('*.png')),[])
            app.history.close()

if __name__=='__main__': unittest.main()
