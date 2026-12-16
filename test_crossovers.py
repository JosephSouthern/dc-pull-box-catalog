import copy
import json
import tempfile
import unittest
from pathlib import Path
import crossovers as x

class Crossovers(unittest.TestCase):
    def setUp(self):
        self.items=json.loads((x.ROOT/'catalog.json').read_text())
        self.orders=json.loads(x.ORDER_FILE.read_text())

    def test_published(self):
        baseline=copy.deepcopy(self.items)
        x.apply(self.items,self.orders)
        self.assertEqual(self.items,baseline)
        self.assertTrue(any(i.get('alsoIn') for i in self.items))
        ko=next(o for o in self.orders if o['name']=='DC K.O.')
        self.assertEqual([i for i,r in ko['chapters'] if r=='core'],x.resolve('DC K.O. #1–5',self.items))

    def test_bad_identity(self):
        self.orders[0]['chapters']*=2
        with self.assertRaises(ValueError):
            x.apply(self.items,self.orders)
        self.assertFalse(x.resolve('DC K.O. #1',self.items*2))

    def test_new_guide(self):
        index=b'<div data-publisher="dc" data-era="dc-all-in"><a href="/dc/example">'
        guide=b'<span class="role role-core">Core</span><h3>DC K.O. #1</h3>'
        with tempfile.TemporaryDirectory() as folder:
            result=x.discover(self.items,[],lambda url:index if url==x.INDEX else guide,Path(folder))
        self.assertEqual(result['review']['example']['proposed'][0][1],'core')

    def test_offline(self):
        original=copy.deepcopy(self.orders)
        with tempfile.TemporaryDirectory() as folder:
            result=x.discover(self.items,self.orders,lambda url:b'',Path(folder))
        self.assertTrue(result['warnings'])
        self.assertEqual(original,self.orders)

    def test_numbered_continuation(self):
        order=dict(label='TEST EVENT',chapters=[],upcoming=['DC K.O. #1'])
        issue=next(i for i in self.items if i['series']=='DC K.O.' and i['number']=='1')
        with tempfile.TemporaryDirectory() as folder:
            d=Path(folder)
            (d/'2025-10-08.json').write_text(json.dumps(dict(dc=[dict(A=issue['lunar'],B='DC KO #1 (TEST EVENT)')])))
            for _ in range(2):
                x.discover(self.items,[order],lambda url:b'',d)
        self.assertEqual(order['chapters'],[[issue['id'],'core']])

    def test_incremental_history(self):
        prev={'Lunar: DC K.O.':dict(additional=['lunar-0526dc0001'])}
        with tempfile.TemporaryDirectory() as folder:
            report=x.discover(self.items,self.orders,lambda url:b'',Path(folder),prev)
        self.assertEqual(report['review'],prev)

    def test_changed_guide_role(self):
        guide=b'<span class="role role-tie-in">Tie-in</span><h3>DC K.O. #1</h3>'
        with tempfile.TemporaryDirectory() as folder:
            report=x.discover(self.items,self.orders,lambda url:guide,Path(folder))
        self.assertIn('guideSignature',report['review']['dc-k-o'])

    def test_decisions_survive_repeated_discovery(self):
        decisions=json.loads((x.ROOT/'review-decisions.json').read_text())
        issue=next(i for i in self.items if i['id']=='lunar-0526dc0001')
        other=next(i for i in self.items if i['series']=='Absolute Power')
        prev={'Lunar: DC K.O.':dict(additional=[issue['id'],other['id']])}
        def fetch(url):
            if url==x.GUIDE+'dc-k-o':
                return b'<span class="role role-core">Core</span><h3>Action Comics #1100</h3>'
            if url==x.DC+'story-dc-ko':
                return ('<a href="'+issue['url'].split('.com')[1]+'">').encode()
            return b''
        with tempfile.TemporaryDirectory() as folder:
            d=Path(folder)
            (d/'2026-07-22.json').write_text(json.dumps(dict(dc=[dict(A=issue['lunar'],B='ACTION COMICS #1100 (DC K.O.)')])))
            for _ in range(2):
                prev=x.discover(self.items,self.orders,fetch,d,prev,decisions)['review']
                self.assertEqual(prev,{'Lunar: DC K.O.':dict(additional=[other['id']])})
        x.apply(self.items,self.orders)
        self.assertEqual([(c['event'],c['optional']) for c in [issue]+issue['alsoIn']],
                         [('Reign of the Superboys',False),('Kingdom of Zod',True)])

    def test_decision_reversal_requires_matching_order(self):
        first=json.loads((x.ROOT/'review-decisions.json').read_text())[0]
        history=[first,dict(first,decision='approve',reason='New evidence')]
        with self.assertRaises(ValueError):
            x.reviewed_exclusions(self.items,self.orders,history)
        ko=next(o for o in self.orders if o['name']=='DC K.O.')
        ko['chapters'].append([first['issue'],'tie-in'])
        self.assertFalse(x.reviewed_exclusions(self.items,self.orders,history))
