"""Review and quality rules shared by incremental and full catalog builds."""
import collections
from datetime import date
import hashlib
import json


def require(condition, reason):
    if not condition:
        raise ValueError(reason)


def decisions(entries):
    latest = {}
    for row in entries:
        ident = row['id']
        date.fromisoformat(row['date'])
        require(row['decision'] in ('link', 'watch') and row['reason'].strip()
                and bool(row.get('url')) == (row['decision'] == 'link'), 'Invalid link decision '+ident)
        require(ident not in latest or latest[ident]['date'] <= row['date'], 'Decision order '+ident)
        latest[ident] = row
    return latest


def resolve(item, reviews, matches, used):
    """Reviewed gaps never silently acquire a guessed link."""
    review = reviews.get(item['id'])
    if review:
        require(all(item[k] == review[k] for k in ('lunar','series','number')),
                'Reviewed identity changed: '+item['id'])
        if review['decision'] == 'link':
            require(item.get('url',review['url']) == review['url'], 'Conflicting link '+item['id'])
            item['url'] = review['url']
    elif not item.get('url') and len(matches) == 1 and matches[0] not in used:
        item['url'] = matches[0]
    if item.get('url'):
        used.add(item['url'])


def compatible(old, items):
    current = {i['id']: i for i in items}
    for row in old:
        nxt = current.get(row['id'])
        require(nxt is not None, 'Missing previous ID '+row['id'])
        require(all(row.get(k) == nxt.get(k) for k in ('lunar','number')), 'Identity drift '+row['id'])
        if row.get('url'):
            require(nxt.get('url','').split('/')[-1].lower() == row['url'].split('/')[-1].lower(),
                    'Published UUID changed '+row['id'])
        else:
            require((row['series'].lower(),row['print']) == (nxt['series'].lower(),nxt['print']),
                    'Unlinked release changed '+row['id'])
        require(nxt.get('confirmed','') >= row.get('confirmed',''), 'Ultra date regression '+row['id'])


def observe(items, ultra):
    """Collection membership is evidence of observation, not the on-sale date."""
    slugs = set(ultra['slugs'])
    observed = set()
    for item in items:
        if item.get('url'):
            slug, uid = item['url'].split('/')[-2:]
            if slug in slugs:
                if 'ids' in ultra:
                    require(ultra['ids'].get(slug) == uid, 'Ultra UUID mismatch '+slug)
                item['confirmed'] = ultra['date']
                observed.add(item['id'])
    return observed


def health(items, report, reviews, previous, candidates):
    cutoff = date.fromisoformat(report['through'])
    checked = date.fromisoformat(report['ultraChecked'])
    require(checked == cutoff, 'Stale Ultra collection')
    require(set(reviews) <= {i['id'] for i in items}, 'Orphan link decision')
    pending, watching, review, seen = [], [], [], {}
    prior = previous.get('health', {}).get('ultraHistory', {})
    for item in items:
        ident = item['id']
        published = date.fromisoformat(item['print'])
        require(published <= cutoff, 'Future print issue '+ident)
        if not item.get('url'):
            if ident in reviews and not candidates.get(ident):
                watching.append(ident)
            elif candidates.get(ident) or (cutoff-published).days >= 30:
                review.append(dict(id=ident, title=item['series']+' #'+item['number'],
                                   candidates=sorted(set(candidates.get(ident, [])))))
            else:
                pending.append(ident)
        if item.get('confirmed'):
            last = item['confirmed']
            first = prior.get(ident, {}).get('firstSeen', last)
            require(item.get('url') and date.fromisoformat(first) <= date.fromisoformat(last) <= checked,
                    'Invalid Ultra observation '+ident)
            seen[ident] = dict(firstSeen=first, lastSeen=last)
    require(set(prior) <= set(seen), 'Lost Ultra history')
    active = sorted(k for k,v in seen.items() if v['lastSeen'] == str(checked))
    require(active, 'Empty Ultra match set')
    warnings = []
    old_active = previous.get('health',{}).get('ultraCurrent', [])
    if old_active and len(active)*2 < len(old_active):
        warnings.append('Ultra matches fell by more than half')
    if active == old_active and previous.get('ultraChecked') != str(checked):
        warnings.append('Ultra results unchanged since previous snapshot')
    if len(report['ultraUnmatched']) > len(active):
        warnings.append('More unmatched Ultra entries than matches')
    if any(0 < count < 3 for w,count in report['weeks'].items() if w == str(cutoff)):
        warnings.append('Unusually small release week')
    return dict(pending=pending, watching=watching, review=review, warnings=warnings,
                ultraCurrent=active, ultraHistory=seen)


def digest(items):
    return hashlib.sha256((json.dumps(items,indent=2,ensure_ascii=False)+'\n').encode()).hexdigest()
