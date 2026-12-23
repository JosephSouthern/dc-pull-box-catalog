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
