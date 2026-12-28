"""상태 · AI 도구 · 설정 · 백업 · 업데이트."""
import ai as v3_ai
import ai_preflight as v3_ai_preflight
import cli_models
import db as v3_db
import pdf_gen as v3_pdf
from http_base import ApiError


def _public_settings(s: dict) -> dict:
    """API 응답에 DART 인증키 평문이 나가지 않도록 마스킹하고 존재 여부만 알린다."""
    out = dict(s or {})
    has_key = bool(str(out.get("dart_api_key") or "").strip())
    out["dart_api_key"] = ""
    out["has_dart_api_key"] = has_key
    return out


def updates(req, method, segs, query):
    from release import upgrade
    action = segs[1]
    updates = req.server.updates
    try:
        if action == "status" and method == "GET":
            result = updates.status()
        elif action in ("check", "install", "preference", "session", "restart") and method == "POST":
            body = req._read_json()
            if not isinstance(body, dict):
                raise upgrade.UpdateError("업데이트 요청이 올바르지 않아요.")
            if action in ("check", "install"):
                result = updates.run(action, body.get("digest"))
            elif action == "preference":
                result = updates.preference(body.get("enabled"))
            elif action == "session":
                req.server.note_update_tab(body.get("tab"))
                result = updates.status()
            else:
                result = req.server.prepare_update_restart(body.get("tab"))
        else:
            raise ApiError(404, "not_found", "경로를 찾을 수 없어요.")
    except upgrade.UpdateError as exc:
        raise ApiError(400, "update", str(exc))
    except (OSError, ValueError, RuntimeError, upgrade.zipfile.BadZipFile):
        raise ApiError(400, "update", "새 판을 준비하지 못했어요. 기존 판은 그대로예요.")
    return req.send_json(200, dict(result, instance=req.server.started))


def health(req, method, segs, query):
    db = req.server.db
    return req.send_json(200, {
        "ok": True,
        "version": 3,
        "db_dir": db.db_dir.name,
        "agents": v3_ai_preflight.enrich_agents(v3_ai.AGENTS.list()),
        "platform": v3_ai_preflight.current_platform(),
        "settings": _public_settings(db.get_settings()),
        "job_groups": v3_db.list_job_groups(),
        "chrome_available": bool(v3_pdf.find_chrome()),
    })


def agents(req, method, segs, query):
    return req.send_json(200, {
        "agents": v3_ai_preflight.enrich_agents(v3_ai.AGENTS.list()),
        "platform": v3_ai_preflight.current_platform(),
    })


def agents_models(req, method, segs, query):
    refresh = (query.get("refresh") or [""])[0] == "1"
    agent = (query.get("agent") or [""])[0]
    if agent and agent not in v3_ai_preflight.KNOWN_AGENT_IDS:
        raise ApiError(400, "bad_agent", "목록을 읽을 AI를 확인해 주세요.")
    options = {"agent": agent} if agent else {}
    return req.send_json(200, {"models": cli_models.discover_all(refresh=refresh, **options)})


def agents_refresh(req, method, segs, query):
    agents = v3_ai.AGENTS.refresh()
    cli_models.clear_cache()
    return req.send_json(200, {
        "agents": v3_ai_preflight.enrich_agents(agents),
        "platform": v3_ai_preflight.current_platform(),
    })


def settings_get(req, method, segs, query):
    db = req.server.db
    return req.send_json(200, _public_settings(db.get_settings()))


def settings_put(req, method, segs, query):
    db = req.server.db
    patch = req._read_json()
    if "font_size" in patch and patch["font_size"] is not None:
        try:
            fs_val = int(patch["font_size"])
        except (TypeError, ValueError):
            fs_val = -1
        if fs_val not in v3_db.VALID_FONT_SIZES:
            return req.send_json(
                400,
                {"error": "글자 크기는 작게(13) · 보통(15) · 크게(17) 가운데 하나를 골라 주세요.", "code": "bad_request"},
            )
        patch["font_size"] = fs_val
    ai_opts = patch.get("ai_options")
    if isinstance(ai_opts, dict):
        for aid in ("claude", "codex", "gemini"):
            aopt = ai_opts.get(aid)
            if not isinstance(aopt, dict):
                continue
            if "model" in aopt:
                raw_m = str(aopt.get("model") or "").strip()
                if raw_m and not v3_db._clean_ai_model(raw_m):
                    return req.send_json(
                        400,
                        {"error": "모델 이름은 영문이나 숫자로 시작하고, 영문·숫자·._:/@-만 넣을 수 있어요.", "code": "bad_request"},
                    )
            if "effort" in aopt:
                raw_e = str(aopt.get("effort") or "").strip()
                if raw_e and raw_e not in v3_db._VALID_AI_EFFORTS[aid]:
                    return req.send_json(
                        400,
                        {"error": "선택한 생각하는 세기를 이 AI에서 쓸 수 없어요.", "code": "bad_request"},
                    )
    return req.send_json(200, _public_settings(db.save_settings(patch)))


def backup(req, method, segs, query):
    import backup_api as v3_backup_api  # noqa: E402
    return v3_backup_api.handle_api(req, method, segs, query)


ROUTES = [
    ('*', r"updates/[^/]+", updates),
    ('GET', r"health", health),
    ('GET', r"agents/models", agents_models),
    ('GET', r"agents", agents),
    ('POST', r"agents/refresh", agents_refresh),
    ('GET', r"settings", settings_get),
    ('PUT', r"settings", settings_put),
    ('*', r"backup(/.*)?", backup),
]
