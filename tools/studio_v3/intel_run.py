"""기업 자료 모으기와 주소 읽기를 '뒤에서 도는 실행' 장부(bg_runs)에 올린다.

있던 주소와 응답은 그대로다. 요청이 도는 동안 화면이 단계와 온 것을 ai/runs 로 보고, ai/cancel 로 그만둔다.
모으기는 다 모은 뒤 한 번 바꿔 끼우므로 그만두면 전에 모아 둔 자료가 그대로 남고, 주소 읽기는 읽는 대로 하나씩 넣는다.
"""
import secrets

import bg_runs as v3_bg_runs
import intel as v3_intel
from http_base import ApiError


class Cancelled(Exception):
    pass


def collect(server, db, tid: str, **kwargs) -> tuple:
    """(모은 묶음, 실행 번호). 그만두면 Cancelled, 같은 지원할 곳이 이미 모으는 중이면 409."""
    return _run(server, db, tid, "collect", "기업 자료 모으기", lambda: v3_intel.collect_target_intel(db, tid, **kwargs),
                busy="이 회사의 자료는 이미 모으고 있어요. 끝난 뒤 다시 눌러 주세요.",
                cancelled="자료 모으기를 그만뒀어요. 전에 모아 둔 자료는 그대로예요.", failed="자료를 모으지 못했어요.")


def read_urls(server, db, tid: str, urls: list, browser, *, confirm_home=False) -> tuple:
    """(주소마다의 결과, 실행 번호). 모으기와는 따로 돌 수 있다(저장할 때 서로 다시 읽어 합친다)."""
    opts = {"confirm_home": True} if confirm_home else {}
    return _run(server, db, tid, "read-url", "주소로 읽어 오기", lambda: v3_intel.read_user_urls(db, tid, urls, browser=browser, **opts),
                busy="이 회사의 다른 주소를 읽고 있어요. 끝난 뒤 다시 눌러 주세요.",
                cancelled="주소 읽기를 그만뒀어요. 그 전에 읽은 글이 있으면 '모아 둔 자료'에 남아 있어요.", failed="주소를 읽지 못했어요.")


def _run(server, db, tid, scope, label, work, *, busy, cancelled, failed) -> tuple:
    det = db.get_target_detail(tid) or {}
    run_id = "col_" + secrets.token_hex(8)
    try:
        server.bg_runs.reserve(run_id, "target:%s:%s" % (tid, scope), mode="collect_intel", agent_id="", target_id=tid,
                               doc_kind="intel", company=det.get("company") or "", label=label)
    except v3_bg_runs.RunConflictError:
        raise ApiError(409, "busy", busy)

    def progress(stage, found=()):
        if not server.bg_runs.note(run_id, stage=stage, found=list(dict.fromkeys(found))[-8:]):
            raise Cancelled(cancelled)

    token = v3_intel.PROGRESS.set(progress)
    try:
        result = work()
        if scope == "read-url":
            server.bg_runs.note(run_id, results=result)   # 화면을 나간 사람의 알림이 안 된 주소를 말할 수 있게
    except Exception:
        server.bg_runs.complete(run_id, status="error", error_message=failed)
        raise
    finally:
        v3_intel.PROGRESS.reset(token)
    # 마지막 진행 보고 직후 상단에서 중단해도 수집의 200 응답으로 다음 AI 분석을 시작하지 않는다.
    if not server.bg_runs.complete(run_id, status="done"):
        raise Cancelled(cancelled)
    return result, run_id
