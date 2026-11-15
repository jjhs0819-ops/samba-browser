"""도로명에 길 번호가 붙은 주소('선유로9나길 8')의 열쇠·대조 — 실기 2026-11-16 GS샵 '선유로 9' 오인.

- road_key: 길 번호까지 통째로 도로명, 그 뒤 숫자가 건물번호
- shipping_matches: 주소에 건물번호가 없고 상세가 번호로 시작할 때 다른 건물을 통과시키지 않는다
- ship_key_shown: 결제 직전 주문서 대조가 '선유로9' ⊂ '선유로9나길 8' 로 통과하지 않는다
"""

from __future__ import annotations

import pytest

from samba_agent.agents.buyer import (
    road_key,
    ship_key_shown,
    shipping_matches,
    shipping_road_key,
)


@pytest.mark.parametrize(
    ('address', 'key'),
    [
        ('서울 영등포구 선유로9나길 8', '선유로9나길8'),
        ('서울 영등포구 선유로9나길8', '선유로9나길8'),
        ('서울 노원구 노해로69길 103', '노해로69길103'),
        ('인천 미추홀구 백범로677번길 9', '백범로677번길9'),
        ('인천 미추홀구 백범로 677번길 9 가동', '백범로677번길9'),
        ('서울 동대문구 답십리로23나길 27', '답십리로23나길27'),
        ('서울 종로구 세종로1길 5', '세종로1길5'),
        ('경기 수원시 팔달구 정조로940-1', '정조로940-1'),
        ('서울 강남구 테헤란로 123', '테헤란로123'),
        ('경기 광주시 도척면 도척로 404-6', '도척로404-6'),
        ('경기 성남시 분당구 매영로145번길 3', '매영로145번길3'),
        ('인천 서구 이음5로 39', '이음5로39'),
        ('경기 양평군 강상면 우치리 575-4', '우치리575-4'),
        # 건물번호가 없으면 길 번호를 건물번호로 읽지 않는다
        ('서울 영등포구 선유로9나길', ''),
        ('서울 노원구 노해로69길', ''),
        ('인천 미추홀구 백범로677번길', ''),
        ('서울 종로구 세종로1길', ''),
    ],
)
def test_도로명_열쇠는_길_번호까지_통째로_읽는다(address, key):
    assert road_key(address) == key


def test_건물번호가_상세에_있으면_상세_번호로_열쇠를_만든다():
    want = {'address': '서울 영등포구 선유로9나길', 'address_detail': '8, 103동 1003호 (문래동5가, 두산위브아파트)'}
    assert shipping_road_key(want) == '선유로9나길8'
    assert shipping_road_key({'address': '경기 광주시 도척면 도척로', 'address_detail': '404-6, 101동'}) == '도척로404-6'
    assert shipping_road_key({'address': '서울 강남구 테헤란로 123', 'address_detail': '5층'}) == '테헤란로123'
    # 번호가 어디에도 없으면 열쇠 없음(상세의 '103동'은 건물번호가 아니다)
    assert shipping_road_key({'address': '서울 영등포구 선유로9나길', 'address_detail': '103동 1003호'}) == ''


def test_길_번호_주소에_건물번호가_상세에_있을_때_다른_건물은_통과하지_않는다():
    want = {
        'name': '홍길동',
        'address': '서울 영등포구 선유로9나길',
        'address_detail': '8, 103동 1003호 (문래동5가, 두산위브아파트)',
        'postal_code': '07285',
    }
    # 실기 11-16: '선유로 9'(다른 건물, 07286)
    wrong = {'name': '홍길동', 'address': '서울 영등포구 선유로 9 (문래동6가)', 'zip': '07286'}
    assert not shipping_matches(want, wrong)
    assert not shipping_matches(want, {**wrong, 'address_detail': '8, 103동 1003호'})
    # 같은 골목의 다른 건물
    assert not shipping_matches(want, {'name': '홍길동', 'address': '서울 영등포구 선유로9나길 3', 'zip': '07284'})
    assert not shipping_matches(
        want, {'name': '홍길동', 'address': '서울 영등포구 선유로9나길 3', 'address_detail': '8, 103동 1003호'}
    )
    # 맞는 건물 — 우편번호가 없어도, 상세를 따로 되읽어도 통과
    right = {'name': '홍길동', 'address': '서울 영등포구 선유로9나길 8 (문래동5가, 두산위브아파트)'}
    assert shipping_matches({**want, 'postal_code': ''}, right)
    assert shipping_matches({**want, 'postal_code': ''}, {**right, 'address_detail': '103동 1003호'})
    assert shipping_matches(want, {**right, 'zip': '07285'})


@pytest.mark.parametrize(
    ('address', 'detail', 'wrong', 'right'),
    [
        ('서울 노원구 노해로69길', '103, 2층', '서울 노원구 노해로 69', '서울 노원구 노해로69길 103'),
        ('인천 미추홀구 백범로677번길', '9 가동', '인천 미추홀구 백범로 677', '인천 미추홀구 백범로677번길 9'),
        ('서울 동대문구 답십리로23나길', '27, 301호', '서울 동대문구 답십리로 23', '서울 동대문구 답십리로23나길 27'),
        ('서울 종로구 세종로1길', '5', '서울 종로구 세종로 1', '서울 종로구 세종로1길 5'),
    ],
)
def test_길_번호를_건물번호로_읽은_주소는_통과하지_않는다(address, detail, wrong, right):
    want = {'name': '홍길동', 'address': address, 'address_detail': detail}
    assert not shipping_matches(want, {'name': '홍길동', 'address': wrong})
    assert shipping_matches(want, {'name': '홍길동', 'address': right})


def test_건물번호가_어디에도_없는_길_주소는_번호가_붙은_결과를_통과시키지_않는다():
    want = {'name': '홍길동', 'address': '서울 영등포구 선유로9나길', 'address_detail': '두산위브 103동 1003호'}
    assert not shipping_matches(want, {'name': '홍길동', 'address': '서울 영등포구 선유로 9'})
    assert not shipping_matches(want, {'name': '홍길동', 'address': '서울 영등포구 선유로9나길 3'})
    # 사이트가 주문 주소 글자를 그대로 되읽으면(무신사: 주소칸에 원문을 넣는다) 통과
    assert shipping_matches(
        want, {'name': '홍길동', 'address': '서울 영등포구 선유로9나길 두산위브 103동 1003호'}
    )


def test_주소가_건물번호까지_있으면_길_이름이나_번호가_이어진_주소와_다르다():
    want = {'name': '홍길동', 'address': '서울 영등포구 선유로 9'}
    assert shipping_matches(want, {'name': '홍길동', 'address': '서울 영등포구 선유로 9 (문래동6가)'})
    assert not shipping_matches(want, {'name': '홍길동', 'address': '서울 영등포구 선유로9나길 8'})
    office = {'name': '김사무', 'address': '경북 경산시 사무실길 58'}
    assert not shipping_matches(office, {'name': '김사무', 'address': '경북 경산시 사무실길 580'})
    assert not shipping_matches(office, {'name': '김사무', 'address': '경북 경산시 사무실길 58-1'})
    assert shipping_matches(office, {'name': '김사무', 'address': '경북 경산시 사무실길 58 1층 101호'})


def test_결제_직전_주문서_대조는_길_이름과_번호_경계를_본다():
    assert ship_key_shown('선유로9나길8', '받는분홍길동서울영등포구선유로9나길8,103동1003호')
    assert not ship_key_shown('선유로9나길8', '받는분홍길동서울영등포구선유로9(문래동6가)')
    assert not ship_key_shown('선유로9나길8', '서울영등포구선유로9나길80')
    assert not ship_key_shown('선유로9', '서울영등포구선유로9나길8')
    assert not ship_key_shown('사무실길58', '경북경산시사무실길58-1')
    assert ship_key_shown('사무실길58', '경북경산시사무실길58,1층101호')
    assert not ship_key_shown('', '서울영등포구선유로9')


_TOUCHED_SCRIPTS = [
    'thehyundai_set_shipping', 'thehyundai_confirm_shipping', 'thehyundai_select_shipping',
    'abc_set_shipping', 'abc_select_shipping',
    'fashionplus_set_shipping', 'fashionplus_select_shipping',
    'lotteon_set_shipping', 'lotteon_select_shipping', 'lotteon_confirm_shipping',
    'ssg_set_shipping', 'ssg_select_shipping', 'ssg_confirm_shipping', 'ssg_gift_address',
    'hmall_set_shipping', 'hmall_select_shipping', 'hmall_confirm_shipping',
    'shoemaker_set_shipping', 'shoemaker_confirm_shipping', 'cm29_set_shipping',
]  # fmt: skip


@pytest.mark.parametrize('script', _TOUCHED_SCRIPTS)
def test_배송지_스크립트는_길이·숫자_제약을_지키고_옛_번호_판독식을_쓰지_않는다(script):
    import re
    from pathlib import Path

    code = (Path(__file__).parent.parent / 'site-scripts' / f'{script}.js').read_text(encoding='utf-8')
    assert len(code) <= 8000
    assert not re.search(r'\d{7,}', code)
    # '숫자+한글+길'(9나길)을 못 막던 옛 뒤보기
    assert '(?!\\d|-\\d|번길|길)' not in code
