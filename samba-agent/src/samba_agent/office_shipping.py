"""사무실로만 받는 소싱처(렉스몬드)의 받는 곳 — 이 PC 의 `samba-agent/office-shipping.json` 에서 읽는다.

저장소는 공개라 실제 이름·주소·전화를 커밋하지 않는다(.gitignore). 파일이 없거나 칸이 비면 None —
호출부는 결제하지 않고 사람에게 넘긴다(2026-12-27 사용자: 렉스몬드는 무조건 사무실로 받는다).

    {"name": "…", "road": "가상로1번길 2", "detail": "101호", "zip": "00000", "phone": "010-0000-0000"}
"""

import json
import os
from pathlib import Path

OFFICE_FILE = 'office-shipping.json'
FIELDS = ('name', 'road', 'detail', 'zip', 'phone')
_ROOT = Path(__file__).resolve().parents[2]


def load_office() -> dict[str, str] | None:
    """사무실 받는 곳 다섯 칸. 하나라도 비면 None(부분 대조로 통과시키지 않는다)."""
    path = Path(os.environ.get('SAMBA_OFFICE_SHIPPING') or _ROOT / OFFICE_FILE)
    try:
        raw = json.loads(path.read_text(encoding='utf-8'))
    except (OSError, ValueError):
        return None
    if not isinstance(raw, dict):
        return None
    out = {k: str(raw.get(k) or '').strip() for k in FIELDS}
    return out if all(out.values()) else None
