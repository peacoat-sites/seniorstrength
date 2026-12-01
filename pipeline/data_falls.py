"""Older-adult fall deaths and falls by state from CDC (NVSS via CDC falls data, BRFSS via Healthy Aging data). Writes data/senior_falls.json.
Usage: python pipeline/data_falls.py"""
import gzip, json, urllib.parse, urllib.request
from datetime import date
from pathlib import Path

H = {'User-Agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36',
     'Accept': 'application/json,*/*;q=0.8', 'Accept-Language': 'en-US,en;q=0.9', 'Accept-Encoding': 'gzip, deflate',
     'Sec-Fetch-Dest': 'document', 'Sec-Fetch-Mode': 'navigate', 'Sec-Fetch-Site': 'none'}
MAP = 'https://www.cdc.gov/falls/modules/maps/deaths-from-falls-{y}.json'
SODA = 'https://data.cdc.gov/resource/hfr9-rurv.json?'
QF = 'Percentage of older adults who have fallen and sustained an injury within last year'
QI = 'Percentage of older adults who have not had any leisure time physical activity in the past month'


def get(url):
    b = urllib.request.urlopen(urllib.request.Request(url, headers=H), timeout=120).read()
    return json.loads(gzip.decompress(b) if b[:2] == bytes([31, 139]) else b)


def brfss(q):
    yr = get(SODA + urllib.parse.urlencode({'$select': 'max(yearstart)', '$where': f"question='{q}'"}))[0]['max_yearstart']
    rs = get(SODA + urllib.parse.urlencode({'$where': f"question='{q}' and yearstart='{yr}' and stratification1='65 years or older' and stratificationcategory2 is null", '$limit': 500}))
    return int(yr), {('United States' if r['locationabbr'] == 'US' else r['locationdesc']): float(r['data_value']) for r in rs if r.get('data_value')}


CACHE = Path('pipeline/cache/cdc_fall_deaths.json')
m, errs = None, []
for y in range(date.today().year, date.today().year - 5, -1):
    try:
        m = get(MAP.format(y=y))
        break
    except Exception as e:
        errs.append(f'{y}: {e}')
if m:
    CACHE.parent.mkdir(parents=True, exist_ok=True)
    CACHE.write_text(json.dumps({'data': m['data']}), encoding='utf-8')
else:
    # cdc.gov blocks some cloud runner IPs; fall deaths only change yearly, so reuse the last copy fetched from a normal connection
    print('::warning::CDC fall death file unreachable (' + '; '.join(errs[-2:]) + '), using pipeline/cache copy')
    m = json.loads(CACHE.read_text(encoding='utf-8'))
d = {}
for r in m['data']:
    d.setdefault(int(r['Year']), {})[r['Location']] = (float(r['Age Adjusted Rate per 100,000']), int(str(r['Number of Deaths']).replace(',', '')))
Y, B = max(d), min(d)
assert len(d[Y]) >= 50, len(d[Y])
fy, fall = brfss(QF)
iy, inact = brfss(QI)
rows = []
for st, (rate, n) in d[Y].items():
    b = d[B].get(st)
    rows.append(dict(state=st, deaths=n, rate=rate, chg=(rate / b[0] - 1) if b and b[0] else None, fall=fall.get(st), inact=inact.get(st)))
rows.sort(key=lambda r: -r['rate'])
T = sum(r['deaths'] for r in rows)
TB = sum(v[1] for v in d[B].values())
up = [r for r in rows if r['chg'] is not None and r['chg'] > 0]
lst = lambda rs: ', '.join(r['state'] + ' (' + f"{r['rate']:.1f}" + ')' for r in rs)
us_f, us_i = fall.get('United States'), inact.get('United States')
findings = [
    f"{T:,} adults 65 and older died from falls in {Y}, up {(T / TB - 1) * 100:.0f}% from {TB:,} in {B}." if T > TB else f"{T:,} adults 65 and older died from falls in {Y}, compared with {TB:,} in {B}.",
    f"Highest fall death rates per 100,000 older adults (age-adjusted): {lst(rows[:3])}. Lowest: {lst(rows[-3:][::-1])}.",
    f"The fall death rate for older adults rose in {len(up)} of {len(rows)} places (the 50 states and DC) between {B} and {Y}." if len(rows) == 51 else f"The fall death rate for older adults rose in {len(up)} of {len(rows)} states between {B} and {Y}.",
]
if us_f:
    findings.append(f"In CDC's {fy} survey, {us_f:.1f}% of adults 65 and older said they had fallen and been injured in the past year, about 1 in {round(100 / us_f)}. State rates ranged from {min(v for k, v in fall.items() if k in d[Y]):.1f}% to {max(v for k, v in fall.items() if k in d[Y]):.1f}%.")
if us_i:
    findings.append(f"{us_i:.1f}% of adults 65 and older reported no leisure-time physical activity in the past month ({iy}). CDC lists lower-body weakness and balance problems among the fall risk factors that can be changed.")
out = {
    'title': f'Older Adult Fall Deaths by State, {Y}',
    'as_of': f'CDC fall death data for {B}-{Y} and BRFSS {fy}/{iy}, retrieved {date.today().isoformat()}',
    'source': 'CDC National Center for Health Statistics (fall deaths) and CDC Behavioral Risk Factor Surveillance System via the Healthy Aging Data Portal',
    'source_url': 'https://www.cdc.gov/falls/data-research/index.html',
    'findings': findings,
    'bars': {'title': f'Highest fall death rates for adults 65+, {Y} (per 100,000, age-adjusted)', 'items': [{'label': r['state'], 'value': r['rate'], 'display': f"{r['rate']:.1f}"} for r in rows[:12]]},
    'note': (f'Fall deaths and rates cover adults 65 and older and come from death certificates (CDC WONDER, as published on CDC\'s older adult falls data page). Rates are age-adjusted per 100,000 residents 65 and older, '
             f'so states with older populations are not penalized. The fall-injury and inactivity columns are self-reported shares of adults 65 and older from CDC\'s Behavioral Risk Factor Surveillance System ({fy} and {iy}, '
             'the latest years published for those questions). Differences between states partly reflect how deaths are coded on death certificates.'),
    'search_placeholder': 'Search your state…',
    'columns': [{'key': 'state', 'label': 'State', 'primary': True}, {'key': 'deaths', 'label': f'Fall deaths {Y}'}, {'key': 'rate', 'label': 'Deaths per 100k (65+)'},
                {'key': 'chg', 'label': f'Rate change since {B}'}, {'key': 'fall', 'label': f'Fell and injured ({fy})'}, {'key': 'inact', 'label': f'No exercise ({iy})'}],
    'rows': [{'state': r['state'], 'deaths': f"{r['deaths']:,}", 'rate': f"{r['rate']:.1f}", 'chg': f"{r['chg'] * 100:+.0f}%" if r['chg'] is not None else '',
              'fall': f"{r['fall']:.1f}%" if r['fall'] is not None else 'n/a', 'inact': f"{r['inact']:.1f}%" if r['inact'] is not None else 'n/a'} for r in rows],
}
Path('data/senior_falls.json').write_text(json.dumps(out, indent=1, ensure_ascii=False), encoding='utf-8')
print('\n'.join(findings)); print(len(rows), 'states', 'fall n', len(fall), 'inact n', len(inact))
