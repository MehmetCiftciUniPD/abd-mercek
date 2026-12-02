"""Optional data from the keyed APIs in the Quant Science list.

Every provider runs only when its key is in the environment (GitHub
repository secrets in Actions); with no keys this script writes an empty
data/extras.json and exits cleanly. Calls stay inside each free tier.

What each one is used for:
- Second-source closing prices, to cross-check Yahoo (health.py flags a
  difference above 1% on the same date):
  POLYGON_API_KEY (Massive/Polygon grouped daily bars, one call for every
  US stock), ALPACA_API_KEY_ID + ALPACA_API_SECRET_KEY (IEX snapshots,
  batched), MARKETSTACK_API_KEY (one batched EOD call; the free tier allows
  100 calls a month), TIINGO_API_KEY, TWELVEDATA_API_KEY and
  ALPHAVANTAGE_API_KEY (largest members only, for their per-minute or
  per-day limits).
- FINNHUB_API_KEY: company news and analyst recommendation trends for the
  largest members.
- ALPHAVANTAGE_API_KEY: one market-wide news sentiment call.
- NASDAQ_DATA_LINK_API_KEY + NASDAQ_DATASETS (comma-separated codes such as
  "FRED/GDP"): latest value of each dataset.

Interactive Brokers (IBApi) and Tradier need a logged-in brokerage session
or account, so they are not run on GitHub Actions; see README.
"""
import json
import os
import time
import urllib.parse
import urllib.request
from datetime import date, timedelta

from common import clean, load, now_iso, save, envelope

UA = {'User-Agent': 'abd-mercek/1.0'}


def get(url, params=None, headers=None, timeout=40):
    if params:
        url += ('&' if '?' in url else '?') + urllib.parse.urlencode(params)
    req = urllib.request.Request(url, headers={**UA, **(headers or {})})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return json.loads(r.read().decode())


def largest(n):
    fund = (load('fundamentals.json') or {}).get('companies', {})
    caps = {s: (r.get('info') or {}).get('marketCap') or 0 for s, r in fund.items()}
    if not caps:
        prices = load('prices.json')['companies']
        caps = {s: p.get('adv') or 0 for s, p in prices.items()}
    return [s for s, _ in sorted(caps.items(), key=lambda x: -x[1])[:n]]


def yahoo(sym):
    return sym.replace('.', '-')


def polygon(key, members):
    base = os.environ.get('POLYGON_BASE_URL', 'https://api.polygon.io')
    day = date.fromisoformat(load('prices.json')['asOf'])
    for back in range(5):
        d = (day - timedelta(days=back)).isoformat()
        js = get(f'{base}/v2/aggs/grouped/locale/us/market/stocks/{d}', {'adjusted': 'true', 'apiKey': key})
        if js.get('results'):
            want = set(members)
            return {r['T']: {'d': d, 'c': r['c']} for r in js['results'] if r['T'] in want}
    return {}


def alpaca(key, secret, members):
    out = {}
    for i in range(0, len(members), 200):
        chunk = members[i:i + 200]
        js = get('https://data.alpaca.markets/v2/stocks/snapshots', {'symbols': ','.join(chunk), 'feed': 'iex'},
                 {'APCA-API-KEY-ID': key, 'APCA-API-SECRET-KEY': secret})
        for s, snap in js.items():
            bar = snap.get('dailyBar') or {}
            if bar.get('c'):
                out[s] = {'d': bar['t'][:10], 'c': bar['c']}
    return out


def marketstack(key, members):
    js = get('https://api.marketstack.com/v1/eod/latest', {'access_key': key, 'symbols': ','.join(members[:100])})
    return {r['symbol']: {'d': r['date'][:10], 'c': r['close']} for r in js.get('data', [])}


def tiingo(key, members):
    out = {}
    for s in members:
        js = get(f'https://api.tiingo.com/tiingo/daily/{yahoo(s)}/prices', headers={'Authorization': f'Token {key}'})
        if js:
            out[s] = {'d': js[-1]['date'][:10], 'c': js[-1]['close']}
    return out


def twelvedata(key, members):
    out = {}
    for i in range(0, len(members), 8):  # 8 credits a minute on the free tier
        chunk = members[i:i + 8]
        js = get('https://api.twelvedata.com/eod', {'symbol': ','.join(chunk), 'apikey': key})
        rows = js if len(chunk) > 1 else {chunk[0]: js}
        for s, r in rows.items():
            if isinstance(r, dict) and r.get('close'):
                out[s] = {'d': r['datetime'][:10], 'c': float(r['close'])}
        if i + 8 < len(members):
            time.sleep(62)
    return out


def alphavantage_quotes(key, members):
    out = {}
    for s in members:  # 25 calls a day on the free tier
        q = get('https://www.alphavantage.co/query', {'function': 'GLOBAL_QUOTE', 'symbol': s, 'apikey': key}).get('Global Quote') or {}
        if q.get('05. price'):
            out[s] = {'d': q['07. latest trading day'], 'c': float(q['05. price'])}
        time.sleep(13)
    return out


def alphavantage_sentiment(key):
    js = get('https://www.alphavantage.co/query', {'function': 'NEWS_SENTIMENT', 'topics': 'financial_markets', 'limit': 50, 'apikey': key})
    items = []
    for a in js.get('feed', [])[:50]:
        items.append({'t': a.get('title'), 'u': a.get('url'), 'src': a.get('source'), 'd': a.get('time_published'),
                      's': clean(a.get('overall_sentiment_score'), 3), 'lab': a.get('overall_sentiment_label'),
                      'tickers': [x['ticker'] for x in a.get('ticker_sentiment', [])][:6]})
    return items


def finnhub(key, members):
    news, trends = {}, {}
    today = date.today()
    for s in members:  # 60 calls a minute on the free tier; two per symbol
        try:
            rows = get('https://finnhub.io/api/v1/company-news', {'symbol': s, 'from': (today - timedelta(days=7)).isoformat(), 'to': today.isoformat(), 'token': key})
            news[s] = [{'t': r['headline'], 'u': r['url'], 'src': r['source'], 'd': date.fromtimestamp(r['datetime']).isoformat()}
                       for r in rows[:6]]
            rec = get('https://finnhub.io/api/v1/stock/recommendation', {'symbol': s, 'token': key})
            if rec:
                trends[s] = [{k: r.get(k) for k in ('period', 'strongBuy', 'buy', 'hold', 'sell', 'strongSell')} for r in rec[:4]]
        except Exception as e:
            news.setdefault(s, [])
            print('finnhub', s, str(e)[:80])
        time.sleep(1.1)
    return news, trends


def nasdaq(key, codes):
    out = {}
    for code in codes:
        js = get(f'https://data.nasdaq.com/api/v3/datasets/{code}.json', {'rows': 1, 'api_key': key})['dataset']
        out[code] = {'name': js.get('name'), 'columns': js.get('column_names'), 'row': (js.get('data') or [None])[0]}
    return out


def main():
    env = os.environ.get
    members = [m['symbol'] for m in load('universe.json')['members']]
    top20, top60 = largest(20), largest(60)
    extras = {'retrieved': now_iso(), 'closes': {}, 'providers': {}, 'news': {}, 'trends': {}, 'sentiment': [], 'datasets': {}}

    def run(name, fn, *a):
        try:
            res = fn(*a)
            extras['providers'][name] = {'ok': True, 'count': len(res)}
            return res
        except Exception as e:
            extras['providers'][name] = {'ok': False, 'error': str(e)[:200]}
            print(name, 'failed:', str(e)[:120])
            return None

    jobs = [('Polygon/Massive', 'POLYGON_API_KEY', lambda k: polygon(k, members)),
            ('Alpaca', 'ALPACA_API_KEY_ID', lambda k: alpaca(k, env('ALPACA_API_SECRET_KEY', ''), members)),
            ('marketstack', 'MARKETSTACK_API_KEY', lambda k: marketstack(k, top60)),
            ('Tiingo', 'TIINGO_API_KEY', lambda k: tiingo(k, top20)),
            ('Twelve Data', 'TWELVEDATA_API_KEY', lambda k: twelvedata(k, top20[:16])),
            ('Alpha Vantage', 'ALPHAVANTAGE_API_KEY', lambda k: alphavantage_quotes(k, top20[:10]))]
    for name, var, fn in jobs:
        if env(var):
            res = run(name, fn, env(var))
            if res:
                extras['closes'][name] = res
    if env('FINNHUB_API_KEY'):
        res = run('Finnhub', finnhub, env('FINNHUB_API_KEY'), top60)
        if res:
            extras['news'], extras['trends'] = res
    if env('ALPHAVANTAGE_API_KEY'):
        extras['sentiment'] = run('Alpha Vantage haber duyarlılığı', alphavantage_sentiment, env('ALPHAVANTAGE_API_KEY')) or []
    if env('NASDAQ_DATA_LINK_API_KEY') and env('NASDAQ_DATASETS'):
        codes = [c.strip() for c in env('NASDAQ_DATASETS').split(',') if c.strip()]
        extras['datasets'] = run('Nasdaq Data Link', nasdaq, env('NASDAQ_DATA_LINK_API_KEY'), codes) or {}
    if not extras['providers']:
        print('Anahtar tanımlı değil; yalnızca ücretsiz kaynaklar (yfinance, pandas-datareader) kullanıldı.')
    save('extras.json', {**envelope(as_of=now_iso()[:10], sources=['yfinance', 'pandas-datareader'] + list(extras['providers']),
                                    coverage={'providers': len(extras['providers'])}, methodology='providers@1', shared=True,
                                    validation='passed' if extras['providers'] else 'partial',
                                    limitations=['Anahtarlı sağlayıcılar yalnızca anahtar tanımlıysa çalışır; boş bölüm veri yok demektir.']), **extras})
    print({k: v for k, v in extras['providers'].items()})


if __name__ == '__main__':
    main()
