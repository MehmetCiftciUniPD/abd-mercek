"""client_money: no ratio from cash that belongs to customers (offline, figures of 2026-12)."""
import client_money as c

WISE = ({'revenue': 2699.7, 'operating': 590.7, 'ocf': 7553.9}, {'cash': 17560.8, 'equity': 1925.2, 'debt': 483.7, 'currentLiabilities': 30805.6})


def test_wise_is_marked_and_others_are_not():
    flows, bal = WISE
    assert c.holds(flows, bal)
    assert not c.holds({'revenue': 22263.0, 'operating': 5900.0}, {'cash': 3277.0, 'equity': 6200.0, 'debt': 4000.0, 'currentLiabilities': 51366.3})   # ADP: client funds are a row of their own
    assert not c.holds({'revenue': 44041.0, 'operating': 3500.0}, {'cash': 16764.0, 'equity': 11382.0, 'debt': 2795.0, 'currentLiabilities': 62467.0})  # GEV: advances on orders
    assert not c.holds({**flows, 'operating': -50.0}, bal)                      # a biotech's advance payments
    assert not c.holds(flows, {**bal, 'currentLiabilities': None}) and not c.holds({}, bal)
    assert c.holds(flows, {**bal, 'equity': -10.0, 'debt': None})


def test_strip_leaves_the_record_alone():
    rec = {'annual': {'2026-03-31': dict(WISE[0], fcf=7532.5, cash=1.0)}, 'quarterly': {}, 'ttm': None, 'info': {'a': 1}}
    got = c.strip(rec)
    assert got['annual']['2026-03-31'] == {'revenue': 2699.7, 'operating': 590.7, 'ocf': None, 'fcf': None, 'cash': None}
    assert rec['annual']['2026-03-31']['fcf'] == 7532.5 and got['ttm'] is None and got['info'] == {'a': 1}
