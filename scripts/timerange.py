"""时间范围解析：all | 最近N天 | 年/月/周多选（并集）。时区固定 Asia/Shanghai。"""
from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone

CN_TZ = timezone(timedelta(hours=8))

_PERIOD_RE = re.compile(r"^(\d{4})(?:-(\d{2})(?!-W))?(?:-W(\d{2}))?$")
_DAYS_RE = re.compile(r"^(\d+)d$")


@dataclass(frozen=True)
class TimeRange:
    mode: str                          # "all" | "recent" | "periods"
    since: int | None                  # unix 秒，含；intervals 的外包下界，展示用
    until: int | None                  # unix 秒，不含；intervals 的外包上界，展示用
    label: str                         # 展示用
    intervals: tuple[tuple[int, int], ...] = ()  # 离散并集，(since, until) 左含右不含；空表示无过滤


def _year_range(y: int) -> tuple[int, int]:
    since = datetime(y, 1, 1, tzinfo=CN_TZ)
    until = datetime(y + 1, 1, 1, tzinfo=CN_TZ)
    return int(since.timestamp()), int(until.timestamp())


def _month_range(y: int, m: int) -> tuple[int, int]:
    if not 1 <= m <= 12:
        raise ValueError(f"非法月份: {y}-{m:02d}")
    since = datetime(y, m, 1, tzinfo=CN_TZ)
    until = datetime(y + (m == 12), 1 if m == 12 else m + 1, 1, tzinfo=CN_TZ)
    return int(since.timestamp()), int(until.timestamp())


def _week_range(y: int, w: int) -> tuple[int, int]:
    if not 1 <= w <= 53:
        raise ValueError(f"非法周: {y}-W{w:02d}")
    since_dt = datetime.fromisocalendar(y, w, 1).replace(tzinfo=CN_TZ)
    until_dt = since_dt + timedelta(days=7)
    return int(since_dt.timestamp()), int(until_dt.timestamp())


def parse_range(spec: str, now: datetime | None = None) -> TimeRange:
    spec = spec.strip()
    now = now or datetime.now(CN_TZ)

    if spec == "all":
        return TimeRange("all", None, None, "全部", ())
    if spec == "":
        raise ValueError("时间范围不能为空")

    m = _DAYS_RE.match(spec)
    if m:
        days = int(m.group(1))
        if days <= 0:
            raise ValueError("天数必须大于 0")
        until = int(now.timestamp())
        since = until - days * 86400
        return TimeRange("recent", since, until, f"最近{days}天", ((since, until),))

    intervals: list[tuple[int, int]] = []
    parts = [p.strip() for p in spec.split(",") if p.strip()]
    if not parts:
        raise ValueError("时间范围不能为空")
    for part in parts:
        pm = _PERIOD_RE.match(part)
        if not pm:
            raise ValueError(f"无法解析的时间区间: {part!r}（支持 all、90d、2024、2025-03、2026-W02，可逗号组合）")
        y = int(pm.group(1))
        if pm.group(3):      # 2026-W02
            intervals.append(_week_range(y, int(pm.group(3))))
        elif pm.group(2):    # 2025-03
            intervals.append(_month_range(y, int(pm.group(2))))
        else:                # 2024
            intervals.append(_year_range(y))

    since = min(s for s, _ in intervals)
    until = max(u for _, u in intervals)
    return TimeRange("periods", since, until, " + ".join(parts), tuple(intervals))


def in_range(tr: TimeRange, ts: int) -> bool:
    if not tr.intervals:
        return True
    return any(s <= ts < u for s, u in tr.intervals)
