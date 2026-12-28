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


class LastWrites:
    """기록마다 마지막으로 저장한 것(어느 판에서 어느 판으로, 무엇을). 같은 저장이 두 번 닿은 것을 겹침으로 알리지 않는 데 쓴다.

    치자마자 탭을 옮기면 칸을 떠날 때의 저장과 화면이 가려질 때의 저장이 한꺼번에 나가고, 차례가 뒤바뀌어 닿을 수 있다.
    늦게 닿은 것이 앞의 것과 같은 판에서 나왔고 보낸 것도 그 안에 다 있으면 이미 저장된 것이다. 판을 또 올리지 않는다.
    메모리에만 둔다: 서버를 다시 띄우면 예전처럼 겹침으로 알린다.
    """

    def __init__(self):
        self._last = {}
        self._attached = {}

    def note(self, rid: str, prev: str, now: str, patch: dict) -> None:
        self._last[rid] = (str(prev or ""), str(now), {k: v for k, v in patch.items() if k != "expected_updated_at"})

    def note_attached(self, rid: str, prev: str, now: str) -> None:
        """파일을 붙이거나 떼면 판은 오르지만 글은 그대로다. 앞의 판에서 고친 글은 겹친 것이 아니다."""
        self._attached.setdefault(rid, {})[str(prev or "")] = str(now)
        last = self._last.get(rid)
        if last and last[1] == str(prev or ""):
            self._last[rid] = (last[0], str(now), last[2])

    def only_attached_since(self, rid: str, cur: dict, patch: dict) -> bool:
        """patch 가 나온 판 뒤로 바뀐 것이 붙인 파일뿐인가."""
        steps, at = self._attached.get(rid) or {}, str(patch.get("expected_updated_at") or "")
        while at in steps:
            at = steps[at]
        return bool(at) and at == str(cur.get("updated_at") or "")

    def has(self, rid: str, cur: dict, patch: dict) -> bool:
        prev, now, wrote = self._last.get(rid) or ("", "", {})
        expected = str(patch.get("expected_updated_at") or "")
        sent = {k: v for k, v in patch.items() if k != "expected_updated_at"}
        if not expected or expected != prev or now != str(cur.get("updated_at") or "") or not sent:
            return False
        blocks, wrote_blocks = sent.pop("blocks", None), wrote.get("blocks")      # 경험 카드의 칸은 고친 것만 온다
        if blocks is not None and not (isinstance(blocks, dict) and isinstance(wrote_blocks, dict)
                                       and all(k in wrote_blocks and wrote_blocks[k] == v for k, v in blocks.items())):
            return False
        return all(k in wrote and wrote[k] == v for k, v in sent.items())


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
