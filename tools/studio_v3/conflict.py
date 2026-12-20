"""낙관적 잠금(expected_updated_at) 충돌 검사와 단조 증가 시각 생성 도우미(u9-04)."""

import datetime


class ConflictError(Exception):
    """클라이언트가 알고 있는 updated_at과 서버의 현재 updated_at이 다를 때 발생."""

    def __init__(self, current: dict, message: str = "다른 창에서 더 나중에 저장한 글이 있어요."):
        super().__init__(message)
        self.current = current


def check_expected_updated_at(cur: dict, patch: dict) -> None:
    """patch에 expected_updated_at이 있을 때만 서버의 현재 updated_at과 비교해 다르면 ConflictError를 낸다."""
    if not isinstance(patch, dict):
        return
    expected = patch.get("expected_updated_at")
    if expected is None or expected == "":
        return
    current_ts = str(cur.get("updated_at") or "")
    if str(expected) != current_ts:
        raise ConflictError(cur)


def check_document_version(output: dict, expected, *, source=False) -> None:
    """다른 창이 바꾼 서류를 교체하거나 미리 보기와 다른 원본을 가져오지 않는다."""
    if expected is None:
        return  # 예전 클라이언트
    if not expected or not output or output.get("updated_at") != expected:
        msg = ("가져올 서류가 바뀌었어요. 가져오기 창을 다시 열어 확인해 주세요." if source else
               "다른 창에서 서류가 바뀌었어요. 화면을 새로 고쳐 최신 글을 확인해 주세요.")
        raise ConflictError(output or {}, msg)


def next_updated_at(prev_ts: str = "") -> str:
    """같은 초 안에 연속 저장해도 updated_at이 반드시 직전 값보다 커지도록 마이크로초 단위 ISO 시각을 만든다."""
    now_dt = datetime.datetime.now().astimezone()
    prev = str(prev_ts or "")
    if prev:
        try:
            prev_dt = datetime.datetime.fromisoformat(prev)
            if prev_dt.tzinfo is None:
                prev_dt = prev_dt.astimezone()
            if now_dt <= prev_dt:
                now_dt = (prev_dt + datetime.timedelta(microseconds=1)).astimezone()
        except (ValueError, OverflowError):
            pass
    return now_dt.isoformat(timespec="microseconds")
