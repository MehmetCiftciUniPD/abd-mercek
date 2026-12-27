"""Point-in-time store of statement versions (append-only).

The data branch keeps one commit without history, so fundamentals.json only ever holds Yahoo's latest
figures, and Yahoo itself keeps four fiscal years and five quarters. This store keeps every version of
every annual and quarterly period the site has seen:

  companies.<SYMBOL>.<annual|quarterly>.<period end> = [{seen, kind, values, changed?}, ...]
  companies.<SYMBOL>.lastSeen = the newest retrieval recorded (an older one is ignored)

- `seen` is the day the figures were retrieved (fundamentals.json `fetched`), i.e. the first day this site
  could have known them. It is not the SEC filing date; before the store started (`started`) there are
  no versions at all.
- A new version is appended when a figure changes (`revised`, a restatement or a corrected Yahoo value)
  or when a missing figure appears (`filled`). A figure that disappears is not a version: an empty Yahoo
  row is not information and never replaces a stored value.
- Versions are never edited or removed; periods Yahoo no longer returns stay.

Records rebuilt from the raw cache are normalized by the current fundamentals.py; a change of its row
mapping or scaling would show up as revisions dated at the old retrieval day (the methodology version of
fundamentals.json says when that happened).

as_of() gives the figures of a period as they were known on a given day, for backtests and reviews that
must not use later restatements. Writes data/statement-vintages.json (nasdaq-statement-vintages.json for
MERCEK_UNIVERSE=nasdaq).
"""
import math

from common import envelope, load, now_iso, save

FILE = 'statement-vintages.json'
KINDS = ('annual', 'quarterly')
REL = 1e-12          # figures are already rounded (clean); only float noise is ignored


def same(a, b):
    if a is None or b is None:
        return a is b
    return math.isclose(a, b, rel_tol=REL, abs_tol=1e-9)


def current(versions):
    """Values known after every stored version: each field from the latest version that has it."""
    out = {}
    for v in versions:
        out.update({k: x for k, x in v['values'].items() if x is not None})
    return out


def update(versions, values, seen):
    """Append a version to `versions` (a list, changed in place) when `values` add or change a figure.
    Returns 'new', 'revised', 'filled' or None."""
    values = {k: x for k, x in (values or {}).items() if x is not None and not (isinstance(x, float) and math.isnan(x))}
    if not values:
        return None
    if not versions:
        versions.append({'seen': seen, 'kind': 'new', 'values': values})
        return 'new'
    if seen < versions[-1]['seen']:
        return None
    known = current(versions)
    changed = sorted(k for k, x in values.items() if k in known and not same(known[k], x))
    added = sorted(k for k in values if k not in known)
    if not changed and not added:
        return None
    kind = 'revised' if changed else 'filled'
    versions.append({'seen': seen, 'kind': kind, 'values': {k: values[k] for k in changed + added},
                     **({'changed': {k: [known[k], values[k]] for k in changed}} if changed else {})})
    return kind


def record(store, companies):
    """Add every company's annual and quarterly periods to the store; returns counts of what was added."""
    counts = {'new': 0, 'revised': 0, 'filled': 0}
    for sym, c in companies.items():
        seen = (c.get('fetched') or '')[:10]
        entry = store.setdefault(sym, {})
        if not seen or seen < entry.get('lastSeen', ''):
            continue                      # an older retrieval (a stale cache) never rewrites what came later
        entry['lastSeen'] = seen
        for kind in KINDS:
            for period, values in (c.get(kind) or {}).items():
                if kind == 'quarterly' and period in (c.get('derivedQuarter') or {}):
                    continue                  # computed here (missing_quarter.py), not a figure Yahoo gave
                versions = entry.setdefault(kind, {}).setdefault(period, [])
                what = update(versions, values, seen)
                if what:
                    counts[what] += 1
    return counts


def as_of(store, sym, kind, period, day):
    """Figures of one period as known on `day` (ISO date): None when the store had none yet."""
    versions = [v for v in ((store.get(sym) or {}).get(kind) or {}).get(period, []) if v['seen'] <= day]
    return current(versions) or None


def load_store(expected_since=None):
    """(store, started). `expected_since` is fundamentals.json's `vintagesStarted` from the previous run: when it is
    set but the store is missing or younger, the store was lost (e.g. the data branch could not be pulled) and
    starting a new one would hide that, so this raises instead."""
    doc = load(FILE) or {}
    started = doc.get('started')
    if expected_since and (started is None or started > expected_since):
        raise LostStore(f'{FILE} bekleniyordu ({expected_since} tarihinden beri), bulunan: {started or "yok"}')
    return doc.get('companies', {}), started


class LostStore(RuntimeError):
    pass


def save_store(store, started, added):
    tables = [c[k] for c in store.values() for k in KINDS if k in c]
    periods = sum(len(p) for p in tables)
    versions = sum(len(v) for p in tables for v in p.values())
    revised = sum(1 for p in tables for v in p.values() for x in v if x['kind'] == 'revised')
    started = started or now_iso()[:10]
    meta = envelope(as_of=now_iso()[:10], sources=['Yahoo Finance (yfinance) mali tablolar, fundamentals.py ile alındıkları gün'],
                    coverage={'companies': len(store), 'periods': periods, 'versions': versions, 'revisedVersions': revised},
                    methodology='vintages@1',
                    limitations=[f'Sürüm tarihi, rakamın bu sitede ilk alındığı gündür, SEC başvuru tarihi değildir; {started} öncesi sürüm yoktur.',
                                 'Boşalan bir rakam sürüm sayılmaz; saklanan değer korunur.',
                                 '2026-12-05 ile 2026-12-08 arasında kaydedilen hasılat ve FAVÖK düzeltmelerinin çoğu yeniden beyan değil, '
                                 'Yahoo satırları düşürünce kullanılan başka bir kalemdir (faaliyet hasılatı, normalleştirilmiş FAVÖK); '
                                 'fundamentals@2 ile gelen sonraki sürüm eski tanıma döner. 2026-12-19 ile 2026-12-26 arasındaki hasılat '
                                 'değişikliklerinin çoğu da öyledir: satır yfinance 1.9.0 ile geri geldi (ACGL, DE; kazançlar dahil toplam hasılat).'])
    save(FILE, {**meta, 'started': started, 'lastRun': {'at': now_iso(), **added}, 'companies': dict(sorted(store.items()))})
    return {'periods': periods, 'versions': versions, 'revised': revised}
