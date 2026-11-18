# GS샵 자정 전후(23:45~00:12 KST) 결제 보류 시간엔 GS샵 작업을 집지 않는다(실기 2026-11-18 2026111781BF1A)
from datetime import UTC, datetime

from samba_agent.queue.db import JobQueue
from samba_agent.queue.worker import hold_sources_now


def test_자정_전후엔_GS샵만_보류한다():
    assert hold_sources_now(datetime(2026, 11, 17, 15, 0, tzinfo=UTC)) == ('GSShop',)  # 00:00 KST
    assert hold_sources_now(datetime(2026, 11, 17, 14, 46, tzinfo=UTC)) == ('GSShop',)  # 23:46
    assert hold_sources_now(datetime(2026, 11, 17, 15, 12, tzinfo=UTC)) == ()  # 00:12
    assert hold_sources_now(datetime(2026, 11, 17, 6, 0, tzinfo=UTC)) == ()  # 15:00


def test_보류_소싱처는_건너뛰고_다른_작업을_집는다(tmp_path):
    q = JobQueue(tmp_path / 'jobs.sqlite')
    gs = q.enqueue('GS1', 'intake', {'source': 'GSShop'}, None)
    ms = q.enqueue('MS1', 'intake', {'source': 'MUSINSA'}, None)
    got = q.claim(skip_sources=('GSShop',))
    assert got is not None and got.order_no == 'MS1'
    q.finish(got.id, 'done')
    assert q.claim(skip_sources=('GSShop',)) is None
    again = q.claim()
    assert again is not None and again.order_no == 'GS1'
    assert gs and ms
