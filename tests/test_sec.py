"""SEC readers (sec.py, insiders.py, institutions.py) with made-up filings; no request is sent."""
import io
import json
import urllib.error
import zipfile
from datetime import date, timedelta

import pytest

import health
import insiders
import institutions
import sec

FORM4 = """<SEC-DOCUMENT><XML>
<?xml version="1.0"?>
<ownershipDocument><issuer><issuerCik>0000000101</issuerCik><issuerTradingSymbol>AAA</issuerTradingSymbol></issuer>
<reportingOwner><reportingOwnerId><rptOwnerName>{who}</rptOwnerName></reportingOwnerId>
<reportingOwnerRelationship><isDirector>1</isDirector><isOfficer>0</isOfficer></reportingOwnerRelationship></reportingOwner>
<aff10b5One>{plan}</aff10b5One><nonDerivativeTable>
<nonDerivativeTransaction><securityTitle><value>Common Stock</value></securityTitle><transactionDate><value>{day}</value></transactionDate>
<transactionCoding><transactionCode>P</transactionCode></transactionCoding>
<transactionAmounts><transactionShares><value>100</value></transactionShares>
<transactionPricePerShare><value>20.5</value></transactionPricePerShare></transactionAmounts>
<postTransactionAmounts><sharesOwnedFollowingTransaction><value>500</value></sharesOwnedFollowingTransaction></postTransactionAmounts>
</nonDerivativeTransaction>
<nonDerivativeTransaction><transactionDate><value>{day}</value></transactionDate>
<transactionCoding><transactionCode>A</transactionCode></transactionCoding>
<transactionAmounts><transactionShares><value>999</value></transactionShares></transactionAmounts></nonDerivativeTransaction>
</nonDerivativeTable></ownershipDocument>
</XML></SEC-DOCUMENT>"""


def row(form, name, cik, day, acc):
    return f'{form:<17}{name:<62}{cik:<12}{day:%Y%m%d}    edgar/data/{cik}/{acc}.txt'


class Site:
    """SEC with one filing on every weekday; `closed` days have no index file, `down` days refuse it."""
    def __init__(self, closed=(), down=(), refused=(), broken=()):
        self.closed, self.down, self.refused, self.broken, self.asked = set(closed), set(down), set(refused), set(broken), []

    def get(self, url, binary=False, missing=(404,)):
        self.asked.append(url)
        if url.endswith('.idx'):
            d = date.fromisoformat(url[-12:-4])
            if d in self.down:
                raise urllib.error.HTTPError(url, 503, 'busy', {}, None)
            acc = f'0000000101-26-{d:%m%d}00'
            return '\n'.join(['Form Type   Company Name', '-' * 80, row('4', 'AAA  HOLDINGS INC', 101, d, acc), row('4', 'DOE JANE', 555, d, acc),
                              row('4/A', 'AAA  HOLDINGS INC', 101, d, acc + '9'), row('424B2', 'BANK', 101, d, acc + '8'), row('4', 'OTHER CO', 999, d, acc + '7')])
        if date.fromisoformat(self.day(url)) in self.broken:
            return '<XML><ownershipDocument></XML>'
        return FORM4.format(who='DOE JANE', plan=0, day=self.day(url))

    @staticmethod
    def day(url):
        mmdd = url.rsplit('-', 1)[-1][:4]
        t = date.today()
        d = date(t.year, int(mmdd[:2]), int(mmdd[2:]))
        return (d if d <= t else date(t.year - 1, d.month, d.day)).isoformat()

    def index_files(self, d):
        if d in self.refused:
            return set()
        return {f'form.{date.today() - timedelta(days=k):%Y%m%d}.idx' for k in range(130)
                if date.today() - timedelta(days=k) not in self.closed}


@pytest.fixture
def run(monkeypatch):
    store = {}

    def go(site, argv=()):
        go.site, go.store = site, store
        monkeypatch.setattr(insiders, 'get', site.get)
        monkeypatch.setattr(insiders, 'index_files', site.index_files)
        monkeypatch.setattr(insiders, 'agent', lambda: 'test-client')
        monkeypatch.setattr(insiders, 'ticker_ciks', lambda: {'AAA': '0000000101', 'AAA.B': '0000000101'})
        monkeypatch.setattr(insiders, 'load', lambda name, *a, **k: json.loads(json.dumps(store[name])) if name in store else None)
        monkeypatch.setattr(insiders, 'save', lambda name, doc: store.__setitem__(name, doc))
        monkeypatch.setattr('sys.argv', ['insiders.py', *argv])
        insiders.main()
        return store.get('insiders.json')
    return go


def weekdays(first, last):
    """Weekdays from `first` to `last` days ago, newest first."""
    return [d for k in range(first, last + 1) if (d := date.today() - timedelta(days=k)).weekday() < 5]


def test_first_run_reads_every_filing_day_once_and_the_next_only_the_new_ones(run):
    holiday = weekdays(20, 26)[0]
    site = Site(closed=[date.today(), holiday])
    out = run(site)
    days = [d for d in weekdays(0, 95) if d not in site.closed]
    assert len(out['tx']) == len(days)          # one trade a day; the grant (A), the amendment and the other company are left out
    assert out['from'] == weekdays(0, 95)[-1].isoformat()      # neither the holiday nor today's missing index is a gap
    assert out['alias'] == {'AAA.B': 'AAA'}
    t = out['tx'][0]
    assert (t['s'], t['code'], t['value'], t['chg'], t['role']) == ('AAA', 'P', 2050, 0.25, 'Yönetim kurulu üyesi')
    again = Site(closed=site.closed)
    out2 = run(again)
    assert len(out2['tx']) == len(days)
    assert not [u for u in again.asked if not u.endswith('.idx')]      # no filing is downloaded twice
    assert len(again.asked) <= 3


def test_an_unfinished_run_says_how_far_back_it_reaches_and_the_next_goes_on(run):
    bad = weekdays(30, 36)[0]
    out = run(Site(down=[bad]))
    assert out['from'] == min(d for d in weekdays(0, 95) if d > bad).isoformat()
    assert run(Site())['from'] == weekdays(0, 95)[-1].isoformat()


def test_nothing_read_writes_no_file(run):
    assert run(Site(down=weekdays(0, 95))) is None
    assert run(Site(refused=weekdays(0, 95))) is None          # a client SEC does not accept
    first = run(Site())
    assert run(Site(refused=weekdays(0, 95))) is first         # the previous file stays, with its own date


def test_the_directory_of_a_new_quarter_that_is_not_there_yet_is_no_gap(run):
    new = weekdays(0, 3)
    out = run(Site(refused=new))
    assert out['from'] == weekdays(0, 95)[-1].isoformat()
    assert not {d.isoformat() for d in new} & set(out['days'])       # read again on the next run


def test_unread_newest_days_are_not_called_ninety_days(run):
    assert run(Site(down=weekdays(0, 1)[:1]))['from'] is None


def test_a_filing_that_never_reads_is_given_up_after_four_runs(run):
    bad = weekdays(10, 14)[0]
    for n in (1, 2, 3):
        out = run(Site(broken=[bad]))
        assert list(out['tries'].values()) == [n] and bad.isoformat() not in out['days']
        assert out['from'] == weekdays(0, 95)[-1].isoformat()
    out = run(Site(broken=[bad]))
    assert out['tries'] == {}
    run(Site(broken=[bad]))
    assert not [u for u in run.site.asked if not u.endswith('.idx')]


def test_the_time_limit_stops_inside_a_day_and_keeps_what_was_read(run, monkeypatch):
    clock = iter(range(10 ** 6))
    monkeypatch.setattr(insiders.time, 'monotonic', lambda: next(clock))
    out = run(Site(), ['--minutes', '0.5'])
    assert 0 < len(out['tx']) < 20 and out['tries'] == {}
    assert out['from'] > weekdays(0, 95)[-1].isoformat()


def test_the_contact_line_is_a_valid_header(monkeypatch):
    monkeypatch.setenv('SEC_USER_AGENT', ' Ayşe Çınar\n a@example.com\n')
    assert sec.agent() == 'Ayse Cnar a@example.com'


def test_the_index_line_with_double_spaces_in_the_name():
    d = date(2026, 12, 28)
    assert insiders.LINE.match(row('4', 'AAA  HOLDINGS INC', 101, d, '0000000101-26-000001')).groups() == ('101', 'edgar/data/101/0000000101-26-000001.txt')
    assert not insiders.LINE.match(row('4/A', 'AAA', 101, d, 'x'))
    assert not insiders.LINE.match(row('40-F', 'AAA', 101, d, 'x'))


def trade(who, role, acc, **more):
    return {'s': 'AAA', 'd': date.today().isoformat(), 'code': 'P', 'shares': 1000, 'price': 10.0, 'value': 10000, 'after': 5000,
            'who': who, 'role': role, 'acc': acc, 'plan': False, **more}


def test_one_trade_reported_by_a_fund_and_its_owner_counts_once_but_alike_directors_stay():
    funds = [trade('FUND LP', '%10+ ortak', 'a'), trade('DOE JOHN', '%10+ ortak', 'b')]
    board = [trade('ONE', 'Yönetim kurulu üyesi', 'c', shares=7), trade('TWO', 'Yönetim kurulu üyesi', 'd', shares=7)]
    assert len(insiders.same_trade_once(funds + board)) == 3
    assert len(insiders.same_trade_once([{**t, 'after': 0} for t in funds])) == 1     # everything sold


def test_a_fund_and_its_directors_or_a_family_company_count_once():
    # ROIV: QVT Financial (no post) and two directors who run it; STZ: the Sands family's companies.
    rows = [trade('QVT FINANCIAL LP', '', 'a'), trade('GOLD', 'Yönetim kurulu üyesi', 'b'), trade('MANCHESTER', 'Yönetim kurulu üyesi', 'c')]
    assert len(insiders.same_trade_once(rows)) == 1
    lots = [trade('GOLD', '', 'a'), trade('GOLD', '', 'a')]
    assert len(insiders.same_trade_once(lots)) == 2                    # two lines of one filing are two trades
    assert len(insiders.same_trade_once([{**rows[0], 'after': 5}, rows[1]])) == 2


def test_a_total_in_the_price_field_is_not_a_price():
    closes = {'AAA': (['2026-12-11', '2026-12-18'], [27.0, 27.8])}
    row = lambda price, shares, s='AAA': {'s': s, 'd': '2026-12-21', 'code': 'S', 'shares': shares, 'price': price, 'value': price * shares}
    rows = [row(56340.0, 2000.0), row(28.1, 2000.0), row(278.0, 2000.0), row(56340.0, 2000.0, 'BBB')]
    assert insiders.drop_totals_as_price(rows, closes) == 1
    assert rows[0]['price'] is None and rows[0]['value'] is None and rows[0]['priceFiled'] == 56340.0
    assert rows[1]['value'] == 56200.0 and rows[2]['price'] == 278.0 and rows[3]['price'] == 56340.0   # a split or no price known: as filed


def filing(note, where='transactionDate'):
    ref = '<footnoteId id="F1"/>'
    doc = FORM4.format(who='DOE', plan=0, day='2026-12-01').replace('</nonDerivativeTable>', f'</nonDerivativeTable><footnotes><footnote id="F1">{note}</footnote></footnotes>')
    return insiders.parse_form4(doc.replace(f'</{where}>', ref + f'</{where}>', 1))['tx'][0]['off']


def test_a_purchase_in_an_offering_is_told_from_one_on_the_exchange():
    assert filing('The Reporting Person purchased the shares of Kymera, Inc. (the "Issuer") in an underwritten offering at $150.37 per share.')
    assert filing('Acquired in the Issuer&apos;s initial public offering.', 'transactionPricePerShare')
    assert filing('Shares were bought from the seller under a stock purchase agreement.')
    assert not filing('Weighted average price; purchased in multiple transactions at $81.10 to $82.05.')
    assert not filing('The fund was formed before the initial public offering. Shares were purchased by the trust.')
    assert not filing('Purchased in the open market, not in a private transaction.')
    for note in ('Purchased in a PIPE transaction.', 'Shares acquired in the IPO.', 'Bought the units in the Offering.', 'Purchased in the follow-on offering.',
                 'Shares were issued to the Reporting Person in a private placement.', 'Acquired in an offering of common stock by the Issuer.'):
        assert filing(note), note
    for note in ('Includes 500 shares previously acquired in the initial public offering.',
                 'Following this purchase, holdings include shares acquired in a private placement in 2021.'):
        assert not filing(note, 'sharesOwnedFollowingTransaction'), note
    for note in ('Purchased at prices below the initial public offering price in multiple transactions.',
                 'Purchased in the market following the closing of the public offering.',
                 'The purchase was made on the NYSE and is matchable with the private sale reported on June 1.',
                 'Agreed not to sell shares purchased today under a lock-up agreement related to the underwritten offering.',
                 'Acquired through the dividend reinvestment plan.'):
        assert not filing(note), note
    plain = FORM4.format(who='DOE', plan=0, day='2026-12-01')
    assert insiders.parse_form4(plain)['tx'][0]['off'] is False


def test_a_purchase_on_the_day_the_offering_closed_is_part_of_it():
    conversion = """<nonDerivativeTransaction><transactionDate><value>2026-10-26</value></transactionDate><transactionCoding><transactionCode>C</transactionCode>
<footnoteId id="F1"/></transactionCoding><transactionAmounts><transactionShares><value>9</value></transactionShares></transactionAmounts></nonDerivativeTransaction>"""
    notes = """<footnotes><footnote id="F1">The preferred stock automatically converted upon the closing of the Issuer's initial public offering.</footnote>
<footnote id="F2">Weighted average price; purchased in multiple transactions.</footnote></footnotes>"""

    def off(day, ref='', extra=conversion, price='18.00'):
        doc = FORM4.format(who='FUND', plan=0, day=day).replace('<value>20.5</value>', f'<value>{price}</value>').replace('</nonDerivativeTable>', extra + '</nonDerivativeTable>' + notes)
        return insiders.parse_form4(doc.replace('</transactionPricePerShare>', ref + '</transactionPricePerShare>', 1))['tx'][0]['off']
    assert off('2026-10-26') and not off('2026-10-26', price='26.97')
    assert not off('2026-10-26', '<footnoteId id="F2"/>')      # bought on the market that day
    assert not off('2026-10-28') and not off('2026-10-26', extra='')
    assert filing('The price is the initial public offering price.', 'transactionPricePerShare')
    for note in ('The price is below the initial public offering price.', 'The price is lower than the public offering price.', 'At a discount to the public offering price.',
                 'For reference, the public offering price in March 2024 was $18.00.', 'Bought on the first day of trading. The initial public offering price was $18.00.'):
        assert not filing(note, 'transactionPricePerShare'), note


def test_purchases_left_unmarked_by_older_rules_are_read_again(run):
    site = Site()
    run(site)
    run.store['insiders.json']['notes'] = 1
    site.asked = []
    again = run(site)
    assert again['notes'] == insiders.NOTES and all(t['off'] is False for t in again['tx'])
    asked = [u for u in site.asked if u.endswith('.txt')]
    assert len({t['acc'] for t in again['tx']}) <= len(asked)
    site.asked = []
    run(site)
    assert len([u for u in site.asked if u.endswith('.txt')]) < 5


def test_another_paper_is_named_and_preferred_shares_stay_out_of_the_totals():
    day = date.today().isoformat()
    closes = {'AAA': ([day], [20.0])}
    row = lambda title, price: trade('A', 'Yönetici', title + str(price), code='S', price=price, value=price * 1000, title=title)
    rows = [row('Common Stock', 21.0), row('Class A Ordinary Shares', 10.0), row('5.375% Series A Preferred Stock', 17.0), row('Common Stock', 160.0)]
    insiders.name_other_papers(rows, closes, {})
    assert 'title' not in rows[0] and rows[1]['title'] == 'Class A Ordinary Shares' and 'other' not in rows[1]
    assert rows[2]['other'] and insiders.summarise(rows)['AAA']['sell90'] == 191000
    insiders.name_other_papers(rows[3:], closes, {'AAA': [['2020-01-01', 2.0], [(date.today() + timedelta(days=1)).isoformat(), 8.0]]})
    assert rows[3]['split'] == 8.0
    insiders.name_other_papers(rows[3:], closes, {'AAA': [[(date.today() + timedelta(days=1)).isoformat(), 2.0]]})
    assert 'split' not in rows[3]                                       # a 2:1 split does not explain eight times the price
    for title in ('Depositary Shares, Series J', '5.625% Series A Pfd Stock', 'Pre-funded warrants', '7% Senior Notes due 2030', 'Preference Shares'):
        assert insiders.NOT_SHARES.search(title), title
    for title in ('Common Stock (and associated Preferred Stock Purchase Rights)', 'American Depositary Shares', 'Class B Common Stock', 'Common Units',
                  'Subordinate Voting Shares', 'Class A Ordinary Shares', ''):
        assert not insiders.NOT_SHARES.search(title), title
    assert insiders.fits(rows[0], {}) is None and insiders.fits({**rows[0], 'price': None}, closes) is None


def test_offering_purchases_stay_out_of_the_buy_totals():
    b = insiders.summarise([trade('A', 'Yönetici', 'a', off=True), trade('B', 'Yönetici', 'b', off=True), trade('C', 'Yönetici', 'c', off=False)])['AAA']
    assert (b['buy90'], b['offer90'], b['buyers90'], b['cluster']) == (10000, 20000, 1, False)


def test_stored_purchases_get_their_footnotes_read_once(run):
    site = Site()
    first = run(site)
    assert all(t['off'] is False for t in first['tx'])
    for t in run.store['insiders.json']['tx'][:3]:
        del t['off']
    site.asked = []
    again = run(site)
    assert all(t['off'] is False for t in again['tx']) and len(again['tx']) == len(first['tx'])
    assert again['companies'] == first['companies']


def test_a_cluster_is_managers_not_large_holders():
    owners = [trade('FUND A', '%10+ ortak', 'a'), trade('FUND B', '%10+ ortak', 'b', shares=5)]
    assert insiders.summarise(owners)['AAA']['cluster'] is False
    assert insiders.summarise(owners)['AAA']['buyers90'] == 2
    board = [trade('ONE', 'Yönetim kurulu üyesi', 'c'), trade('TWO', 'Yönetici', 'd')]
    assert insiders.summarise(board)['AAA']['cluster'] is True


def test_a_refused_request_is_an_error_and_a_listed_missing_code_is_not(monkeypatch):
    def refuse(req, timeout):
        raise urllib.error.HTTPError(req.full_url, 403, 'Forbidden', {}, None)
    monkeypatch.setenv('SEC_USER_AGENT', 'test-client')
    monkeypatch.setattr(sec.urllib.request, 'urlopen', refuse)
    monkeypatch.setattr(sec.time, 'sleep', lambda s: None)
    with pytest.raises(urllib.error.HTTPError):
        sec.get('https://sec.test/x')
    assert sec.get('https://sec.test/x', missing=(403, 404)) is None


# ---------- 13F ----------

MEMBERS = {'sp500': [{'symbol': 'AAPL', 'name': 'Apple Inc.'}, {'symbol': 'BRK.B', 'name': 'Berkshire Hathaway'}, {'symbol': 'TGT', 'name': 'Target Corporation'},
                     {'symbol': 'GOOGL', 'name': 'Alphabet Inc. (Class A)'}, {'symbol': 'GOOG', 'name': 'Alphabet Inc. (Class C)'}], 'nasdaq': []}


@pytest.fixture
def matcher(monkeypatch):
    monkeypatch.setattr(institutions, 'load', lambda name, universe='sp500': {'members': MEMBERS[universe]})
    return institutions.Matcher({'037833100': 'AAPL', '084670702': 'BRKB', '02079K107': 'GOOG', '03784Y200': 'APLE'})


def test_positions_match_by_cusip_or_a_full_name_that_only_one_company_has(matcher):
    assert matcher.get('037833100', 'APPLE INC') == 'AAPL'
    assert matcher.get('084670702', 'BERKSHIRE HATHAWAY INC DEL') == 'BRK.B'
    assert matcher.get('02079K107', 'ALPHABET INC') == 'GOOG'
    assert matcher.get('03784Y200', 'APPLE HOSPITALITY REIT INC') is None     # known, and not a tracked company
    assert matcher.get('000000000', 'TARGET HOSPITALITY CORP') is None
    assert matcher.get('000000000', 'TARGET CORP') == 'TGT'
    assert matcher.get('000000000', 'ALPHABET INC') is None                   # two classes: the name does not say which


def pos(shares, value, s='AAA'):
    return {'name': s or 'NO TICKER', 's': s, 'shares': shares, 'value': value}


def test_a_split_is_not_a_purchase():
    cur, old = {'AAA': pos(200, 200)}, {'AAA': pos(100, 200)}
    f = institutions.split_between([['2026-09-03', 2.0], ['2026-11-01', 3.0]], '2026-06-30', '2026-09-30')
    assert f == 2.0
    assert institutions.compare(cur, old, 200, 200, lambda k: f) == []
    assert institutions.compare(cur, old, 200, 200)[0]['chg'] == 1.0
    bare = ({'X': pos(200, 210, None)}, {'X': pos(100, 200, None)})           # no ticker, no split record
    assert institutions.compare(*bare, 210, 200) == []
    assert institutions.compare({'X': pos(200, 400, None)}, {'X': pos(100, 200, None)}, 400, 200)[0]['kind'] == 'artırdı'


def test_the_ticker_list_comes_from_the_newest_files(monkeypatch):
    def packed(*rows):
        b = io.BytesIO()
        with zipfile.ZipFile(b, 'w') as z:
            z.writestr('cnsfails.txt', '\n'.join(['SETTLEMENT DATE|CUSIP|SYMBOL|QUANTITY (FAILS)|DESCRIPTION|PRICE', *rows, 'Trailer record count 1']))
        return b.getvalue()
    pages = {institutions.FAILS[1]: '<a href="/files/cnsfails202610b.zip">w</a> <a href="/files/cnsfails202611a.zip">x</a> <a href="/files/cnsfails202611b_0.zip">y</a>',
             'https://www.sec.gov/files/cnsfails202610b.zip': b'not a zip',
             'https://www.sec.gov/files/cnsfails202611a.zip': packed('20261102|037833100|OLD|5|APPLE INC|250'),
             'https://www.sec.gov/files/cnsfails202611b_0.zip': packed('20261117|037833100|AAPL|5|APPLE INC|250')}
    monkeypatch.setattr(institutions, 'get', lambda url, binary=False, missing=(404,): pages.get(url))
    assert institutions.cusip_symbols() == {'037833100': 'AAPL'}


def test_one_report_per_quarter_and_no_fund_without_a_current_one(monkeypatch, matcher):
    q = institutions.quarters({'form': ['13F-HR', '13F-NT', '13F-HR', '13F-HR'], 'reportDate': ['2026-09-30', '2026-09-30', '2026-06-30', '2026-06-30'],
                               'accessionNumber': ['c', 'n', 'b', 'a'], 'filingDate': ['2026-11-16', '2026-11-16', '2026-08-14', '2026-08-01']})
    assert [x[:2] for x in q] == [('2026-09-30', 'c'), ('2026-06-30', 'b')]
    subs = {'1': ('NOW FUND', ['2026-09-30', '2026-06-30']), '2': ('OLD FUND', ['2026-03-31', '2025-12-31']), '3': ('GAP FUND', ['2026-09-30', '2026-03-31'])}

    def submissions(url):
        name, periods = subs[url.split('CIK')[1].split('.')[0]]
        return {'name': name, 'filings': {'recent': {'form': ['13F-HR'] * 2, 'reportDate': periods, 'accessionNumber': periods, 'filingDate': periods}}}
    saved = {}
    monkeypatch.setattr(institutions, 'FUNDS', [('Now', '1', 'NOW'), ('Old', '2', 'OLD'), ('Gap', '3', 'GAP'), ('Broken', '9', 'X')])
    monkeypatch.setattr(institutions, 'agent', lambda: 'test-client')
    monkeypatch.setattr(institutions, 'cusip_symbols', lambda: {'037833100': 'AAPL'})
    monkeypatch.setattr(institutions, 'get_json', submissions)
    monkeypatch.setattr(institutions, 'holdings', lambda cik, acc: {'037833100': {'name': 'APPLE INC', 'shares': 200 if acc == '2026-09-30' else 100, 'value': 10}})
    monkeypatch.setattr(institutions, 'load', lambda name, universe='sp500': {'members': MEMBERS[universe]} if name == 'universe.json' else None)
    monkeypatch.setattr(institutions, 'save', lambda name, doc: saved.update(doc))
    institutions.main()                                                         # the broken fund does not stop the others
    now, gap = saved['funds']
    assert now['label'] == 'Now' and now['changes'][0]['kind'] == 'artırdı'
    assert gap['prevPeriod'] is None and gap['changes'] == []                   # a quarter is missing between its reports
    assert saved['notCurrent'] == [{'label': 'Old', 'period': '2026-03-31'}]
    assert saved['flows'] == {'AAPL': {'buy': ['Now'], 'sell': []}}


def test_health_warns_when_the_sec_files_are_no_longer_rewritten():
    from common import now_iso
    assert health.sec_status(None, 5) == health.CONFIG_REQUIRED
    assert health.sec_status({'generated': now_iso()}, 5) == 'ok'
    assert health.sec_status({'generated': '2026-01-01T00:00:00+00:00'}, 5) == 'uyarı'
