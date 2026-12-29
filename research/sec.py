"""Shared SEC EDGAR access: polite rate limit, retries and the contact header.

SEC's fair-access policy requires a User-Agent with a contact e-mail and at
most 10 requests a second. The value is read only from the SEC_USER_AGENT
environment variable (a GitHub repository secret in Actions) and never
written to the repository. Without it, SEC answers 403, so callers skip.
"""
import json
import os
import threading
import time
import unicodedata
import urllib.error
import urllib.request

from common import load

_lock = threading.Lock()
_last = [0.0]
MIN_GAP = 0.13  # about 7-8 requests a second


def agent():
    """The contact line as a valid header: one line of ASCII. Python refuses a line break or a letter such as "ş", and its
    error message would print the value."""
    value = unicodedata.normalize('NFKD', os.environ.get('SEC_USER_AGENT', '')).encode('ascii', 'ignore').decode()
    return ' '.join(value.split())


def get(url, binary=False, missing=(404,)):
    """The text (or bytes) of a page; None for an answer in `missing`."""
    ua = agent()
    if not ua:
        raise RuntimeError('SEC_USER_AGENT tanımlı değil')
    for attempt in range(4):
        with _lock:
            wait = _last[0] + MIN_GAP - time.time()
            if wait > 0:
                time.sleep(wait)
            _last[0] = time.time()
        req = urllib.request.Request(url, headers={'User-Agent': ua, 'Accept-Encoding': 'identity'})
        try:
            with urllib.request.urlopen(req, timeout=60) as r:
                data = r.read()
                return data if binary else data.decode('utf-8', 'replace')
        except urllib.error.HTTPError as e:
            if e.code in missing:
                return None
            if e.code in (403, 429, 503) and attempt < 3:
                time.sleep(2 + 3 * attempt)
                continue
            raise
        except OSError:      # a dropped or timed-out connection
            if attempt == 3:
                raise
            time.sleep(2 + 3 * attempt)


def get_json(url):
    t = get(url)
    return json.loads(t) if t else None


def ticker_ciks():
    """{ticker: 10-digit CIK} for both universes, from SEC's company_tickers.json."""
    js = get_json('https://www.sec.gov/files/company_tickers.json') or {}
    by_ticker = {v['ticker'].upper(): str(v['cik_str']).zfill(10) for v in js.values()}
    out = {}
    for u in ('sp500', 'nasdaq'):
        for m in (load('universe.json', universe=u) or {}).get('members', []):
            cik = m.get('cik') or by_ticker.get(m['symbol'].upper()) or by_ticker.get(m['symbol'].replace('.', '-').upper())
            if cik:
                out[m['symbol']] = cik
    return out
