"""Quality of banks and insurers: the steadiness of the return on equity."""
import importlib

import scorecard as sc


def years(*roe):
    return {'annual': {f'202{i}-12-31': {'netIncome': v if v is None else v * 100, 'equity': 100.0} for i, v in enumerate(roe)}}


def test_swing_needs_four_full_years():
    assert sc.roe_swing(years(0.1, 0.1, 0.1, 0.1)) == 0
    assert round(sc.roe_swing(years(0.0, 0.2, 0.0, 0.2)), 6) == 0.1
    assert sc.roe_swing(years(0.1, 0.1, 0.1)) is None
    assert sc.roe_swing(years(0.1, None, 0.1, 0.1)) is None
    assert round(sc.roe_swing(years(9.0, 0.1, 0.1, 0.1, 0.1)), 6) == 0        # the newest four only
    bad = years(0.1, 0.1, 0.1, 0.1)
    bad['annual']['2021-12-31']['equity'] = -5.0
    assert sc.roe_swing(bad) is None


def test_only_common_shares_and_adrs_enter_the_nasdaq_list():
    other = importlib.import_module('nasdaq-universe').other_security
    assert other('WaFd Inc. - Depositary Shares') and other('Nuveen NASDAQ 100 Dynamic Overwrite Fund - Closed End Fund')
    assert not other('Arm Holdings plc - American Depositary Shares') and not other('WaFd, Inc. - Common Stock')
    assert not other('Ares Capital Corporation - Closed End Fund')
