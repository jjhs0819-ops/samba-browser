# 무신사머니 상품권 채우기 중(MUSINSA_HOLD.json)에는 로봇이 무신사·29CM 작업을 집지 않고 대기열에 둔다
import json
import os
import time

from samba_agent.ops import musinsa_hold
from samba_agent.queue.db import JobQueue
from samba_agent.queue.worker import musinsa_hold_sources


def _hold_file(tmp_path, monkeypatch, *, pid=None, since=None):
    p = tmp_path / 'MUSINSA_HOLD.json'
    monkeypatch.setattr(musinsa_hold, 'HOLD_FILE', p)
    if pid is not None:
        p.write_text(
            json.dumps({'pid': pid, 'since': since or time.time(), 'reason': '상품권 채우기', 'phone': 'X'}),
            encoding='utf-8',
        )
    return p


def test_보류_파일이_없으면_건너뛰는_소싱처가_없다(tmp_path, monkeypatch):
    _hold_file(tmp_path, monkeypatch)
    assert musinsa_hold_sources() == ()


def test_채우기_중이면_무신사와_29CM을_건너뛴다(tmp_path, monkeypatch):
    _hold_file(tmp_path, monkeypatch, pid=os.getpid())
    got = musinsa_hold_sources()
    assert 'MUSINSA' in got and '29CM' in got


def test_주인이_죽은_보류_파일은_지우고_막지_않는다(tmp_path, monkeypatch):
    p = _hold_file(tmp_path, monkeypatch, pid=999_999_999)
    assert musinsa_hold_sources() == ()
    assert not p.exists()


def test_보류_판정이_터져도_구매_큐는_멈추지_않는다(monkeypatch):
    def boom(*_a, **_k):
        raise RuntimeError('판정 실패')

    monkeypatch.setattr(musinsa_hold, 'active', boom)
    assert musinsa_hold_sources() == ()


def test_채우기_중엔_무신사_작업을_남기고_다른_소싱처를_집는다(tmp_path, monkeypatch):
    _hold_file(tmp_path, monkeypatch, pid=os.getpid())
    q = JobQueue(tmp_path / 'jobs.sqlite')
    q.enqueue('MS1', 'intake', {'source': 'MUSINSA'}, None)
    q.enqueue('LO1', 'intake', {'source': 'LOTTEON'}, None)
    got = q.claim(skip_sources=musinsa_hold_sources())
    assert got is not None and got.order_no == 'LO1'
    q.finish(got.id, 'done')
    assert q.claim(skip_sources=musinsa_hold_sources()) is None
    # 채우기가 끝나면(보류 파일 없음) 다음 회차에 그대로 집는다
    musinsa_hold.HOLD_FILE.unlink()
    again = q.claim(skip_sources=musinsa_hold_sources())
    assert again is not None and again.order_no == 'MS1'
