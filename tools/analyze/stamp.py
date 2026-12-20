#!/usr/bin/env python3
"""분석·현황 산출물의 결정적 생성 시각(made_at) 도우미(Mac·Windows 공통).

같은 입력 파일로 다시 실행하면 바이트가 달라지지 않도록, 벽시계(now) 대신
입력 파일들의 가장 최근 수정 시각(또는 기준 통계의 made_at)을 KST ISO 문자열로 만든다.
"""
import datetime
import pathlib
import sys

_TOOLS = pathlib.Path(__file__).resolve().parents[1]
if str(_TOOLS) not in sys.path:
    sys.path.insert(0, str(_TOOLS))
import osutil  # noqa: E402


def _parse_iso_epoch(text):
    if not text or not isinstance(text, str):
        return None
    try:
        dt = datetime.datetime.fromisoformat(text)
    except ValueError:
        return None
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=osutil.KST)
    return int(dt.timestamp())


def deterministic_made_at(paths, fallback_iso=None) -> str:
    """입력 파일들의 최대 mtime 과 fallback_iso 가운데 가장 최신 시각을 KST ISO 문자열로 돌려준다."""
    stamps = []
    for p in paths or ():
        if not p:
            continue
        try:
            st = pathlib.Path(p).stat()
            stamps.append(int(st.st_mtime))
        except OSError:
            pass
    if isinstance(fallback_iso, (list, tuple)):
        for iso in fallback_iso:
            ts = _parse_iso_epoch(iso)
            if ts is not None:
                stamps.append(ts)
    elif fallback_iso:
        ts = _parse_iso_epoch(fallback_iso)
        if ts is not None:
            stamps.append(ts)
    if stamps:
        return datetime.datetime.fromtimestamp(max(stamps), tz=osutil.KST).isoformat(timespec="seconds")
    return datetime.datetime.now(osutil.KST).isoformat(timespec="seconds")
