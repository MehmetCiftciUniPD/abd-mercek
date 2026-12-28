"""Turkish sub-industry names (industries_tr.py)."""
import industries_tr as t


def test_known_unknown_and_missing_names():
    assert t.turkish('Semiconductors') == 'Yarı iletkenler'
    assert t.turkish(' Medicinal Chemicals and Botanical Products ') == 'Tıbbi kimyasallar ve bitkisel ürünler'
    assert t.turkish('Something New') is None
    assert t.turkish(None) is None and t.turkish('') is None


def test_names_are_clean():
    for table in (t.GICS, t.NASDAQ):
        assert all(k == k.strip() and v and v == v.strip() for k, v in table.items())
    assert not set(t.GICS) & set(t.NASDAQ)   # one name, one translation


def test_no_two_gics_names_share_a_translation():
    assert len(set(t.GICS.values())) == len(t.GICS)   # pairs group by sub-industry: two groups must not look alike
