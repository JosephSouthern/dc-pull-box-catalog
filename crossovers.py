"""Discover DC event checklists, resolve issue identities, and publish spoiler-free orders."""
import collections
import hashlib
import subprocess
import html
import json
import re
from concurrent.futures import ThreadPoolExecutor

from sources import CACHE, ROOT

INDEX = 'https://comicsinorder.com/events'
GUIDE = 'https://comicsinorder.com/dc/'
DC = 'https://www.dcuniverseinfinite.com/collections/'
EXCLUDED = {'all-in-launch', 'summer-of-superman', 'next-level'}  # line launches, not chapter lists
ORDER_FILE = ROOT / 'reading-orders.json'
ROLES = {'core','tie-in','lead-in','prologue','epilogue'}

def key(title):
    title = re.sub(r'\(20\d\d\)', '', title.lower())
    return re.sub('[^a-z0-9]', '', re.sub(r'\b(the|and)\b','',title))

def guides(page):
    return sorted(set(re.findall(r'data-publisher="dc"[^>]*data-era="[^"]*dc-all-in[^"]*"[^>]*>\s*<a[^>]*href="/dc/([a-z0-9-]+)"', page)) - EXCLUDED)

def steps(page):
    pattern = r'class="role role-([a-z-]+)"[^>]*>[^<]+</span>.*?<h3[^>]*>(.*?)</h3>'
    return [(role,html.unescape(re.sub('<[^>]*>','',name))) for role,name in re.findall(pattern,page,re.S)]

def resolve(title, items):
    # Don't guess between reboots or special editions.
    title = title.replace("World's Finest Annual #2025","World's Finest 2025 Annual #1")
    title = title.replace("Absolute Wonder Woman 2026 Annual","Absolute Wonder Woman Annual 2026")
    title = title.replace("Superman Annual #2026","Superman Annual Year One Thousand #1")
    match = re.fullmatch(r'(.+?) #(\d+)(?:[–-](\d+))?(?: \(20\d\d\))?',title)
    if not match:
        return []
    name,lo,hi = match.groups()
    if not 0 <= int(hi or lo)-int(lo) <= 80:
        return []
    result = []
    for n in range(int(lo),int(hi or lo)+1):
        found = [i for i in items if i['number']==str(n) and key(i['series'])==key(name)]
        if len(found)!=1:
            return []
        result.append(found[0]['id'])
    return result

def collection(page, items):
    by_uuid = {i['url'].split('/')[-1]:i['id'] for i in items if i.get('url')}
    links = re.findall(r'href="/comics/book/[^/"]+/([a-f0-9-]{36})',page)
    return list(dict.fromkeys(by_uuid[u] for u in links if u in by_uuid))

def parse_guide(page, items):
    matches, unknown = [], []
    for role,title in steps(page):
        if role == 'related':
            continue
        ids = resolve(title,items)
        if not ids or role not in ROLES:
            unknown.append(title)
        else:
            matches.extend([[i,role] for i in ids])
    return matches,unknown

def tags(items, directory):
    by_code = {i.get('lunar'):i['id'] for i in items}
    result = collections.defaultdict(set)
    for path in directory.glob('20??-??-??.json'):
        for row in json.loads(path.read_text())['dc']:
            if row['A'] not in by_code:
                continue
            for label in re.findall(r'\(([^)]+)\)', row['B'].upper()):
                if label in {'MR','NET','ONE SHOT','ONE-SHOT','RES','PAID','FREE'} or re.search(r'^(OF |#|\d)',label):
                    continue
                result[label].add(by_code[row['A']])
    return result

def fetch_page(url):
    return subprocess.check_output(['curl','-fsSL','--max-time','15',url], timeout=20)

def guide_signature(chapters):
    return hashlib.sha256(json.dumps(chapters).encode()).hexdigest()

def reviewed_exclusions(items, orders, decisions):
    """Replay the editorial log in file order. Later decisions supersede earlier ones."""
    from datetime import date
    events = {o['name']:dict(o['chapters']) for o in orders if 'name' in o}
    ids = {i['id'] for i in items}
    latest = {}
    for row in decisions:
        date.fromisoformat(row['date'])
        event, issue = row['event'], row['issue']
        if (event not in events or issue not in ids or not row['reason'].strip()
                or row['decision'] not in ('approve', 'exclude')):
            raise ValueError(f'Invalid review decision for {event}, {issue}')
        latest[event,issue] = row['decision']
    excluded = collections.defaultdict(set)
    for (event,issue), decision in latest.items():
        if (issue in events[event]) != (decision == 'approve'):
            raise ValueError(f'Review conflicts with reading order for {event}, {issue}')
        if decision == 'exclude':
            excluded[event].add(issue)
    return excluded

def discover(items, orders, download=fetch_page, directory=CACHE, previous=None, decisions=()):
    """An outage must not remove reviewed chapters or stop the weekly issue feed."""
    warnings, proposals = [], {}
    def read(url):
        try:
            return download(url).decode('utf-8')
        except Exception:
            return ''
    excluded = reviewed_exclusions(items, orders, decisions)
    slugs = guides(read(INDEX))
    if not slugs:
        warnings.append('Reading guide index unavailable or changed')
    known = {o['guide']:o for o in orders if o.get('guide')}
    pages = sorted(set(slugs)|set(known))
    urls = [GUIDE+s for s in pages] + [DC+o['collection'] for o in orders if o.get('collection')]
    with ThreadPoolExecutor(max_workers=3) as pool:
        results = dict(zip(urls,pool.map(read,urls)))
    labels = tags(items,directory)
    # Incremental runners only fetch recent weeks. Keep older unmatched distributor
    # tags until assigned, or explicitly removed during editorial review.
    for name,proposal in (previous or {}).items():
        if name.startswith('Lunar: '):
            labels[name[7:]].update(set(proposal['additional']) & {i['id'] for i in items})
    lookup = {i['id']:i for i in items}
    for slug in pages:
        chapters, unknown = parse_guide(results[GUIDE+slug],items)
        if not chapters:
            warnings.append('Guide unavailable or unmatched: '+slug)
            continue
        if slug in known:
            reviewed = known[slug]
            blocked = excluded[reviewed['name']]
            chapters = [c for c in chapters if c[0] not in blocked]
            if not chapters:
                continue
            seen = {i for i,r in reviewed['chapters']}
            additions = [c for c in chapters if c[0] not in seen]
            changed = reviewed.get('guideSignature',guide_signature(chapters)) != guide_signature(chapters)
            if changed:
                proposals[slug] = dict(source=GUIDE+slug,proposed=chapters,unmatched=unknown,
                                       reason='Guide sequence, identities or roles changed',
                                       guideSignature=guide_signature(chapters))
            elif additions or unknown:
                proposals[slug] = dict(source=GUIDE+slug,additional=additions,unmatched=unknown)
            continue
        # A new guide may group issues by title. Require independent order evidence
        # before any of these can affect a user's skipped series.
        proposals[slug] = dict(source=GUIDE+slug,proposed=chapters,unmatched=unknown)
    for order in orders:
        blocked = excluded[order.get('name')]
        if order.get('collection'):
            remote = collection(results[DC+order['collection']],items)
            if not remote:
                warnings.append('Collection unavailable or unmatched: '+order['collection'])
            else:
                extra = [i for i in remote if i not in blocked and i not in {c[0] for c in order['chapters']}]
                if extra:
                    proposals[order['collection']] = dict(source=DC+order['collection'],additional=extra)
        # A reviewed, numbered continuation is published only after it ships.
        for expected in order.get('upcoming',[]):
            ids = resolve(expected,items)
            if not ids:
                break
            if ids[0] in blocked:
                break
            if ids[0] not in labels.get(order['label'],set()):
                warnings.append('Confirm event label for '+expected)
                break
            if ids[0] not in {c[0] for c in order['chapters']}:
                order['chapters'].append([ids[0],'core'])
        if order.get('upcoming'):
            order['upcoming'] = [t for t in order['upcoming'] if not set(resolve(t,items)) & {c[0] for c in order['chapters']}]
    for label,ids in sorted(labels.items()):
        assigned = {i for o in orders if o.get('label')==label for i,r in o['chapters']}
        for o in orders:
            if o.get('label') == label:
                assigned.update(excluded[o.get('name')])
        extra = sorted(ids-assigned)
        if extra and (assigned or len({lookup[i]['series'] for i in ids})>1 or ' ' in label):
            proposals['Lunar: '+label] = dict(additional=extra)
    return dict(warnings=warnings,review=proposals)

def apply(items, orders):
    by_id = {i['id']:i for i in items}
    memberships = collections.defaultdict(list)
    names = set()
    for event in orders:
        name = event['name']
        if name in names or not event['sources'] or not any(r=='core' for _,r in event['chapters']):
            raise ValueError('Invalid event '+name)
        names.add(name)
        seen = set()
        for pos,(ident,role) in enumerate(event['chapters'],1):
            if ident not in by_id or ident in seen or role not in ROLES:
                raise ValueError(f'{name}: invalid chapter {ident} ({role})')
            seen.add(ident)
            memberships[ident].append(dict(event=name,order=pos,optional=role!='core',role=role))
    for item in items:
        for field in ('event','order','optional','role','alsoIn'):
            item.pop(field,None)
        chapters = sorted(memberships.get(item['id'],[]),key=lambda c:c['optional'])
        if chapters:
            item.update(chapters[0])
            if len(chapters)>1:
                item['alsoIn'] = chapters[1:]
    return dict(events=len(orders),issues=len(memberships),
                required=sum(r=='core' for o in orders for i,r in o['chapters']),
                optional=sum(r!='core' for o in orders for i,r in o['chapters']))

def publish(refresh=False):
    from builder import APP,write,validate
    items = json.loads(APP.read_text())
    orders = json.loads(ORDER_FILE.read_text())
    review_file = ROOT/'crossover-review.json'
    previous = json.loads(review_file.read_text())['review'] if review_file.exists() else {}
    decisions = json.loads((ROOT/'review-decisions.json').read_text())
    review = discover(items,orders,previous=previous,decisions=decisions) if refresh else {}
    reviewed_exclusions(items,orders,decisions)
    summary = apply(items,orders)
    validate(items)
    report = json.loads((ROOT/'report.json').read_text())
    report['crossovers'] = summary
    from reliability import digest
    report['catalogSHA256'] = digest(items)
    write(APP,items)
    write(ORDER_FILE,orders)
    write(ROOT/'report.json',report)
    if refresh:
        write(ROOT/'crossover-review.json',review)
        print('Crossover source warnings:',review['warnings'],'Review:',list(review['review']))
    print(summary)

if __name__=='__main__':
    publish(refresh=True)

