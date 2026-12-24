"""One-time, offline migration. Run on current main only after client rollout."""
import json
from pathlib import Path

import builder
import monitor
import reliability as quality

ROOT = Path(__file__).resolve().parent
BOOK = builder.DCUI + '/comics/book/harley-quinn-'
FIXES = {
    '68': ('0926DC0099', '2026-11-25', 'ab8903c6-601e-4bc3-a96f-4cfa30c82b6d'),
    '69': ('1026DC0083', '2026-12-23', 'd07966f2-cfbb-463a-aabe-360ac4d09e54'),
}
VERIFIED = BOOK + '2021-68/de8e7143-f49e-49ee-b49c-b7f2654e58e9'


def corrected(items):
    rows = {item['id']:dict(item) for item in items}
    quality.require(len(rows) == len(items), 'Duplicate catalog IDs')
    for number,(sku,day,uid) in FIXES.items():
        item = rows['lunar-'+sku.lower()]
        quality.require((item['lunar'],item['series'],item['number'],item['print']) ==
                        (sku,'Harley Quinn',number,day), 'Unexpected release')
        quality.require(item.get('url') == BOOK+'2016-'+number+'/'+uid and
                        not item.get('confirmed'), 'Unexpected prior destination or observation')
        if number == '68':
            item['url'] = VERIFIED
        else:
            del item['url']
    result = list(rows.values())
    builder.validate(result)
    return result


def migrate():
    report = monitor.verify(ROOT)
    items = corrected(json.loads(builder.APP.read_text()))
    slug = 'harley-quinn-2021-68'
    # DCUI collection and issue UUID independently verified for December 23.
    if report['through'] == '2026-12-23':
        quality.require(slug in report['ultraUnmatched'], 'Observation not in snapshot')
        quality.observe(items, dict(date=report['through'], slugs=[slug],
                                    ids={slug:VERIFIED.split('/')[-1]}))
        report['ultraUnmatched'].remove(slug)
    previous = json.loads((ROOT/'report.json').read_text())
    report['unlinked'].append(['2026-12-23','Harley Quinn','69','1026DC0083'])
    report['linked'] = len(items)-len(report['unlinked'])
    decisions = quality.decisions(json.loads((ROOT/'link-decisions.json').read_text()))
    held = {r['id']:r['candidates'] for r in previous['health']['review']}
    report['health'] = quality.health(items,report,decisions,previous,held)
    report['health']['warnings'] = previous['health']['warnings']
    report['catalogSHA256'] = quality.digest(items)
    builder.write(builder.APP,items)
    builder.write(ROOT/'report.json',report)
    monitor.verify(ROOT)


if __name__ == '__main__':
    migrate()
