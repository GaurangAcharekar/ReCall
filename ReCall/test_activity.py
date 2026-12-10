"""Compatibility and research-measurement regressions, without a model or display."""
import copy
import csv
import json
from pathlib import Path
import sqlite3
import tempfile
import time
import unittest

from history_store import History
from local_brain import MODEL, validate_analysis
from study import Study
from test_automatic import VALID


class UpgradeTests(unittest.TestCase):
    def test_existing_database_and_original_summary_survive_edits(self):
        with tempfile.TemporaryDirectory() as directory:
            path=Path(directory)
            db=sqlite3.connect(path/'history.sqlite3')
            db.execute('CREATE TABLE captures (id TEXT PRIMARY KEY, created REAL NOT NULL, window TEXT NOT NULL, scope TEXT NOT NULL, image TEXT NOT NULL, digest TEXT NOT NULL, model TEXT NOT NULL, analysis TEXT NOT NULL)')
            db.execute('INSERT INTO captures VALUES (?,?,?,?,?,?,?,?)',('old',time.time(),'Editor','Active window','old.png','hash',MODEL,json.dumps(VALID)))
            db.commit();db.close()
            store=History(path)
            self.assertEqual(store.recent()[0]['group'],'Ungrouped')
            store.update_meta('old',group='Compiler project',feedback='Partly correct',correction={'current_stage':'Inspecting a parser assertion.'})
            store.update_meta('old',highlights=[[.1,.2,.3,.4]])
            store.close();store=History(path)
            row=store.recent()[0]
            self.assertEqual(row['group'],'Compiler project')
            self.assertEqual(row['meta']['feedback'],'Partly correct')
            self.assertEqual(row['meta']['highlights'],[[.1,.2,.3,.4]])
            self.assertTrue(row['corrected'])
            self.assertEqual(row['original_analysis'],VALID)
            self.assertEqual(row['analysis']['current_stage'],'Inspecting a parser assertion.')
            store.close()

    def test_first_capture_cannot_report_an_earlier_change(self):
        value=copy.deepcopy(VALID)
        value.update(task_group='Parser',summary='Reviewing a test.',changes=['An earlier failure was fixed.'],visible_details=['test_parser.py'])
        clean=validate_analysis(value,False)
        self.assertEqual(clean['changes'],[])
        self.assertEqual(clean['visible_details'],['test_parser.py'])


class StudyTests(unittest.TestCase):
    def test_readiness_and_correct_action_are_separate_and_recorded_once(self):
        with tempfile.TemporaryDirectory() as directory:
            study=Study(Path(directory));clock=[100.0]
            study.begin('P01','Parser task','ReCall','activity-1',clock=lambda:clock[0])
            clock[0]=108.25
            self.assertEqual(study.mark('ready_seconds'),8.25)
            clock[0]=115.5
            self.assertEqual(study.mark('ready_seconds'),8.25)
            self.assertEqual(study.mark('first_correct_seconds'),15.5)
            study.finish(errors=2,usefulness=4)
            result=study.db.execute('SELECT ready_seconds,first_correct_seconds,errors,usefulness,status FROM trials').fetchone()
            self.assertEqual(result,(8.25,15.5,2,4,'completed'))
            study.close()

    def test_unmeasured_events_remain_empty_in_export(self):
        with tempfile.TemporaryDirectory() as directory:
            path=Path(directory);study=Study(path)
            study.begin('=formula','Task','Without ReCall');study.finish()
            study.export(path/'results.csv')
            with (path/'results.csv').open(encoding='utf-8-sig') as source:
                row=list(csv.DictReader(source))[0]
            self.assertEqual(row['participant'],"'=formula")
            for key in ('ready_seconds','first_correct_seconds','errors','usefulness'):
                self.assertEqual(row[key],'')
            self.assertNotIn('screenshot',row)
            study.close()

    def test_unfinished_trial_survives_restart_as_interrupted(self):
        with tempfile.TemporaryDirectory() as directory:
            path=Path(directory);study=Study(path)
            study.begin('P02','Task','ReCall')
            study.db.close()  # Simulated crash, rather than normal shutdown.
            study=Study(path)
            self.assertIsNone(study.active)
            self.assertEqual(study.db.execute('SELECT status FROM trials').fetchone()[0],'interrupted')
            study.begin('P03','Task','Without ReCall');study.close()
            study=Study(path)
            self.assertEqual(study.db.execute("SELECT status FROM trials WHERE participant='P03'").fetchone()[0],'aborted')
            study.close()

    def test_invalid_results_do_not_end_trial(self):
        with tempfile.TemporaryDirectory() as directory:
            study=Study(Path(directory))
            study.begin('P01','Task','ReCall')
            with self.assertRaises(ValueError):study.finish(errors=-1)
            with self.assertRaises(ValueError):study.finish(usefulness=True)
            self.assertIsNotNone(study.active)
            study.close()


if __name__=='__main__':unittest.main()
