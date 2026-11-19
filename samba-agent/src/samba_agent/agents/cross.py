"""여러 소싱처 교차 견적의 순수 규칙(GS샵 → 더현대·롯데온, 사용자 2026-11-15·16).

브라우저 없이 시험할 수 있게 규칙만 모았다 — 품번 정리, 교차 전용 옵션 대조, 넘어가는 문턱, 순위.
구매 에이전트(buyer._cross_compare_multi)가 이 규칙으로 판정한다.
"""

import re
from collections.abc import Iterable

# 품번 꼬리의 판매처 표시(GS 수집 품번 'DUW23647_LJJ'·'YYYMW24146Z1-JSGS'·'IQ9431-007-BSE') — 글자만 있는 마디
_SELLER_TAG = re.compile(r'[-_]([A-Za-z]{1,6})$')


def alnum_key(text: str | None) -> str:
    """비교용 품번 키 — 영숫자만 남기고 대문자로."""
    return re.sub(r'[^A-Z0-9]', '', (text or '').upper())


def valid_style_key(key: str) -> bool:
    """교차 비교에 쓸 수 있는 품번 키 — 영숫자 6자 이상 + 숫자 포함(설계서 §10)."""
    return len(key) >= 6 and bool(re.search(r'\d', key))


def style_base(style: str | None) -> str:
    """수집 품번에서 판매처 꼬리를 뗀 기본 품번(구분자 유지 — 검색어로 쓴다). 품번이 아니면 ''.

    'DUW26193_JL-AS-S' → 'DUW26193' · 'IQ9431-007-BSE' → 'IQ9431-007'(숫자 마디는 색 코드라 남긴다)
    한글이 섞이면('넥리스라이트제로다운자켓-1JJ') 품번이 아니다.
    """
    s = (style or '').strip()
    if not s or re.search(r'[^A-Za-z0-9\-_ ]', s):
        return ''
    while True:
        m = _SELLER_TAG.search(s)
        if not m or not valid_style_key(alnum_key(s[: m.start()])):
            break
        s = s[: m.start()]
    return s if valid_style_key(alnum_key(s)) else ''


# 색 묶음 — 사이트마다 색 이름이 달라('블랙(BLK)'·'BLACK'·'검정') 묶음으로 대조한다
_COLOR_GROUPS: dict[str, tuple[str, ...]] = {
    'black': ('블랙', '검정', 'black', 'blk'),
    'white': ('화이트', '흰색', 'white', 'wht'),
    'ivory': ('아이보리', '크림', 'ivory', 'cream'),
    'navy': ('네이비', '남색', 'navy', 'nvy'),
    'blue': ('블루', '파랑', 'blue'),
    'gray': ('그레이', '회색', '차콜', '멜란지', 'gray', 'grey', 'charcoal', 'melange'),
    'beige': ('베이지', 'beige'),
    'brown': ('브라운', '갈색', '카멜', '모카', 'brown', 'camel', 'mocha'),
    'green': ('그린', '초록', 'green'),
    'khaki': ('카키', '올리브', 'khaki', 'olive'),
    'red': ('레드', '빨강', '버건디', '와인', 'red', 'burgundy', 'wine'),
    'pink': ('핑크', 'pink'),
    'yellow': ('옐로우', '옐로', '노랑', 'yellow'),
    'orange': ('오렌지', 'orange'),
    'purple': ('퍼플', '보라', '라벤더', 'purple', 'lavender'),
    'silver': ('실버', 'silver'),
    'gold': ('골드', 'gold'),
    'mint': ('민트', 'mint'),
}
_LETTER_SIZES = {
    'XXXS': 'XXXS',
    'XXS': 'XXS',
    'XS': 'XS',
    'S': 'S',
    'M': 'M',
    'L': 'L',
    'XL': 'XL',
    'XXL': 'XXL',
    '2XL': 'XXL',
    'XXXL': 'XXXL',
    '3XL': 'XXXL',
    '4XL': '4XL',
    'FREE': 'FREE',
    'F': 'FREE',
    'OS': 'FREE',
    'ONESIZE': 'FREE',
}


def _strip_codes(text: str) -> str:
    """옵션 앞 '[00006]' 같은 단품 번호를 뗀다."""
    return re.sub(r'\[\d+\]', ' ', text or '')


def color_groups(text: str | None) -> set[str]:
    """글자에 든 색 묶음. 영문은 낱말 경계로, 한글은 포함으로 본다('다크네이비' → navy)."""
    low = _strip_codes(text or '').lower()
    out: set[str] = set()
    for group, words in _COLOR_GROUPS.items():
        for w in words:
            if re.fullmatch(r'[a-z]+', w):
                if re.search(rf'(?<![a-z]){w}(?![a-z])', low):
                    out.add(group)
            elif w in low:
                out.add(group)
    return out


def _drop_color_codes(text: str) -> str:
    """색 이름에 붙은 색 코드를 지운다 — '블랙(105)'의 105·'007실버'의 007 은 사이즈가 아니다."""
    t = _strip_codes(text)
    words = [w for ws in _COLOR_GROUPS.values() for w in ws]
    alt = '|'.join(sorted((re.escape(w) for w in words), key=len, reverse=True))
    t = re.sub(rf'({alt})\s*\([^)]*\)', r'\1', t, flags=re.IGNORECASE)
    t = re.sub(r'\d+(?=[가-힣])', ' ', t)
    return t


def size_tokens(text: str | None) -> tuple[set[str], set[str]]:
    """(숫자 사이즈, 글자 사이즈). 숫자는 두세 자리만(앞 0 제거 — '095' = 95), 'cm' 꼬리는 뗀다."""
    t = _drop_color_codes(text or '')
    nums = {
        str(int(n))
        for n in re.findall(
            r'(?<![\dA-Za-z])(\d{2,3})(?:\s*cm)?(?![\dA-Za-z])', t, flags=re.IGNORECASE
        )
    }
    nums |= {str(int(n)) for n in re.findall(r'(?<![\dA-Za-z])(\d{2,3})cm', t, flags=re.IGNORECASE)}
    letters = {
        _LETTER_SIZES[x.upper()]
        for x in re.findall(
            r'(?<![A-Za-z0-9])(XXXS|XXS|XS|S|M|L|XL|XXL|2XL|XXXL|3XL|4XL|FREE|F|OS|ONESIZE)(?![A-Za-z0-9])',
            t,
            flags=re.IGNORECASE,
        )
    }
    return nums, letters


def _unknown_words(text: str) -> bool:
    """색도 사이즈도 아닌 한글 낱말이 남는가(예: '멀티', '혼합') — 남으면 대조가 애매하다."""
    t = _drop_color_codes(text).lower()
    for ws in _COLOR_GROUPS.values():
        for w in sorted(ws, key=len, reverse=True):
            t = t.replace(w, ' ')
    for w in ('다크', '라이트', '딥', '연', '진', '오프', '색상', '컬러', '사이즈', '단일', '공용'):
        t = t.replace(w, ' ')
    return bool(re.search(r'[가-힣]{2,}', t))


def cross_option_ok(
    order_option: str | None, selected: str | None, product_name: str | None = None
) -> tuple[bool, str]:
    """교차 구매 옵션 대조 — 색 묶음·사이즈 정확일치. 애매하면 (False, 사유) 로 그 사이트를 뺀다.

    order_option = GS샵 주문 옵션, selected = 다른 사이트 주문서에 담긴 옵션(되읽기),
    product_name = 다른 사이트 상품명(옵션에 색이 없을 때 색을 여기서 본다 — 색별로 따로 올린 상품).
    """
    want = (order_option or '').strip()
    got = (selected or '').strip()
    if not want:
        return True, '주문 옵션 없음'
    if not got:
        return False, '다른 사이트 주문서 옵션을 못 읽음'
    if _unknown_words(want):
        return False, f'주문 옵션 [{want}] 에 색·사이즈로 못 읽는 말이 있다'
    n_o, l_o = size_tokens(want)
    n_s, l_s = size_tokens(got)
    if n_o or l_o:
        if not (n_o & n_s or l_o & l_s):
            return False, f'사이즈 불일치 [{want}] vs [{got}]'
        if n_o and n_s and not n_o & n_s:
            return False, f'숫자 사이즈 불일치 [{want}] vs [{got}]'
        if l_o and l_s and not l_o & l_s:
            return False, f'글자 사이즈 불일치 [{want}] vs [{got}]'
    elif n_s or l_s:
        return False, f'주문엔 사이즈가 없는데 [{got}] 에 사이즈가 있다'
    g_o = color_groups(want)
    if g_o:
        g_s = color_groups(got) or color_groups(product_name)
        if not g_s:
            return False, f'다른 사이트 옵션·상품명에서 색을 못 읽음 [{got}]'
        if g_s != g_o:
            return False, f'색 불일치 [{want}] vs [{got}]'
    return True, '색·사이즈 일치'


def cross_beats(own: float, other: float, min_won: float, min_pct: float) -> bool:
    """다른 사이트가 이 사이트보다 문턱 이상 싼가 — min_won 원 이상 그리고 min_pct % 이상(사용자 2026-11-16).

    이 사이트 견적이 없으면(inf) 다른 사이트 견적만 있어도 넘어간다. 동률은 넘어가지 않는다.
    """
    if other <= 0:
        return False
    if own == float('inf'):
        return True
    gap = own - other
    return gap > 0 and gap >= min_won and gap >= own * min_pct / 100


def rank_quotes(quotes: Iterable[tuple[str, float]]) -> list[tuple[str, float]]:
    """(소싱처, 원가) 를 원가 오름차순으로. 같으면 넣은 순서(교차 짝 목록 순서) — 안정 정렬."""
    return sorted([(s, c) for s, c in quotes if c > 0], key=lambda x: x[1])


def prefer_color(
    cands: list[dict[str, object]], order_option: str | None
) -> list[dict[str, object]]:
    """주문 옵션 색과 상품명 색이 같은 후보를 앞으로(안정 정렬) — 색마다 상품이 따로인 사이트(무신사 '…_Black')에서
    견적 3곳 안에 맞는 색이 들게 한다(2026-11-19). 주문 옵션에 색이 없으면 그대로.
    """
    want = color_groups(order_option)
    if not want:
        return list(cands)
    return sorted(cands, key=lambda c: 0 if color_groups(str(c.get('name') or '')) == want else 1)
