import json
import unittest
import tempfile
from pathlib import Path
from unittest.mock import patch
import builder as b

class CatalogTests(unittest.TestCase):
    def test_cover_rollup_and_reprints(self):
        with tempfile.TemporaryDirectory() as d, patch.object(b,'CACHE',Path(d)):
            records = [
                {'B': 'BATMAN #153 '+tail,'A':str(n),'H':'10/02/2024','I':'76194134182815311'}
                for n,tail in enumerate(('CVR B TEST VAR','CVR A TEST','CVR A DUPLICATE',
                                        'Second Printing','FACSIMILE EDITION','GIANT SIZED SPECIAL EDITION'))
            ]
            b.write(b.CACHE/'2024-10-02.json',{'dc':records})
            result = list(b.candidates(b.START))
            self.assertEqual(len(result),1)
            self.assertEqual(result[0][-1],'1')

    def test_refuse_incomplete(self):
        with tempfile.TemporaryDirectory() as d, patch.object(b,'ROOT',Path(d)), patch.object(b,'CACHE',Path(d)), patch.object(b,'APP',Path(d)/'app.json'):
            b.write(b.APP,[{'id':'saved'}])
            b.write(b.ROOT/'link-decisions.json',[])
            b.write(b.ROOT/'report.json',{'through':str(b.START)})
            b.write(b.CACHE/'links.json',{str(i):str(i) for i in range(10000)})
            b.write(b.CACHE/'ultra.json',{'date':str(b.START),'slugs':[]})
            with self.assertRaises(ValueError):
                b.build(b.START)
            self.assertEqual(json.loads(b.APP.read_text()),[{'id':'saved'}])

    def test_link_shape_and_duplicates(self):
        issue = b.SEED[0]
        with self.assertRaises(ValueError):
            b.validate([issue,issue])
        with self.assertRaises(ValueError):
            b.validate([dict(issue,url=issue['url']+'/c')])
        b.validate([issue])

    def test_relaunches_and_imprints(self):
        catalog = json.loads(b.APP.read_text())
        records = {(i['series'], i['number']):i for i in catalog}
        for series,year in [('Zatanna',2025),('Zatanna (2026)',2026),('Batman (2025)',2025)]:
            self.assertIn(f'-{year}-1/',records[series,'1']['url'])
        self.assertEqual(records['The Nice House by the Sea','3']['line'],'DC Black Label')
        self.assertEqual(records['The Nice House by the Sea','7']['line'],'Vertigo')
        self.assertEqual(records['Absolute Batman','1']['line'],'Absolute Universe')
        self.assertEqual(records['Absolute Power','4']['line'],'DC')

    def test_published_catalog(self):
        catalog = json.loads(b.APP.read_text())
        b.validate(catalog)
        ids = {i['id'] for i in catalog}
        self.assertTrue(all(i['id'] in ids for i in b.SEED))
        self.assertEqual(15,sum(i['print']=='2024-10-02' for i in catalog))
        self.assertEqual('DC All In Special',catalog[0]['series'])
        self.assertTrue(any(i['print']=='2024-12-26' for i in catalog))
        self.assertEqual(1,sum(i['series']=='Absolute Batman' and i['number']=='1' for i in catalog))
        report = json.loads((b.ROOT/'report.json').read_text())
        self.assertEqual(len(catalog),sum(report['weeks'].values()))
        self.assertEqual(len(catalog),report['issues'])
        self.assertEqual(set(w for w,n in report['weeks'].items() if not n),set(b.EMPTY_WEEKS))
        self.assertTrue(any(i.get('confirmed')==report['ultraChecked'] for i in catalog))
        self.assertFalse(report['missingPrevious'])

if __name__=='__main__':
    unittest.main()

