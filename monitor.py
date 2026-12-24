"""Validate the actual Pages files independently of the publishing workflow."""
import argparse
import collections
from datetime import date, timedelta
import hashlib
import json
import os
from pathlib import Path

from reliability import require


def verify(directory, today=None):
    report = json.loads((directory/'report.json').read_text())
    publication = date.fromisoformat(report['through'])
    if today:
        expected = today - timedelta(days=(today.weekday()-2) % 7)
        require(expected <= publication <= today, 'Stale catalog, expected at least '+str(expected))
    require(report['through'] == report['ultraChecked'], 'Ultra check is stale')
    raw = (directory/'catalog.json').read_bytes()
    require(hashlib.sha256(raw).hexdigest() == report['catalogSHA256'], 'Catalog/report checksum mismatch')
    items = json.loads(raw)
    require(len(items) == report['issues'] and not report['missingPrevious'], 'Incomplete catalog')
    ids = {i['id'] for i in items}
    require(len(ids) == len(items), 'Duplicate IDs')
    counts = collections.Counter()
    for item in items:
        day = date.fromisoformat(item['print'])
        counts[str(day+timedelta(days=2-day.weekday()))] += 1
    require(all(report['weeks'].get(w) == n for w,n in counts.items()), 'Wrong weekly totals')
    w = date(2024,10,2)
    while w <= publication:
        require(report['weeks'].get(str(w)) == counts[str(w)] and
                (counts[str(w)] or str(w) in report['knownEmpty']), 'Missing week '+str(w))
        w += timedelta(days=7)
    h = report['health']
    gaps = {i['id'] for i in items if not i.get('url')}
    queued = h['watching'] + h['pending'] + [r['id'] for r in h['review']]
    require(len(queued) == len(gaps) and set(queued) == gaps and
            len(items)-len(gaps) == report['linked'], 'Broken link coverage report')
    current = sorted(i['id'] for i in items if i.get('confirmed') == report['through'])
    require(current and current == h['ultraCurrent'], 'Broken Ultra snapshot')
    require({i['id']:i['confirmed'] for i in items if i.get('confirmed')} ==
            {k:v['lastSeen'] for k,v in h['ultraHistory'].items()}, 'Broken Ultra history')
    return report


def attention(report, crossovers):
    health = report['health']
    return (health['warnings'] + [r['id']+' '+r['title'] for r in health['review']] +
            list(crossovers['warnings']) + ['Crossover: '+k for k in crossovers['review']])


if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('directory', type=Path)
    parser.add_argument('--live', action='store_true')
    args = parser.parse_args()
    report = verify(args.directory, date.today() if args.live else None)
    reviews = json.loads((args.directory/'crossover-review.json').read_text())
    issues = attention(report, reviews)
    summary = (f"{report['through']} · {report['issues']} issues · {report['linked']} links · "
               f"{len(report['health']['ultraCurrent'])} Ultra matches · {len(issues)} alerts")
    print(summary)
    if os.getenv('GITHUB_STEP_SUMMARY'):
        with open(os.environ['GITHUB_STEP_SUMMARY'], 'a') as out:
            print(summary, file=out)
            for issue in issues:
                print('- '+str(issue).replace('\n',' '), file=out)
    # Only verification errors fail the check. Reviews are delivered separately.
    if issues:
        print('Review requested. See the job summary, report.json and crossover-review.json.')
