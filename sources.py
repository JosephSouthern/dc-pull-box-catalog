import datetime as dt
import json, io, subprocess, zipfile
import xml.etree.ElementTree as ET
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

ROOT = Path(__file__).resolve().parent
CACHE = ROOT / "cache"
START = dt.date(2024, 10, 2)
DAY = dt.timedelta(days=1)

def get(url):
    return subprocess.check_output(["curl","-fsSL","--max-time","360","--retry","2",url])

def url(day):
    return f"https://www.lunardistribution.com/home/productdatafile?release={day.month}/{day.day}/{day.year}"

def rows(data):
    with zipfile.ZipFile(io.BytesIO(data)) as z:
        strings = [''.join(s.itertext()) for s in ET.fromstring(z.read('xl/sharedStrings.xml'))]
        sheet = ET.fromstring(z.read('xl/worksheets/sheet1.xml'))
        for row in sheet.findall('.//{*}row'):
            fields = {}
            for cell in row.findall('{*}c'):
                v = cell.findtext('{*}v')
                if v is not None:
                    fields[cell.get('r')[0]] = strings[int(v)] if cell.get('t') == 's' else v
            yield fields

def fetch(day):
    path = CACHE / (str(day)+'.json')
    data = get(url(day))
    table = list(rows(data))
    if not table or table[0].get('B') != 'Title' or table[0].get('D') != 'Publisher':
        raise ValueError(f"Unexpected Lunar format on {day}")
    dc = [{k:v for k,v in r.items() if k in 'ABDHI'} for r in table[1:] if 'DC COMICS' in r.get('D','').upper()]
    tmp = path.with_suffix('.tmp')
    tmp.write_text(json.dumps(dict(date=str(day),source=url(day),count=len(table)-1,dc=dc),indent=1))
    tmp.replace(path)
    print(day,len(table)-1,len(dc),flush=True)

def dates(today):
    d = START
    while d <= today:
        yield d
        d += DAY*7

def collect(today, refresh=False, since=START):
    CACHE.mkdir(exist_ok=True)
    # Special dates with confirmed new editorial material outside Wednesday.
    days = list(dates(today)) + [d for d in (dt.date(2024,12,26),dt.date(2025,5,3)) if d <= today]
    todo = [d for d in days if d >= since if not (CACHE/(str(d)+'.json')).exists() or (refresh and (today-d).days<21)]
    with ThreadPoolExecutor(max_workers=4) as pool:
        list(pool.map(fetch,todo))

if __name__ == '__main__':
    collect(dt.date.today())

