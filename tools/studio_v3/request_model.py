"""이번 요청에만 쓸 AI 선택을 검증한다."""
import ai_preflight
import cli_models
import db
from ai import base_ai
from http_base import ApiError


def _catalog_model(agent_id: str, model: str):
    """고른 연결의 로컬 캐시에서 지정 모델이나 세기가 알려진 기본 모델을 찾는다."""
    catalog = cli_models.local_catalog(agent_id, True)
    if model:
        return next((item for item in catalog["models"] if item["id"] == model), None)
    return next((item for item in catalog["models"] if item["is_default"] and item["efforts"]), None)


def request_options(body: dict) -> dict:
    """대화와 일반 요청에 같은 형식 검사를 쓴다. 기본값은 설정에서 읽도록 비워 둔다."""
    if not isinstance(body, dict):
        raise ApiError(400, "bad_request", "AI 요청 형식을 확인해 주세요.")
    agent = body.get("agent")
    if agent is not None and not isinstance(agent, str):
        raise ApiError(400, "bad_request", "선택한 AI 형식을 확인해 주세요.")
    if agent and agent not in ai_preflight.KNOWN_AGENT_IDS:
        raise ApiError(400, "bad_agent", "선택한 AI를 찾지 못했어요. 설정에서 사용할 AI를 다시 확인해 주세요.")
    if "ai_choice" not in body:
        return {"agent": agent} if agent else {}
    choice = _clean(body["ai_choice"], agent)
    return {"agent": choice["agent"], "ai_choice": choice}


def _clean(ai_choice: dict, agent_override: str = None) -> dict:
    if (not isinstance(ai_choice, dict) or ai_choice.keys() != {"agent", "model", "effort"}
            or not all(isinstance(value, str) for value in ai_choice.values())):
        raise ApiError(400, "bad_request", "이번에 쓸 AI 연결, 모델, 생각하는 세기를 함께 골라 주세요.")

    agent_id = ai_choice["agent"]
    if agent_id not in db._VALID_AI_EFFORTS:
        raise ApiError(400, "bad_request", "AI 연결은 Claude Code, Codex, Gemini 중에서 골라 주세요.")
    if agent_override is not None and (
        not isinstance(agent_override, str) or agent_override.strip() not in ("", agent_id)
    ):
        raise ApiError(400, "bad_request", "이번에 고른 AI 연결이 요청의 연결과 달라요. 연결을 다시 골라 주세요.")

    model = db._clean_ai_model(ai_choice["model"])
    if ai_choice["model"] and not model:
        raise ApiError(400, "bad_request", "모델 이름은 영문이나 숫자로 시작하고, 영문·숫자·._:/@-를 써서 120자까지 입력할 수 있어요.")
    effort = ai_choice["effort"].strip()
    if effort not in db._VALID_AI_EFFORTS[agent_id] or (ai_choice["effort"] and not effort):
        raise ApiError(400, "bad_request", "이 AI 연결에서 쓸 수 있는 생각하는 세기를 골라 주세요.")

    return {"agent": agent_id, "model": model, "effort": effort}


def resolve(settings: dict, ai_choice: dict, *, agent_override: str = None) -> tuple[dict, dict]:
    """정규화한 선택과 로컬 설치 정보를 돌려준다. 설치되지 않아도 선택은 유지한다."""
    choice = _clean(ai_choice, agent_override)
    agent_id, model, effort = choice["agent"], choice["model"], choice["effort"]
    _, agent = ai_preflight.resolve_selected_agent(settings, agent_override=agent_id)
    if agent_id == "gemini":
        # 모델 이름에 묶인 세기는 agy를 실행하지 않고 실제 명령과 같은 규칙으로 읽는다.
        fixed = base_ai.gemini_effort(model, None)
        if fixed and effort and effort != fixed:
            raise ApiError(400, "bad_request", "이 Gemini 모델은 생각하는 세기가 정해져 있어요. 모델에 맞는 세기를 골라 주세요.")
        effort = fixed or effort
    elif effort and agent.get("installed"):
        item = _catalog_model(agent_id, model)
        # 세기 정보가 없는 별칭이나 직접 입력한 이름에는 연결이 지원하는 세기를 허용한다.
        if item and (item["efforts"] or item["section"] != "alias") and effort not in item["efforts"]:
            raise ApiError(400, "bad_request", "이 모델에서 쓸 수 있는 생각하는 세기를 골라 주세요.")

    return {"agent": agent_id, "model": model, "effort": effort}, agent
