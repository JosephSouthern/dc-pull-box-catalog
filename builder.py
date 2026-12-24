"""Build a SwiftData-compatible catalog from public distributor and publisher records."""
import argparse
import collections
import json
import re
import uuid
import reliability as quality
from sources import CACHE, ROOT, START, DAY, collect, dates, dt, fetch, get, ET

EMPTY_WEEKS = {'2025-12-31': 'https://comicbookclublive.com/2025/12/01/top-11-dc-comics-for-december-2025/'}
APP = ROOT / 'catalog.json'
DCUI = 'https://www.dcuniverseinfinite.com'
ULTRA = DCUI + '/collections/new-to-read-dcu-row-ultra'
LINK = re.compile(r'https://www\.dcuniverseinfinite\.com/comics/book/([\w-]+)/([0-9a-f-]{36})')
EXCLUDE = re.compile(r'\b(?:PRINTING|PTG|BUNDLE[S]?|GIANT SIZED SPECIAL EDITION|FACSIMILE|NOIR EDITION|BLANK SKETCH EDITION|POSTER|SAMPLER|ASHCAN|REPRINT|FOIL EDITION|TP|HC|OMNIBUS|DISPLAY|PROMO|PREVIEW|PACK OF|TRADING CARD|COMIC BOX)\b')
NAMES = json.loads((ROOT/'names.json').read_text())
SEED = json.loads((ROOT/'seed.json').read_text())

def write(path, obj):
    tmp = path.with_suffix('.tmp')
    tmp.write_text(json.dumps(obj,indent=2,ensure_ascii=False)+'\n')
    tmp.replace(path)

def norm(name):
    name = re.sub(r'\(\d{4}\)', '', name.lower()).replace('&',' and ')
    return re.sub('[^a-z0-9]', '', re.sub(r'^(the[ -])|\band\b', '', name))

def pretty(raw):
    if raw.startswith('DCS ') and raw not in NAMES:
        return 'DC’s ' + pretty(raw[4:])
    if raw in NAMES:
        return NAMES[raw]
    words = raw.title().split()
    for i,w in enumerate(words):
        if w.upper() in ['DC','DCU','JSA','JLA','GCPD','NYC','II','III','IV','DCX','AEW','WWE','USA','MAD','JL','DCGO','GL','TMNT','FCBD']:
            words[i] = w.upper()
        elif i and w in ['Of','The','With','To','And','In','By','On','For','At','A','From']:
            words[i] = w.lower()
    return ' '.join(words).replace('Worlds Finest',"World’s Finest")

def line(name):
    for pattern,label in [
        ('^ABSOLUTE (?!POWER(?: |$))','Absolute Universe'),
        ('^DC HORROR|CREATURE COMMANDOS','DC Horror'),
        ('^MILESTONE|^STATIC |^SHADOW CABINET','Milestone'),
        ('BLEEDING HEARTS|^VERTIGO|^DC VERTIGO|^100 BULLETS|^THE PERIL OF THE BRUTAL DARK|^PERIL OF THE BRUTAL DARK|^END OF LIFE|^NECRETACEOUS|^FANATIC|CRYING DOLL|WALKING SHADOW|^BLACK TOWER|^FABLES','Vertigo'),
        ('BLACK LABEL|NICE HOUSE BY THE SEA|PLASTIC MAN NO MORE|BATMAN FULL MOON|JENNY SPARKS|BATMAN GARGOYLE OF GOTHAM|BATMAN CITY OF MADNESS|PEACEMAKER TRIES HARD|BATMAN THE BARBARIAN|SUPERMAN THE KRYPTONITE SPECTRUM|HELLBLAZER|SUPERMAN THE LAST DAYS OF LEX LUTHOR|RESURRECTION MAN QUANTUM KARMA','DC Black Label'),
        ('SCOOBY|LOONEY TUNES|TEEN TITANS GO|MY ADVENTURES WITH SUPERMAN|BATMAN AND ROBIN AND HOWARD|SUPER-PETS|TINY TITANS','All Ages'),
        ('^MAD MAGAZINE','MAD'),
        ('MULTIVERSUS|GODZILLA|KONG|SONIC|^RWBY|^THUNDERCATS|^MORTAL KOMBAT|^BATMAN [X/]+ DEADPOOL|^DC X','Licensed')
    ]:
        if re.search(pattern,name):
            return label
    return 'DC'

def refresh_links(today):
    index = ET.fromstring(get(DCUI+'/sitemap.xml'))
    pages = [node.text for node in index.findall('.//{*}loc') if re.fullmatch(re.escape(DCUI)+r'/sitemap-book-\d+\.xml',node.text)]
    if not pages:
        raise ValueError('No DCUI book sitemaps')
    books = {}
    for page in pages:
        data = ET.fromstring(get(page))
        for node in data.findall('.//{*}loc'):
            match = LINK.fullmatch(node.text)
            if match:
                books[match[1]] = node.text
    if len(books) < 10000:
        raise ValueError('Incomplete DCUI index')
    write(CACHE/'links.json',books)
    html = get(ULTRA).decode()
    pairs = re.findall(r'/comics/book/([\w-]+)/([0-9a-f-]{36})/new-to-read-dcu-row-ultra',html)
    ids = dict(pairs)
    quality.require(len(set(pairs)) == len(ids), 'Ambiguous Ultra slug')
    slugs = list(ids)
    if not slugs:
        raise ValueError('Ultra collection format changed')
    write(CACHE/'ultra.json',dict(date=str(today),slugs=slugs,ids=ids))

def obsolete_run(slug):
    # This 2016 volume ended before our first week. Never extend the legacy
    # #68/#69 mislinks or use them to infer a new issue's identity.
    return slug.startswith('harley-quinn-2016-')


def index_links(books):
    links = collections.defaultdict(list)
    for slug,url in books.items():
        if obsolete_run(slug):
            continue
        m = re.fullmatch(r'(.+?)-((?:19|20)\d\d)(?:-20\d\d)?-(\d+)(?:-[a-f0-9]{5})?',slug)
        if m:
            links[norm(m[1]),m[3]].append((int(m[2]),url))
            # Specials like DC Pride 2025 may include a year in both name and run.
            parts = slug.rsplit('-',2)
            if parts[1].isdigit() and len(parts[1])==4 and parts[0] != m[1]:
                links[norm(parts[0]),m[3]].append((int(parts[1]),url))
    return links

def candidates(today):
    seen = set()
    for path in sorted(CACHE.glob('20??-??-??.json')):
        day = dt.date.fromisoformat(path.stem)
        if not START <= day <= today:
            continue
        table = json.loads(path.read_text())
        for row in table['dc']:
            if dt.datetime.strptime(row['H'],'%m/%d/%Y').date()!=day:
                raise ValueError(f'Wrong date in {path}')
            title = ' '.join(row['B'].upper().split())
            if row['A']=='0225DC197':
                # Lunar listed this new FCBD prelude as a retailer bundle.
                title = 'DC ALL IN 2025 FCBD SPECIAL EDITION #1'
            m = re.match(r'(.+?)\s*#(\d+)(.*)',title)
            if not m or EXCLUDE.search(title):
                continue
            raw,num,suffix = m.groups()
            if re.search(r' CVR (?!A\b)',suffix) or re.search(r'\bVAR\b',suffix):
                continue
            raw = raw.strip()
            key = (norm(raw),num)
            upc = row.get('I','')[:12]
            identity = (upc or key[0],num)
            if identity in seen:
                continue
            seen.add(identity)
            yield day,raw,num,upc,row['A']

def validate(result):
    for key in ['id','url','lunar']:
        counts = collections.Counter(i[key] for i in result if i.get(key))
        dup = [k for k,n in counts.items() if n>1]
        if dup:
            raise ValueError(f'Duplicate {key}: {dup[:5]}')
    seen = set()
    uuids = set()
    for i in result:
        k = i['series'].lower(), i['number'], i['print']
        if k in seen:
            raise ValueError(f'Duplicate issue {k}')
        seen.add(k)
        if 'url' in i:
            match = LINK.fullmatch(i['url'])
            if not match:
                raise ValueError(i['url'])
            book = uuid.UUID(match[2])
            quality.require(book not in uuids, 'Duplicate issue UUID '+str(book))
            uuids.add(book)

def continuation(item, published, books):
    """Use an exact, recent preceding issue to identify a run beyond the age cutoff."""
    number = int(item['number'])
    if number <= 1:
        return None
    previous = published.get((item['series'], str(number-1)), [])
    day = dt.date.fromisoformat(item['print'])
    stems = set()
    for row in previous:
        if not 0 < (day-dt.date.fromisoformat(row['print'])).days <= 120:
            continue
        match = LINK.fullmatch(row.get('url', ''))
        if match and obsolete_run(match[1]):
            continue
        if match and match[1].endswith('-'+str(number-1)):
            stem = match[1].rsplit('-',1)[0]
            if re.fullmatch(r'.+-(?:19|20)\d{2}',stem) and norm(stem[:-5]) == norm(item['series']):
                stems.add(stem)
    if not stems:
        return None
    # A known run without an indexed successor must not fall back to a different volume.
    if len(stems) != 1:
        return []
    slug = stems.pop()+'-'+str(number)
    return [books[slug]] if slug in books else []


def build(today, partial=False, since=START):
    books = json.loads((CACHE/'links.json').read_text())
    ultra = json.loads((CACHE/'ultra.json').read_text())
    links = index_links(books)
    old = json.loads(APP.read_text())
    if not partial:
        quality.require(len(books) >= 10000, 'Incomplete book index')
        historically_linked = {i['url'] for i in old if i.get('url')}
        retained = historically_linked.intersection(books.values())
        quality.require(len(retained)*100 >= 95*len(historically_linked), 'Book index lost over 5% of known links')
    reviews = quality.decisions(json.loads((ROOT/'link-decisions.json').read_text()))
    previous = json.loads((ROOT/'report.json').read_text())
    published = collections.defaultdict(list)
    for row in old:
        if row.get('url'):
            published[row['series'], row['number']].append(row)
    held = {}
    def resolve(item, options):
        if not item.get('url') and item['id'] not in reviews:
            candidates_in_run = continuation(item, published, books)
            if candidates_in_run is not None:
                options = candidates_in_run
        if item['id'] == 'lunar-1026dc0083':
            # Do not inherit a previous run while waiting for the verified successor.
            successor = books.get('harley-quinn-2021-69')
            options = [successor] if successor and successor in options else []
        quality.resolve(item, reviews, options, used)
        if 'url' not in item:
            if options:
                held[item['id']] = options
            unresolved.append([item['print'],item['series'],item['number'],item['lunar']])
        out.append(item)
    prior = {i['lunar']:i for i in old if i.get('lunar')}
    seed = {(norm(i['series']),i['number']):i for i in SEED}
    out, unresolved, used = [], [], set()
    # Reuse validated history on ephemeral runners. Recheck links even for older issues.
    for record in old:
        if since == START or record['print'] >= str(since):
            continue
        item = dict(record)
        year = int(item['print'][:4])
        options = [u for y,u in links[norm(item['series']),item['number']] if year-1 <= y <= year]
        resolve(item, options)
    for day,raw,num,upc,sku in candidates(today):
        if day < since:
            continue
        name = pretty(raw)
        key = norm(name),num
        original = seed.get(key)
        if original and abs((dt.date.fromisoformat(original['print'])-day).days)>35:
            original = None
        item = dict(id=f'lunar-{sku.lower()}',series=name,number=num,line=line(raw),print=str(day),lunar=sku)
        if 'NICE HOUSE BY THE SEA' in raw and int(num)>=7:
            item['line']='Vertigo'
        if original:
            item.update(original)
            item['print'] = str(day)
        if sku in prior:
            item['id'] = prior[sku]['id']
            for field in ['url','confirmed','event','order','optional','note']:
                if field in prior[sku]:
                    item[field] = prior[sku][field]
        if raw == 'BATMAN' and int(num) < 100 and day.year >= 2025:
            item['series'] = 'Batman (2025)'
        link_key = (norm(raw),num) if raw.startswith('DC HORROR PRESENTS') else key
        choices = sorted((year,url) for year,url in links[link_key] if day.year-40<=year<=day.year)
        allowed_age = 1 if num == '1' else max(3, int(num)//6 + 1)
        options = [url for year,url in choices if day.year-year <= allowed_age]
        if raw=='DC ALL IN 2025 FCBD SPECIAL EDITION':
            item['note'] = 'Optional prelude to Superman Unlimited.'
        resolve(item, options)
    observed = quality.observe(out, ultra)
    order = {i['id']:n for n,i in enumerate(SEED)}
    out.sort(key=lambda i:(i['print'],order.get(i['id'],999),i['series']))
    validate(out)
    by_week = collections.Counter(str(dt.date.fromisoformat(i['print']) + (2-dt.date.fromisoformat(i['print']).weekday())*DAY) for i in out)
    weeks = {str(d):by_week[str(d)] for d in dates(today)}
    missing = set(i['id'] for i in old)-set(i['id'] for i in out)
    report = dict(through=str(today),issues=len(out),linked=len(out)-len(unresolved),weeks=weeks,
                  knownEmpty=EMPTY_WEEKS, ultraChecked=ultra['date'], missingPrevious=sorted(missing),unlinked=unresolved,
                  ultraUnmatched=[s for s in ultra['slugs'] if not any('/'+s+'/' in u for u in used)])
    print(len(out),'issues;',len(unresolved),'unlinked;',len(missing),'missing previous;',sum(n==0 for n in weeks.values()),'empty weeks')
    if partial:
        write(CACHE/'preview-report.json',report)
        write(CACHE/'preview.json',out)
        return
    if missing or any(not count and week not in EMPTY_WEEKS for week,count in weeks.items()) or any(not (CACHE/f'{d}.json').exists() for d in dates(today) if d>=since):
        raise ValueError('Refusing incomplete update. Run a preview to diagnose.')
    if not observed:
        raise ValueError('No Ultra matches')
    quality.require(str(today) >= previous['through'], 'Snapshot date regression')
    quality.compatible(old, out)
    report['health'] = quality.health(out, report, reviews, previous, held)
    from crossovers import apply, ORDER_FILE
    report['crossovers'] = apply(out,json.loads(ORDER_FILE.read_text()))
    report['catalogSHA256'] = quality.digest(out)
    quality.require(sum(weeks.values()) == len(out), 'Incomplete week coverage')
    write(ROOT/'report.json',report)
    write(APP,out)

if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('--offline',action='store_true')
    parser.add_argument('--preview',action='store_true')
    parser.add_argument('--through',type=dt.date.fromisoformat,default=dt.date.today())
    parser.add_argument('--incremental',action='store_true')
    args = parser.parse_args()
    since = START
    if args.incremental:
        last = dt.date.fromisoformat(json.loads((ROOT/'report.json').read_text())['through'])
        since = max(START, last - DAY*((last.weekday()-2)%7 + 14))
    if not args.offline:
        collect(args.through, refresh=True, since=since)
        for d in dates(args.through):
            if d >= since and str(d) not in EMPTY_WEEKS and not json.loads((CACHE/f'{d}.json').read_text())['dc'] and d+DAY<=args.through and not (CACHE/f'{d+DAY}.json').exists():
                fetch(d+DAY)
        refresh_links(args.through)
    build(args.through,args.preview,since)

