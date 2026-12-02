"""Shared data contract for generated datasets (identical file in bist-mercek and abd-mercek).

Every research output carries the same top-level metadata, next to its own keys:

  schemaVersion       integer; bump when a consumer would read the file differently
  market              'BIST' | 'US' | 'US-NASDAQ'
  generatedAt         ISO time the file was written
  asOf                ISO date (or time) of the newest observation used
  sources             list of short source names or URLs (details in docs/DATA_SOURCES.md)
  coverage            object: counts that say how complete the file is (e.g. {'companies': 593})
  validationStatus    'passed' | 'partial' | 'failed' | 'not_validated'
  methodologyVersion  '<script>@<version>'; bump when results would change for the same inputs
  limitations         list of plain-language limitations shown or implied on the site

Adding these keys is backward compatible: consumers keep reading their own keys.
A file that is a top-level map keyed by company code (or code:period) cannot take extra keys,
because readers would take them for codes; a file whose own keys already use a contract name
with another meaning (`sources`, `asOf`) cannot either. Such a file gets a sidecar
`<name>.meta.json` with the same keys (write_sidecar / meta); the data file itself is unchanged.
Stable company ids next to tickers: BIST uses the KAP member id (kap_id), US the SEC CIK.
"""
import json
import re
from datetime import date, datetime, timedelta, timezone

SCHEMA_VERSION = 1
REQUIRED = ('schemaVersion', 'market', 'generatedAt', 'asOf', 'sources', 'coverage',
            'validationStatus', 'methodologyVersion', 'limitations')
STATUSES = ('passed', 'partial', 'failed', 'not_validated')
MARKETS = ('BIST', 'US', 'US-NASDAQ')
ISTANBUL = timezone(timedelta(hours=3))


def _iso(v):
    if isinstance(v, datetime):
        return v.isoformat(timespec='minutes')
    if isinstance(v, date):
        return v.isoformat()
    return v


def envelope(market, *, as_of, sources, coverage, validation, methodology, limitations=(),
             generated_at=None, schema_version=SCHEMA_VERSION):
    """The contract keys, to merge into a dataset: {**envelope(...), **payload}."""
    doc = {
        'schemaVersion': schema_version,
        'market': market,
        'generatedAt': _iso(generated_at or datetime.now(ISTANBUL)),
        'asOf': _iso(as_of),
        'sources': list(sources),
        'coverage': dict(coverage),
        'validationStatus': validation,
        'methodologyVersion': methodology,
        'limitations': list(limitations),
    }
    problems = check(doc)
    if problems:
        raise ValueError('; '.join(problems))
    return doc


def check(doc):
    """Problems with a dataset's contract keys (empty list = valid)."""
    if not isinstance(doc, dict):
        return ['not an object']
    out = [f'missing {k}' for k in REQUIRED if k not in doc]
    if out:
        return out
    if not isinstance(doc['schemaVersion'], int) or doc['schemaVersion'] < 1:
        out.append('schemaVersion must be a positive integer')
    if doc['market'] not in MARKETS:
        out.append(f"market {doc['market']!r} not in {MARKETS}")
    for k in ('generatedAt', 'asOf'):
        if not isinstance(doc[k], str) or not re.match(r'^\d{4}-\d{2}-\d{2}', doc[k] or ''):
            out.append(f'{k} must be an ISO date or time')
    if not isinstance(doc['sources'], list) or not doc['sources'] or not all(isinstance(s, str) and s for s in doc['sources']):
        out.append('sources must be a non-empty list of strings')
    if not isinstance(doc['coverage'], dict) or not doc['coverage']:
        out.append('coverage must be a non-empty object')
    if doc['validationStatus'] not in STATUSES:
        out.append(f"validationStatus {doc['validationStatus']!r} not in {STATUSES}")
    if not isinstance(doc['methodologyVersion'], str) or '@' not in doc['methodologyVersion']:
        out.append("methodologyVersion must look like 'script@version'")
    if not isinstance(doc['limitations'], list) or not all(isinstance(s, str) for s in doc['limitations']):
        out.append('limitations must be a list of strings')
    return out


def store_envelope(market, records, date_key, *, sources, methodology, limitations=(), coverage=None,
                   validation='passed'):
    """Envelope for an accumulating store of dated records (KAP notices and the like): asOf is the
    newest record's date, coverage counts the records (plus any extra counts given)."""
    dates = [str(r.get(date_key))[:10] for r in records if r.get(date_key)]
    as_of = max(dates) if dates else datetime.now(ISTANBUL).date()
    return envelope(market, as_of=as_of, sources=sources, coverage={'records': len(dates), **(coverage or {})},
                    validation=validation, methodology=methodology, limitations=limitations)


def sidecar(path):
    """Path of the metadata sidecar of a data file: data/x.json -> data/x.meta.json."""
    return path.with_name(path.name[:-len('.json')] + '.meta.json')


def write_sidecar(path, doc):
    """Write the contract keys of a code-keyed map file next to it (validated)."""
    problems = check(doc)
    if problems:
        raise ValueError('; '.join(problems))
    sidecar(path).write_text(json.dumps({k: doc[k] for k in REQUIRED}, ensure_ascii=False, indent=1) + '\n')


def meta(path):
    """The contract keys of a data file: from the file itself, else from its sidecar, else None."""
    side = sidecar(path)
    if side.exists():
        return json.loads(side.read_text())
    if path.exists():
        doc = json.loads(path.read_text())
        if isinstance(doc, dict) and any(k in doc for k in ('methodologyVersion', 'validationStatus')):
            return {k: doc.get(k) for k in REQUIRED if k in doc}
    return None


def kap_id(profile_url):
    """KAP member id from a KAP company profile URL ('.../ozet/1303-a1-capital-...' -> '1303')."""
    m = re.search(r'/ozet/(\d+)-', profile_url or '')
    return m.group(1) if m else None
