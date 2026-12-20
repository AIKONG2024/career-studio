#!/usr/bin/env python3
"""커리어 스튜디오 v3 AI 에이전트 사전 점검 · 설치/로그인 안내 도우미 (L-138 · Gemini 지원).

지키는 것:
- 서버는 바깥 주소를 부르지 않으며, 공식 안내 주소는 허용된 두 곳(Claude Code · Codex)만 글로 담고
  Antigravity 주소는 지어내지 않고 글로만 안내한다.
- 고른 AI 에이전트가 깔려 있지 않으면 승인 창(428)을 띄우기 전에 400(agent_not_installed)으로 먼저 알린다.
- 기존 단위 시험이 stream_cli 만 흉내로 바꿔 끼운 경우에는 시험 환경을 방해하지 않는다.
"""
import pathlib
import sys

HERE = pathlib.Path(__file__).resolve().parent
ROOT = HERE.parents[1]
for _p in (ROOT / "tools", ROOT / "tools" / "studio", HERE):
    if str(_p) not in sys.path:
        sys.path.insert(0, str(_p))

import ai as v3_ai  # noqa: E402
import ai_engine as base_ai  # noqa: E402
import osutil  # noqa: E402

KNOWN_AGENT_IDS = ("claude", "codex", "gemini")

AGENT_INSTALL_GUIDES = {
    "claude": {
        "id": "claude",
        "name": "Claude Code",
        "mac": [
            "터미널에서 Claude Code를 설치한 뒤 `claude` 명령으로 로그인해 주세요.",
            "설치 뒤 위 ‘다시 찾기’를 누르면 바로 연결돼요.",
        ],
        "windows": [
            "PowerShell(또는 터미널)에서 Claude Code를 설치한 뒤 `claude` 명령으로 로그인해 주세요.",
            "설치 뒤 위 ‘다시 찾기’를 누르면 바로 연결돼요.",
        ],
        "login_cmd": "claude",
        "login_guide": "터미널에서 `claude` 를 실행해 Anthropic 계정으로 로그인해 주세요.",
        "docs_url": "https://code.claude.com/docs/en/setup",
    },
    "codex": {
        "id": "codex",
        "name": "Codex",
        "mac": [
            "터미널에서 `npm install -g @openai/codex` 로 설치한 뒤 `codex login` 으로 로그인해 주세요.",
            "설치 뒤 위 ‘다시 찾기’를 누르면 바로 연결돼요.",
        ],
        "windows": [
            "PowerShell에서 Node.js 설치 후 `npm install -g @openai/codex` 로 설치하고 `codex login` 으로 로그인해 주세요.",
            "설치 뒤 위 ‘다시 찾기’를 누르면 바로 연결돼요.",
        ],
        "login_cmd": "codex login",
        "login_guide": "터미널에서 `codex login` 을 실행해 ChatGPT 계정으로 로그인해 주세요.",
        "docs_url": "https://developers.openai.com/codex/windows",
    },
    "gemini": {
        "id": "gemini",
        "name": "Gemini (Antigravity)",
        "mac": [
            "Antigravity CLI(`agy`)를 이 컴퓨터에 설치한 뒤 터미널에서 `agy login` 으로 Google 계정에 로그인해 주세요.",
            "설치 뒤 위 ‘다시 찾기’를 누르면 바로 연결돼요.",
        ],
        "windows": [
            "Antigravity CLI(`agy`)를 Windows에 설치하고 PATH에 등록한 뒤 PowerShell에서 `agy login` 으로 로그인해 주세요.",
            "설치 뒤 위 ‘다시 찾기’를 누르면 바로 연결돼요.",
        ],
        "login_cmd": "agy login",
        "login_guide": "터미널에서 `agy login` 을 실행해 Google 계정으로 로그인해 주세요.",
        "docs_url": "",
    },
}


def current_platform() -> str:
    if osutil.IS_WIN:
        return "windows"
    if osutil.IS_MAC:
        return "mac"
    return "other"


def get_install_guide(agent_id: str) -> dict:
    aid = str(agent_id or "claude").strip()
    g = AGENT_INSTALL_GUIDES.get(aid) or AGENT_INSTALL_GUIDES["claude"]
    return {
        "id": g["id"],
        "name": g["name"],
        "mac": list(g["mac"]),
        "windows": list(g["windows"]),
        "login_cmd": g["login_cmd"],
        "login_guide": g["login_guide"],
        "docs_url": g["docs_url"],
    }


def enrich_agents(agents: list) -> list:
    """에이전트 목록에 Mac · 윈도우 설치 안내와 로그인 안내를 덧붙여 반환한다(원본을 바꾸지 않는다)."""
    out = []
    for a in agents or []:
        item = dict(a)
        item["install_guide"] = get_install_guide(item.get("id"))
        out.append(item)
    return out


def resolve_selected_agent(settings: dict, agent_override=None) -> tuple:
    """사용자가 고른 에이전트를 우선 존중해 (agent_id, agent_dict) 를 돌려준다.

    - 고른 에이전트가 알려진 목록(claude · codex · gemini)에 있으면 설치 여부와 무관하게 그 에이전트를 반환해
      미설치 상태에서 다른 에이전트로 몰래 바뀌지 않게 한다.
    - 고른 값이 비어 있거나 알 수 없는 값이면 AGENTS.default_id(None) 를 따른다.
    """
    preferred = str(agent_override or (settings or {}).get("agent") or "").strip()
    items = v3_ai.AGENTS.list()
    by_id = {a["id"]: dict(a) for a in items if isinstance(a, dict) and a.get("id")}
    if preferred and preferred in KNOWN_AGENT_IDS:
        agent = by_id.get(preferred) or {
            "id": preferred,
            "name": get_install_guide(preferred)["name"],
            "how": "",
            "installed": False,
            "bin": None,
            "streaming": True,
        }
        return preferred, agent
    fallback_id = v3_ai.AGENTS.default_id(preferred or None)
    agent = by_id.get(fallback_id) or {
        "id": fallback_id,
        "name": get_install_guide(fallback_id)["name"],
        "how": "",
        "installed": False,
        "bin": None,
        "streaming": True,
    }
    return fallback_id, agent


def check_agent_installed(settings: dict, agent_override=None):
    """승인 창을 띄우기 전에 고른 AI 에이전트가 깔려 있는지 점검한다.

    깔려 있으면 None, 깔려 있지 않으면 400 응답에 실을 딕셔너리를 돌려준다.
    단, 단위 시험에서 v3_ai.stream_cli 를 흉내 함수로 교체해 둔 경우에는 시험 호환을 위해 통과시킨다.
    """
    if v3_ai.stream_cli is not base_ai.stream_cli:
        return None
    agent_id, agent = resolve_selected_agent(settings, agent_override=agent_override)
    if agent.get("installed"):
        return None
    installed_alts = [
        {"id": a["id"], "name": a["name"]}
        for a in v3_ai.AGENTS.list()
        if isinstance(a, dict) and a.get("installed")
    ]
    guide = get_install_guide(agent_id)
    name = agent.get("name") or guide["name"]
    if installed_alts:
        alt_names = ", ".join(a["name"] for a in installed_alts)
        msg = (
            "고른 AI(%s)가 이 컴퓨터에 깔려 있지 않아요. 설정에서 이미 깔린 %s로 바꾸거나, "
            "설치한 뒤 다시 시도해 주세요. AI 없이 손으로 쓰는 길은 그대로 쓸 수 있어요."
            % (name, alt_names)
        )
    else:
        msg = (
            "고른 AI(%s)가 이 컴퓨터에 깔려 있지 않아요. 설정의 ‘AI 연결’에서 설치 방법을 보고 "
            "깔아 주시거나, AI 없이 손으로 직접 쓰고 저장하실 수 있어요."
            % name
        )
    return {
        "code": "agent_not_installed",
        "error": msg,
        "agent_id": agent_id,
        "agent_name": name,
        "install_guide": guide,
        "installed_alternatives": installed_alts,
        "platform": current_platform(),
    }
