"""Run with: python -m unittest test_planner -v."""
import copy
import json
from pathlib import Path
import unittest
from unittest.mock import patch
import numpy as np
import pandas as pd
from app import solve
from planner_insights import DEFAULTS, block_lengths, calendar_checks, calendar_frame, forecast_errors, parse_settings
ROOT=Path(__file__).resolve().parent

class PlannerTests(unittest.TestCase):
    def test_saved_calendar_business_rules(self):
        d=json.loads((ROOT/'dist/demo.json').read_text()); owned={x['group'] for x in d['catalog'] if x['owned']=='1'}; locks={tuple(x) for x in d['locks']}
        for cap in ['25','16']:
            c=calendar_frame(d['scenarios'][cap],owned,locks)
            checks=calendar_checks(c,d['offers'],locks,parse_settings(DEFAULTS),cap,d['scenarios'][cap]['metrics'])
            self.assertTrue(checks.Result.eq('Pass').all())
            checks=calendar_checks(c,d['offers'],locks,parse_settings(dict(DEFAULTS,budget='1')),cap,d['scenarios'][cap]['metrics'])
            self.assertEqual(checks.set_index('Business rule').loc['Promotion funding','Result'],'Needs attention')
            checks=calendar_checks(c.iloc[1:],d['offers'],locks,parse_settings(DEFAULTS),cap,d['scenarios'][cap]['metrics'])
            self.assertEqual(checks.set_index('Business rule').loc['Complete weekly calendar','Result'],'Needs attention')

    def test_block_gap_count(self):
        self.assertEqual(block_lengths([1,1,0,0,1,1,1]),([2,3],[2]))
        self.assertEqual(block_lengths([0,0]),([],[]))

    def test_error_arithmetic(self):
        f=pd.DataFrame({'units':[100,0],'forecast_units':[90,5]})
        self.assertEqual(forecast_errors(f,'forecast_units'),(15.,10.))
        f=pd.DataFrame({'units':[0],'forecast_units':[5]})
        self.assertEqual(forecast_errors(f,'forecast_units'),(None,None))
        f=pd.read_csv(ROOT/'dist/forecast_holdout.csv')
        self.assertAlmostEqual(forecast_errors(f,'forecast_units')[0],9.6961973511)

    def test_bad_settings(self):
        for changes in [dict(weights='.5 .5 .5 .5'),dict(caps='25 25'),{'min-duration':'4','max-duration':'2'},dict(budget='nan')]:
            with self.assertRaises(ValueError):parse_settings(dict(DEFAULTS,**changes))

    def test_file_pairing(self):
        with self.assertRaisesRegex(ValueError,'together'):solve(dict(DEFAULTS,history='x',offers='',locks=''))

    def test_conflicting_locks(self):
        with self.assertRaisesRegex(ValueError,'Conflicting commitments'):
            solve(dict(DEFAULTS,history=(ROOT/'data/history.csv').read_text(),offers=(ROOT/'data/offers.csv').read_text(),
                locks=json.dumps([['P069-Cola-600ml',2,'Base'],['P069-Cola-600ml',2,'10% Off']])))

    def test_tiny_known_optimum_and_diagnostics(self):
        import PromoAI_Model as m
        class Demand:
            def predict(self,f):return np.where(f.discount.to_numpy()>0,150.,100.)
        planning={}
        for w in range(1,5):
            for o,d in {'Base':0.,'10% Off':.1}.items():
                planning['Test Cola',w,o]=dict(segment='Cola',week_of_year=w,holiday=0,discount=d,shelf_price=10*(1-d),
                    pepsi_unit_revenue=10.,pepsi_unit_margin=4.,retail_unit_revenue=15.,retail_unit_margin=5.,trade_spend_per_unit=1. if d else 0.)
        with patch.multiple(m,GROUPS={'Test Cola':('Cola',True,0)},OFFERS={'Base':0.,'10% Off':.1},WEEKS=list(range(1,5)),PRESSURE=np.linspace(0,.2,5)):
            status,c,metrics=m.optimize(Demand(),2,2,0,0,0,1,2,3,1,1000,np.array([.25]*4),planning,[])
        self.assertIn('OPTIMAL',status)
        self.assertIn(sorted(c.loc[c.offer.ne('Base'),'week']),[[1,2],[2,3],[3,4]])
        self.assertAlmostEqual(metrics['Weighted score'],4250.)
        self.assertAlmostEqual(metrics['Forecast volume'],500.)
        self.assertAlmostEqual(metrics['Trade spend'],300.)
        self.assertAlmostEqual(metrics['Relative optimality gap'],0.)

class InterfaceTests(unittest.TestCase):
    def app(self):
        from streamlit.testing.v1 import AppTest
        return AppTest.from_file(str(ROOT/'streamlit_app.py'),default_timeout=30).run()
    def test_first_visit(self):
        at=self.app();self.assertFalse(at.exception)
        self.assertEqual([t.label for t in at.tabs],['Decision summary','Promotion calendar','Forecast & rule checks','Help & data guide'])
        self.assertTrue(any('saved synthetic' in x.value for x in at.info))
    def test_custom_uploads_required(self):
        at=self.app();at.radio(key='data_mode').set_value('Use my own data').run();at.button[0].click().run()
        self.assertFalse(at.exception);self.assertTrue(any('Upload both' in x.value for x in at.error))
    def test_priority_error(self):
        at=self.app();at.number_input(key='weight_pr').set_value(50).run();at.button[0].click().run()
        self.assertFalse(at.exception);self.assertTrue(any('100%' in x.value for x in at.error))
    def test_dirty_results_and_restore(self):
        at=self.app();d=copy.deepcopy(at.session_state['planner_result']);d['run_info']['source']='Synthetic sample · new run'
        with patch('app.solve',return_value=d):at.button[0].click().run()
        self.assertFalse(at.exception);self.assertFalse(any('Settings or files have changed' in x.value for x in at.warning))
        at.number_input(key='main_cap').set_value(24).run()
        self.assertTrue(any('Settings or files have changed' in x.value for x in at.warning))
        at.button[1].click().run();self.assertIsNone(at.session_state['applied_signature']);self.assertFalse(at.exception)
    def test_failed_run_preserves_results(self):
        at=self.app()
        with patch('app.solve',side_effect=ValueError('Test failure')):at.button[0].click().run()
        self.assertFalse(at.exception);self.assertTrue(any('previous results' in x.value for x in at.error))
        self.assertIn('25',at.session_state['planner_result']['scenarios'])

if __name__=='__main__':unittest.main()
