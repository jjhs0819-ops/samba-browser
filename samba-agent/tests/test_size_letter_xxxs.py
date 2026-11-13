"""XXS 주문에 XXXS 를 고르지 않는다(실기 2026-11-13 무신사 룰루레몬 2026111310748024_1)."""
from samba_agent.agents.buyer import matching_options, size_letter_options, size_letters


def test_xxxs_is_size_letter():
    assert size_letters('XXXS') == {'3XS'}
    assert size_letters('Spruce Shadow·XXXS') == {'3XS'}
    assert size_letters('XXS') == {'2XS'}
    assert size_letters('2XS') == {'2XS'}
    assert size_letters('XXXXL') == size_letters('4XL') == {'4XL'}
    assert size_letters('5XL') == {'5XL'}


def test_xxs_order_never_picks_xxxs():
    opts = ['XXXS', 'XXS (품절)', 'XS', 'S', 'M']
    assert matching_options(opts, 'XXS') == []
    assert size_letter_options(opts, 'XXS') == []


def test_xxs_order_picks_xxs():
    opts = ['XXXS', 'XXS', 'XS', 'S']
    assert matching_options(opts, 'XXS') == ['XXS']
    assert matching_options(['Spruce Shadow·XXXS', 'Spruce Shadow·XXS'], 'XXS') == ['Spruce Shadow·XXS']


def test_xs_order_never_picks_xxs_or_xxxs():
    assert matching_options(['XXXS', 'XXS', 'XS (품절)'], 'XS') == []


def test_xxl_alias_still_matches_2xl():
    assert size_letter_options(['XL', '2XL'], '그레이 XXL') == ['2XL']
