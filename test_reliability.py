import datetime as dt
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

import builder as b
import monitor
import reliability as q


class ReliabilityTests(unittest.TestCase):
    def setUp(self):
        self.items = json.loads(b.APP.read_text())
        self.report = json.loads((b.ROOT/'report.json').read_text())
        self.reviews = q.decisions(json.loads((b.ROOT/'link-decisions.json').read_text()))
        self.by_id = {item['id']:item for item in self.items}

    def test_baseline(self):
        monitor.verify(b.ROOT)
        for ident, review in self.reviews.items():
            item = self.by_id[ident]
            before = item.copy()
            q.resolve(item, self.reviews, [], set())
            self.assertEqual(item, before)
            if review['decision'] == 'link':
                self.assertEqual(item['url'], review['url'])

    def test_review_is_bound_to_identity(self):
        decision = next(r for r in self.reviews.values() if r['decision']=='link')
        item = self.by_id[decision['id']]
        item.pop('url')
        q.resolve(item, self.reviews, ['wrong'], set())
        self.assertEqual(item['url'], decision['url'])
        with self.assertRaises(ValueError):
            q.resolve(dict(item,number='999'), self.reviews, [], set())

    def test_watch_flags_new_candidate(self):
        item = dict(self.items[0])
        item.pop('url')
        item.pop('confirmed',None)
        reviews = {item['id']:dict(item,decision='watch')}
        q.resolve(item,reviews,['candidate'],set())
        self.assertNotIn('url', item)
        self.items[0] = item
        h = q.health(self.items,self.report,reviews,{}, {item['id']:['candidate']})
        self.assertIn(item['id'],[r['id'] for r in h['review']])
        q.resolve(item,{},['one','two'],set())
        self.assertNotIn('url',item)

    def test_duplicate_uuid(self):
        a = self.items[0]
        with self.assertRaises(ValueError):
            b.validate([a,dict(a,id='alt',lunar='alt',number='22',
                               url=b.DCUI+'/comics/book/other-2024-22/'+a['url'].split('/')[-1])])

    def test_ultra_dates_and_uuid(self):
        item = self.items[0]
        slug,uid = item['url'].split('/')[-2:]
        with self.assertRaises(ValueError):
            q.observe([item], dict(date='2026-12-16',slugs=[slug],ids={slug:'wrong'}))
        old = {}
        for day in ('2026-12-16','2026-12-23'):
            q.observe([item],dict(date=day,slugs=[slug],ids={slug:uid}))
            report = dict(through=day,ultraChecked=day,weeks={day:10},ultraUnmatched=[])
            h = q.health([item],report,{},old,{})
            old = dict(report,health=h)
        self.assertEqual(h['ultraHistory'][item['id']],dict(firstSeen='2026-12-16',lastSeen='2026-12-23'))
        self.assertTrue(h['warnings'])
        self.assertFalse(q.observe([item],dict(date='2026-12-30',slugs=[])))
        self.assertEqual(item['confirmed'],'2026-12-23')

    def test_prevent_regression(self):
        item = next(i for i in self.items if i.get('confirmed'))
        for change in (dict(confirmed='2020-01-01'),dict(url=''),dict(lunar='different')):
            with self.assertRaises(ValueError):
                q.compatible([item],[dict(item,**change)])

    def test_missing_week_and_tampering(self):
        with tempfile.TemporaryDirectory() as temp:
            folder = Path(temp)
            day = dt.date.fromisoformat(self.report['through'])
            b.write(folder/'catalog.json',self.items)
            b.write(folder/'report.json',self.report)
            with self.assertRaises(ValueError):
                monitor.verify(folder,day+dt.timedelta(days=7))
            (folder/'catalog.json').write_text('[]')
            with self.assertRaises(ValueError):
                monitor.verify(folder)

    def test_no_unreviewed_older_gaps_hidden(self):
        item = dict(self.items[0],id='new-gap',print='2024-10-02')
        item.pop('url')
        item.pop('confirmed',None)
        h = q.health(self.items+[item],self.report,self.reviews,{}, {})
        alerts = monitor.attention(dict(health=h),dict(review={'Example':{}},warnings=[]))
        self.assertTrue(any('new-gap' in a for a in alerts))
        self.assertIn('Crossover: Example',alerts)

    def test_failed_build_preserves_both_files(self):
        with tempfile.TemporaryDirectory() as temp:
            folder = Path(temp)
            for name in ('catalog.json','report.json','link-decisions.json'):
                (folder/name).write_bytes((b.ROOT/name).read_bytes())
            b.write(folder/'ultra.json',dict(date=self.report['through'],slugs=['no-match']))
            b.write(folder/'links.json',{})
            with patch.multiple(b,ROOT=folder,CACHE=folder,APP=folder/'catalog.json'):
                with self.assertRaisesRegex(ValueError,'Incomplete book index'):
                    b.build(dt.date.fromisoformat(self.report['through']))
            books = {str(n):str(n) for n in range(10000)}
            b.write(folder/'links.json',books)
            with patch.multiple(b,ROOT=folder,CACHE=folder,APP=folder/'catalog.json'):
                with self.assertRaisesRegex(ValueError,'lost over 5%'):
                    b.build(dt.date.fromisoformat(self.report['through']))
            books.update({i['url'].split('/')[-2]:i['url'] for i in self.items if i.get('url')})
            b.write(folder/'links.json',books)
            day = dt.date.fromisoformat(self.report['through'])
            with patch.multiple(b,ROOT=folder,CACHE=folder,APP=folder/'catalog.json'):
                with self.assertRaisesRegex(ValueError, 'No Ultra matches'):
                    b.build(day,since=day+dt.timedelta(days=1))
            for name in ('catalog.json','report.json'):
                self.assertEqual((folder/name).read_bytes(),(b.ROOT/name).read_bytes())

class ReviewPolicyTests(unittest.TestCase):
    def test_continuation_preserves_volume(self):
        item = dict(series='The Flash',number='39',print='2026-11-25')
        prefix = b.DCUI+'/comics/book/the-flash-2023-'
        uid = '12345678-0000-4000-8000-123456789012'
        prev = {'print':'2026-10-28','url':prefix+'38/'+uid}
        prior = {('The Flash','38'):[prev]}
        books = {'the-flash-2016-39':'wrong'}
        self.assertEqual(b.continuation(item,prior,books), [])
        books['the-flash-2023-39'] = 'right'
        self.assertEqual(b.continuation(item,prior,books), ['right'])
        prev['print'] = '2019-01-01'
        self.assertIsNone(b.continuation(item,prior,books))

    def test_live_reviews_succeed_but_bad_data_fails(self):
        import subprocess, sys
        with tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp)
            for name in ['report.json','catalog.json']:
                (folder/name).write_bytes((b.ROOT/name).read_bytes())
            b.write(folder/'crossover-review.json',dict(warnings=[],review={'example':{}}))
            # Freeze the monitor clock to the published day.
            code = """import datetime,json,runpy,sys
from pathlib import Path
day = json.loads((Path(sys.argv[1])/'report.json').read_text())['through']
class Clock(datetime.date):
    @classmethod
    def today(cls): return cls.fromisoformat(day)
datetime.date = Clock
runpy.run_module('monitor',run_name='__main__')"""
            cmd = [sys.executable,'-c',code,tmp,'--live']
            result = subprocess.run(cmd,cwd=b.ROOT,capture_output=True,text=True)
            self.assertEqual(result.returncode,0,result.stderr)
            self.assertIn('Review requested',result.stdout)
            (folder/'catalog.json').write_text('[]')
            self.assertNotEqual(subprocess.run(cmd,cwd=b.ROOT,capture_output=True).returncode,0)

    def test_obsolete_volume_cannot_spread(self):
        slug = 'harley-quinn-2016-70'
        books = {slug:'wrong'}
        self.assertFalse(b.index_links(books)['harleyquinn','70'])
        prev = {'print':'2026-12-23','url':b.DCUI+'/comics/book/harley-quinn-2016-69/d07966f2-cfbb-463a-aabe-360ac4d09e54'}
        item = dict(series='Harley Quinn', number='70', print='2027-01-27')
        self.assertIsNone(b.continuation(item,{('Harley Quinn','69'):[prev]},books))

class HarleyTransitionTests(unittest.TestCase):
    def test_only_retired_destinations_migrate(self):
        import correct_harley as fix
        old = [dict(id='lunar-'+sku.lower(), series='Harley Quinn', number=n,
                    lunar=sku, print=day, url=fix.BOOK+'2016-'+n+'/'+uid)
               for n,(sku,day,uid) in fix.FIXES.items()]
        updated = fix.corrected(old)
        self.assertEqual(updated[0]['url'],fix.VERIFIED)
        self.assertNotIn('url',updated[1])
        self.assertEqual([r['id'] for r in old],[r['id'] for r in updated])
        with self.assertRaises(ValueError):
            fix.corrected(updated)
        with self.assertRaises(ValueError):
            fix.corrected([old[0],dict(old[1],series='Wrong')])
        with self.assertRaises(ValueError):
            q.compatible(updated,old)
