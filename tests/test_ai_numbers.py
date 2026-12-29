"""AI analyses: figures that are not in the prompt, and the reasoning setting."""
import importlib.util
import sys
from pathlib import Path

import pytest

RESEARCH = Path(__file__).resolve().parents[1] / 'research'


@pytest.fixture
def research():
    def load(name):
        sys.path.insert(0, str(RESEARCH))
        spec = importlib.util.spec_from_file_location(name.replace('-', '_'), RESEARCH / f'{name}.py')
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        return module
    return load


PAIR, OTHER = ('975 710.7', '12 345.6', '1 234.5', '88 001.2'), ('655 111.2', '43 210.9', '7 654.3')


def test_a_reply_with_invented_figures_is_refused(research):
    ai = research('ai-analyses')
    body = '## Özet\n' + 'Şirketin durumu iyi. ' * 60 + '\n## Sırada neye bakmalı\n2026 yılında marj %%12,5. '
    given = 'Hasılat=SEP; Net kâr=SEN; Borç=SED; Nakit=SEC'
    for new, old in (('SEP', PAIR[0]), ('SEN', PAIR[1]), ('SED', PAIR[2]), ('SEC', PAIR[3])):
        given = given.replace(new, old)
    body = body.replace('%%', '%')
    assert ai.usable(body + 'Hasılat ' + PAIR[0] + ', net kâr ' + PAIR[1], 'stop', given)
    invented = body + 'Hasılat ' + OTHER[0] + ', net kâr ' + OTHER[1] + ', borç ' + OTHER[2]
    assert ai.strange_numbers(invented, given) == (list(OTHER), 3)
    assert ai.strange_numbers(f'{OTHER[0]} ve yine {OTHER[0]}, 30.09.2026, %12,5', given) == ([OTHER[0]], 1)
    assert not ai.usable(invented, 'stop', given) and not ai.usable('', 'length', given)


def test_thinking_is_off_where_it_can_be(research):
    ai = research('ai-analyses')
    assert ai.thinking('nvidia/nemotron-3.5-super-vl:free') == {'enabled': False}
    assert ai.thinking('z-ai/glm-5.3:free')['effort'] == 'low'      # reasoning is mandatory there


def test_period_tags_stay_readable(research):
    ai = research('ai-analyses')
    year, ttm = '[Mali yıl sonu 2025-12-31]', '[TTM, son çeyrek sonu 2026-09-30]'
    assert ai.plain_tags(f'- {year} hasılat 5,0') == '- Mali yıl sonu 2025-12-31 hasılat 5,0'
    assert ai.plain_tags(f'Hasılat 5,0 {year}, 6,0 {ttm}.') == 'Hasılat 5,0 (mali yıl sonu 2025-12-31), 6,0 (TTM).'
    assert ai.plain_tags(f'TTM {ttm} hasılat 6,0 [eksik]') == 'TTM hasılat 6,0 [eksik]'
    # another period in between: the tag stays; a tag with other words keeps them
    assert ai.plain_tags(f'TTM %10, 2024-12-31 yılında %12 {ttm}').endswith('%12 (TTM)')
    assert ai.plain_tags('Marj %5 [TTM, Mali yıl sonu 2025-12-31]') == 'Marj %5 (TTM, Mali yıl sonu 2025-12-31)'


def test_a_company_without_a_score_card_still_gets_a_prompt(research):
    ai = research('ai-analyses')
    company, fund = {'name': 'Deneme Inc.', 'sector': 'Teknoloji', 'industry': 'Yazılım'}, {'info': {'marketCap': 12_345_000_000}, 'annual': {}, 'quarterly': {}}
    value = lambda f, sc: next(x for x in ai.prompt('DNM', company, f, None, sc, None).split('\n') if x.startswith('Piyasa değeri'))
    assert value(fund, None) == 'Piyasa değeri: 12 345 milyon USD'                       # raised AttributeError before
    assert value({**fund, 'info': {}}, None) == 'Piyasa değeri: eksik milyon USD'        # never a zero


def test_an_unknown_figure_is_written_as_missing(research):
    ai = research('ai-analyses')
    fund = {'info': {'targetMeanPrice': 50.0}, 'annual': {}, 'quarterly': {}}
    text = ai.prompt('DNM', {'name': 'Deneme Inc.', 'sector': 'Teknoloji', 'industry': 'Yazılım'}, fund, None, {'basis': 'son 12 ay', 'value': 0}, None)
    assert 'None' not in text and 'öneri ortalaması eksik' in text and 'değer 0, kalite eksik' in text      # BRK.B; a rank of 0 stays 0
