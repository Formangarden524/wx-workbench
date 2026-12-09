from datetime import datetime
from pathlib import Path
import pytest
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts"))
import timerange

NOW = datetime(2026, 12, 8, 12, 0, 0, tzinfo=timerange.CN_TZ)


def test_all():
    tr = timerange.parse_range("all", NOW)
    assert tr.mode == "all" and tr.since is None and tr.until is None
    assert timerange.in_range(tr, 1000000000)


def test_recent_90d():
    tr = timerange.parse_range("90d", NOW)
    assert tr.mode == "recent"
    assert tr.until == int(NOW.timestamp())
    assert timerange.in_range(tr, int(NOW.timestamp()) - 80 * 86400)
    assert not timerange.in_range(tr, int(NOW.timestamp()) - 91 * 86400)


def test_year():
    tr = timerange.parse_range("2024", NOW)
    since = datetime(2024, 1, 1, tzinfo=timerange.CN_TZ).timestamp()
    until = datetime(2025, 1, 1, tzinfo=timerange.CN_TZ).timestamp()
    assert tr.since == since and tr.until == until
    assert timerange.in_range(tr, int(datetime(2024, 6, 1, tzinfo=timerange.CN_TZ).timestamp()))
    assert not timerange.in_range(tr, int(datetime(2025, 6, 1, tzinfo=timerange.CN_TZ).timestamp()))


def test_month():
    tr = timerange.parse_range("2025-03", NOW)
    since = datetime(2025, 3, 1, tzinfo=timerange.CN_TZ).timestamp()
    until = datetime(2025, 4, 1, tzinfo=timerange.CN_TZ).timestamp()
    assert tr.since == since and tr.until == until


def test_iso_week():
    # 2026-W01：ISO 周一为 2025-12-29（2026-01-01 是周四，跨年周）
    tr = timerange.parse_range("2026-W01", NOW)
    since = datetime(2025, 12, 29, tzinfo=timerange.CN_TZ).timestamp()
    until = datetime(2026, 1, 5, tzinfo=timerange.CN_TZ).timestamp()
    assert tr.since == since and tr.until == until


def test_union_periods():
    tr = timerange.parse_range("2024,2025-03", NOW)
    since24 = datetime(2024, 1, 1, tzinfo=timerange.CN_TZ).timestamp()
    until25m3 = datetime(2025, 4, 1, tzinfo=timerange.CN_TZ).timestamp()
    assert tr.mode == "periods"
    assert tr.since == since24 and tr.until == until25m3


def test_invalid():
    with pytest.raises(ValueError):
        timerange.parse_range("去年", NOW)
    with pytest.raises(ValueError):
        timerange.parse_range("2025-13", NOW)
    with pytest.raises(ValueError):
        timerange.parse_range("0d", NOW)


def test_union_excludes_gap():
    tr = timerange.parse_range("2024,2026", NOW)
    assert tr.mode == "periods"
    assert len(tr.intervals) == 2
    ts24 = int(datetime(2024, 6, 1, tzinfo=timerange.CN_TZ).timestamp())
    ts25 = int(datetime(2025, 6, 1, tzinfo=timerange.CN_TZ).timestamp())
    ts26 = int(datetime(2026, 6, 1, tzinfo=timerange.CN_TZ).timestamp())
    assert timerange.in_range(tr, ts24)
    assert timerange.in_range(tr, ts26)
    assert not timerange.in_range(tr, ts25)


def test_recent_single_interval():
    tr = timerange.parse_range("30d", NOW)
    assert len(tr.intervals) == 1
    s, u = tr.intervals[0]
    assert s == tr.since and u == tr.until
    assert timerange.in_range(tr, u - 1)
    assert not timerange.in_range(tr, u)
