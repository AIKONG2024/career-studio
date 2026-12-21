#!/usr/bin/env python3
"""커리어 스튜디오 v3 바깥 전송 범위의 하나뿐인 자리(목록 · 승인 창 재료 계산 · 지문 · 메모리 승인 장부).

지키는 것:
- 이 Mac 밖(로컬 AI CLI 에이전트 · 외부 웹 사이트 · 선택 OpenDART API)으로 나가는 길과 보내는/보내지 않는 범위를 한 곳에 둔다.
- 승인 창에 보이는 개수와 글자 수는 실제 프롬프트를 만드는 코드(ai.py · rlhf.py · server.py)와 같은 자료에서 바로 센다.
- 승인 장부(ApprovalStore)는 서버 메모리에만 둔다. 파일이나 DB 에 적지 않으므로 프로그램을 다시 띄우면 다시 묻는다.
- 지문(digest)은 작업 단위 · 보낼 곳(에이전트와 실행 명령) · 보내는 종류 · 보내지 않는 것 · 묻는 바깥 사이트만 묶는다.
  글을 고치거나 소스를 보태도 지문은 바뀌지 않고, 보낼 곳이나 보내는 종류 · 바깥 사이트가 바뀌었을 때만 다시 묻는다.
- 남의 합격 자소서 원문 문장은 바깥으로 보내지 않는다.
"""
import hashlib
import json
import pathlib
import re
import shlex
import sys
import threading
import urllib.parse

HERE = pathlib.Path(__file__).resolve().parent
ROOT = HERE.parents[1]
for _p in (ROOT / "tools", ROOT / "tools" / "exp", ROOT / "tools" / "studio", HERE):
    if str(_p) not in sys.path:
        sys.path.insert(0, str(_p))

import ai as v3_ai  # noqa: E402
import research_browser  # noqa: E402
import ai_engine as base_ai  # noqa: E402
import ai_preflight as v3_ai_preflight  # noqa: E402
import db as v3_db  # noqa: E402
import decisions as v3_decisions  # noqa: E402
import rlhf as v3_rlhf  # noqa: E402
import style_types as v3_style_types  # noqa: E402

SCOPES = ("target", "new_target", "source")
WORK_PLACEHOLDER = "<작업 폴더>"

# 커리어 스튜디오 v3 에서 이 Mac 밖으로 나가는 모든 길의 하나뿐인 목록
OUTBOUND_PATHS = [
    {
        "id": "source_chat",
        "endpoint": "POST /api/v3/ai/stream (mode=source_chat)",
        "approval_scope": "source",
        "destination": "연결한 AI 에이전트(Claude Code · Codex · Gemini (Antigravity))",
        "sends": [
            "그 경험 카드 1개(제목 · 소속 · 기간 · 정리 칸 · 꼬리표 · 첨부 정보)",
            "그 경험에 붙인 문서 파일에서 뽑은 글(최대 4개 · 파일당 10,000자 · 합 16,000자)",
            "그 경험의 최근 대화(최대 8개 · 개당 800자)와 내가 보낸 말",
        ],
        "not_sent": [
            "다른 내 경험(경험 · 이력 · 관점 · 증빙)",
            "지원할 곳의 공고 · 기업 자료 · 서류",
            "남의 합격 자소서 원문과 문체 고르기 기록",
            "OpenDART 인증키와 설정 · 프로필",
        ],
        "extra_calls": "응답 시작 전 연결이 끊기면 새 세션으로 최대 1번 다시 불러요",
    },
    {
        "id": "target_intel",
        "endpoint": "POST /api/v3/ai/stream (mode=target_intel)",
        "approval_scope": "target",
        "destination": "연결한 AI 에이전트(Claude Code · Codex · Gemini (Antigravity))",
        "sends": [
            "그 지원할 곳의 공고 정보와 공고 글(최대 6,000자)",
            "모아 둔 기업 자료 요약(DART · KIND · 공식 IR · 실적 등 항목당 최대 4,200자)",
            "내 경험 가운데 최근 24개의 종류 · 제목 · 한 줄 요약 · 꼬리표",
            "직무군별 분석 체크리스트와 내가 보낸 말",
        ],
        "not_sent": [
            "내 경험의 글 전체(칸의 글, 소속, 숫자)와 붙인 파일의 원문",
            "다른 지원할 곳의 공고 · 기업 자료 · 서류",
            "남의 합격 자소서 원문과 문체 고르기 기록",
            "OpenDART 인증키와 프로필",
        ],
        "extra_calls": "응답 시작 전 연결이 끊기면 최대 1번 다시 불러요",
    },
    {
        "id": "write_cover",
        "endpoint": "POST /api/v3/ai/stream (mode=write, kind=cover)",
        "approval_scope": "target",
        "destination": "연결한 AI 에이전트(Claude Code · Codex · Gemini (Antigravity))",
        "sends": [
            "이 문항의 제목 · 글자 수 한도 · 현재 본문",
            "이 문항에 고른 내 경험만(고르지 않은 경험은 보내지 않아요)",
            "이력 · 자격(이 문항에서 켰을 때만, 최대 12개)",
            "기본 회사 · 공고 맥락(공고 글 앞 1,800자)과 이 문항에 고른 기업 분석 포인트만",
            "문항 맞춤 작성 안내(최대 5,000자)와 내 문체 취향 요약(최대 680자 · 통계와 내 메모만, 합격 글 문장 없음)",
            "이 문항에 고른 경험의 숫자와 확인 상태(확인됨 · 확인 필요)",
            "고른 글의 유형(결정과 까닭. 좋아요를 붙인 글에서 뽑아 정리한 글이고 합격 글의 문장은 없어요)과 먼저 짠 계획(받은 경우에만)",
            "겉모양 참고로 고른 유형의 뼈대(합격 글 여러 편에서 낸 통계. 합격 글의 문장은 없어요. 고른 경우에만)",
            "이 문항의 최근 대화(최대 8개)와 내가 보낸 말",
        ],
        "not_sent": [
            "이 문항에서 고르지 않은 다른 경험 · 관점",
            "꺼 둔 이력 · 자격과 체크하지 않은 기업 분석 포인트",
            "경험에 붙인 첨부 파일 원문",
            "다른 문항 · 다른 지원할 곳의 서류",
            "남의 합격 자소서 원문과 OpenDART 인증키",
        ],
        "extra_calls": "초안 하나에 뒤에서 최대 2번 더 불러요(결함 보정 1번 + 번역체 다듬기 1번), 먼저 짜기는 누를 때마다 1번, 견주기는 2번, 끊기면 1번 다시 시도해요",
    },
    {
        "id": "write_resume_portfolio",
        "endpoint": "POST /api/v3/ai/stream (mode=write, kind=resume|portfolio)",
        "approval_scope": "target",
        "destination": "연결한 AI 에이전트(Claude Code · Codex · Gemini (Antigravity))",
        "sends": [
            "이 지원할 곳에 연결한 경험 전부와 그 숫자 · 확인 상태",
            "이력 · 자격(최대 12개)",
            "이 지원할 곳의 기업 분석 요약 전부",
            "현재 이력서 또는 포트폴리오 내용과 최근 대화(최대 8개), 내가 보낸 말",
        ],
        "not_sent": [
            "이 지원할 곳에 연결하지 않은 경험 · 관점",
            "경험에 붙인 첨부 파일 원문",
            "자소서 문항 글과 다른 지원할 곳의 서류",
            "남의 합격 자소서 원문 · 문체 취향 요약 · OpenDART 인증키",
        ],
        "extra_calls": "응답 시작 전 연결이 끊기면 새 세션으로 최대 1번 다시 불러요",
    },
    {
        "id": "target_from_url",
        "endpoint": "POST /api/v3/targets/from-url",
        "approval_scope": "new_target",
        "destination": "공고 사이트(Aside · Chrome · Edge 중 하나) · 연결한 AI 에이전트(필요 시) · 기업 자료 바깥 사이트",
        "sends": [
            "입력한 공고 주소(원문 받아오기, 내 글은 보내지 않음)",
            "회사명 · 직무가 비었거나 확실하지 않을 때 공고 원문 일부(앞 1,800자 · 뒤 650자)를 AI 에이전트에 보냄",
            "추가 조사 선택 시 회사명 · 직무 · 공고 일부와 공개 검색 결과 제목 · 요약만 AI에 보냄",
            "기업 자료 모으기가 켜져 있으면 회사 이름과 지원 직무(24자까지)를 바깥 사이트에 검색(OpenDART 키 설정 시 OpenDART API 포함)",
        ],
        "not_sent": [
            "내 경험 · 이력 · 관점 · 자소서 · 포트폴리오 글(단, 이어지는 기업 분석 작업 승인까지 함께 포함됨을 미리 안내)",
            "남의 합격 자소서 원문",
        ],
        "extra_calls": "공고 판독 AI 0~1회 + 바깥 웹 검색 기본 6회 · AI 판단 1회로 추가 최대 2회 · 페이지 읽기 최대 5곳",
    },
    {
        "id": "collect_intel",
        "endpoint": "POST /api/v3/targets/<id>/collect-intel",
        "approval_scope": "target",
        "destination": "DART · KIND · 네이버 금융 · 웹 검색/공식 IR 페이지(Aside · Chrome · Edge 중 하나) · OpenDART API(키 설정 시)",
        "sends": [
            "지원할 곳의 회사 이름과 지원 직무(24자까지)",
            "추가 조사 선택 시 회사명 · 직무 · 공고 일부와 공개 검색 결과 제목 · 요약만 AI에 보냄",
            "설정에 OpenDART 인증키가 있으면 OpenDART 공식 API(opendart.fss.or.kr)에 인증키와 회사 이름 조회",
        ],
        "not_sent": [
            "내 경험 · 이력 · 관점 · 증빙 · 자소서 · 이력서 · 포트폴리오 글 전부",
            "남의 합격 자소서 원문",
        ],
        "extra_calls": "웹 검색 기본 6회 · AI 판단 1회로 추가 최대 2회 + 공개 페이지 원문 받기 최대 5곳(+ OpenDART API 조회 최대 5회)",
    },
]

NOT_SENT = {
    "source": [
        "다른 내 경험(경험 · 이력 · 관점 · 증빙)",
        "지원할 곳의 공고 · 기업 자료 · 자소서 · 이력서 · 포트폴리오",
        "남의 합격 자소서 원문과 문체 고르기 기록",
        "설정의 OpenDART 인증키와 내 프로필",
    ],
    "target": [
        "남의 합격 자소서 원문(문체 취향 요약에는 통계와 내 메모만 들어가요)",
        "기업 분석 대화에는 내 경험의 글 전체를 보내지 않아요(경험마다 종류 · 제목 · 한 줄 요약 · 꼬리표만 가요)",
        "자소서 문항에서 고르지 않은 다른 내 경험(문항 쓰기 때)",
        "이력 · 자격(자소서 문항에서 끄면 보내지 않아요)",
        "경험에 붙인 첨부 파일 원문(기업 분석 · 서류 쓰기에는 보내지 않아요)",
        "다른 지원할 곳의 공고 · 기업 자료 · 서류",
        "설정의 OpenDART 인증키는 AI 에이전트에 보내지 않아요(OpenDART 조회에만 써요)",
        "기업 자료 모으기(DART · KIND · 웹 검색)에는 내 경험 · 이력 · 자소서를 보내지 않아요",
    ],
    "new_target": [
        "남의 합격 자소서 원문(문체 취향 요약에는 통계와 내 메모만 들어가요)",
        "공고 받기와 기업 자료 모으기에는 내 경험 · 이력 · 자소서를 보내지 않아요",
        "이어지는 기업 분석 대화에는 내 경험의 글 전체를 보내지 않아요(경험마다 종류 · 제목 · 한 줄 요약 · 꼬리표만 가요)",
        "자소서 문항에서 고르지 않은 다른 내 경험(문항 쓰기 때)",
        "경험에 붙인 첨부 파일 원문",
        "다른 지원할 곳의 공고 · 기업 자료 · 서류",
        "설정의 OpenDART 인증키는 AI 에이전트에 보내지 않아요(OpenDART 조회에만 써요)",
    ],
}

CAN_DESC = (
    "연결된 AI 에이전트는 보낸 자료를 읽고 답을 돌려주는 것뿐이에요. "
    "읽기 전용 · 도구 끄기 옵션으로 돌며, 내 파일이나 명령을 실행하지 못해요."
)
ONCE_NOTE = (
    "한 번 승인하면 프로그램을 끄기 전까지 이 작업에서는 다시 묻지 않아요. "
    "프로그램을 다시 띄우거나 보낼 곳 · 보내는 종류 · 바깥 사이트가 바뀌면 다시 물어요."
)


# 회사 이름이 아직 없는 것으로 치는 이름(이 이름으로는 기업 자료를 모으지 않는다). 서버(server.py 의 from-url)도 이 값을 쓴다
NO_COMPANY_NAMES = ("새 기업", "회사 미정")


def from_url_needs_approval(body: dict) -> bool:
    """POST /api/v3/targets/from-url 요청이 실제로 바깥 사이트나 AI 에이전트를 부르는지 판별한다.
    주소나 공고 글 없이 collect_intel=False 로 손으로만 만드는 길은 False 를 돌려준다.
    """
    b = body or {}
    url = (b.get("url") or "").strip()
    posting_text = (b.get("posting_text") or "").strip()
    company = (b.get("company") or "").strip()
    role = (b.get("role") or "").strip()
    collect_intel = bool(b.get("collect_intel", True))

    will_fetch_url = bool(url and not posting_text)
    will_ai_extract = will_fetch_url or (bool(posting_text) and (not company or not role) and len(posting_text) >= 80)
    will_collect = collect_intel and (
        (company not in NO_COMPANY_NAMES) if company else bool(url or posting_text)
    )
    return bool(will_fetch_url or will_ai_extract or will_collect)


_EFFORT_LABELS = {
    "low": "낮음 (low)",
    "medium": "보통 (medium)",
    "high": "높음 (high)",
    "xhigh": "아주 높음 (xhigh)",
    "max": "최대 (max)",
}


def _agent_destination(db: v3_db.CareerDB, agent_override: str = None, scope: str = "target") -> dict:
    settings = db.get_settings()
    agent_id, agent = v3_ai_preflight.resolve_selected_agent(settings, agent_override=agent_override)
    exe = agent.get("bin") or ("agy" if agent_id == "gemini" else agent_id)
    ai_opts = (settings.get("ai_options") or {}).get(agent_id) or {}
    selected_model = str(ai_opts.get("model") or "").strip()
    selected_effort = str(ai_opts.get("effort") or "").strip()
    if agent_id == "claude":
        effective_effort = selected_effort or ("low" if scope == "source" else "medium")
        cmd = base_ai._claude_cmd(
            exe,
            cli_session_id=None,
            effort=effective_effort,
            model=selected_model or None,
        )
        default_eff_label = "기본 (이 작업은 낮음)" if scope == "source" else "기본 (이 작업은 보통)"
    elif agent_id == "gemini":
        effective_effort = selected_effort or None
        cmd = base_ai._gemini_cmd(
            exe,
            cli_session_id=None,
            model=selected_model or None,
            effort=effective_effort,
        )
        default_eff_label = "기본 (프로그램이 정한 세기)"
    else:
        effective_effort = selected_effort or None
        cmd = base_ai._codex_cmd(
            exe,
            pathlib.Path(WORK_PLACEHOLDER),
            cli_session_id=None,
            model=selected_model or None,
            effort=effective_effort,
        )
        default_eff_label = "기본 (프로그램이 정한 세기)"
    model_label = selected_model if selected_model else "기본 (프로그램이 정한 모델)"
    effort_label = _EFFORT_LABELS.get(selected_effort, selected_effort) if selected_effort else default_eff_label
    return {
        "agent_id": agent_id,
        "agent_name": agent.get("name") or agent_id,
        "how": agent.get("how") or "",
        "installed": bool(agent.get("installed")),
        "command": shlex.join(cmd),
        "uses_ai": True,
        "model": selected_model,
        "model_label": model_label,
        "effort": selected_effort,
        "effort_label": effort_label,
    }


def _external_sites(scope: str, has_dart_key: bool, url: str = "", collect_intel: bool = True) -> list:
    if scope == "source":
        return []
    sites = []
    clean_url = (url or "").strip()
    if scope == "new_target" and clean_url:
        host = (urllib.parse.urlsplit(clean_url).hostname or "").lower() or clean_url[:60]
        sites.append({
            "host_key": "url:" + host,
            "name": "입력한 채용 공고 페이지",
            "host": host,
            "what_sent": "공고 주소 요청(내 글은 보내지 않아요)",
        })
    if scope == "target" or collect_intel:
        sites.extend([
            {
                "host_key": "dart.fss.or.kr",
                "name": "금융감독원 전자공시(DART)",
                "host": "dart.fss.or.kr",
                "what_sent": "회사 이름으로 공시 검색",
            },
            {
                "host_key": "kind.krx.co.kr",
                "name": "한국거래소 공시(KIND)",
                "host": "kind.krx.co.kr",
                "what_sent": "회사 이름으로 공시 검색",
            },
            {
                "host_key": "finance.naver.com",
                "name": "네이버 금융",
                "host": "finance.naver.com",
                "what_sent": "회사 이름으로 실적 페이지 검색",
            },
            {
                "host_key": "aside_web_search",
                "name": "웹 검색 · 기업 공식 IR · 뉴스 · 실적 페이지(최대 5곳)",
                "host": "검색 결과 페이지",
                "what_sent": "회사 이름과 지원 직무(24자까지)로 공개 페이지 검색 · 읽기(내 글은 보내지 않아요)",
            },
        ])
        if has_dart_key:
            sites.append({
                "host_key": "opendart.fss.or.kr",
                "name": "OpenDART 공식 API",
                "host": "opendart.fss.or.kr",
                "what_sent": "설정한 OpenDART 인증키와 회사 이름 조회",
            })
    return sites


def _default_att_extractor(db: v3_db.CareerDB, src: dict) -> list:
    import server as v3_server  # 지연 불러오기로 순환 참조 방지
    return v3_server._extract_source_attachments_text(db, src)


_IMPORT_DOC_RE = re.compile(r"^(아래 내 기존 문서\('([^']+)'\)[^\n]*)\n\n([\s\S]+)$")


def _split_source_message(message: str = "", imported_text: str = "") -> tuple:
    """소스 대화 메시지가 '기존 파일로 추가' 형식이면 (파일에서 뽑은 글, 지금 보내려는 말)로 나눈다."""
    clean_msg = (message or "").strip()
    clean_imp = (imported_text or "").strip()
    if clean_imp:
        return clean_imp, clean_msg
    m = _IMPORT_DOC_RE.match(clean_msg)
    if m:
        return m.group(3).strip(), m.group(1).strip()
    return "", clean_msg


def _measure_source_sends(
    db: v3_db.CareerDB,
    source_id: str,
    att_extractor=None,
    message: str = "",
    imported_text: str = "",
) -> tuple:
    src = db.get_source(source_id)
    if not src:
        raise KeyError("경험을 찾을 수 없어요.")
    extractor = att_extractor or _default_att_extractor
    att_texts = extractor(db, src)
    chat = db.get_chat("source:" + source_id)
    prev_msgs = chat.get("messages") or []
    history_tail = [{"role": m["role"], "text": (m.get("text") or "")[:800]} for m in prev_msgs[-10:]][-8:]

    card_chars = len(json.dumps(src, ensure_ascii=False, indent=1))
    att_chars = sum(len(a.get("text") or "") for a in att_texts)
    hist_chars = sum(len(m.get("text") or "") for m in history_tail)
    raw_msg = (message or "").strip()
    imp_text, user_msg = _split_source_message(raw_msg, imported_text)
    imp_chars = len(imp_text)
    msg_chars = len(user_msg)
    full_prompt = v3_ai.build_source_chat_prompt(src, history_tail, raw_msg, False, attachments_text=att_texts)
    guide_chars = max(0, len(full_prompt) - (card_chars + att_chars + hist_chars + imp_chars + msg_chars))

    sends = [
        {
            "id": "source_card",
            "label": "이 경험 카드의 내용",
            "detail": "제목 · 소속 · 기간 · 정리 칸 · 꼬리표 · 첨부 정보",
            "count": 1,
            "unit": "개",
            "chars": card_chars,
        },
        {
            "id": "attachments",
            "label": "붙인 문서 파일에서 뽑은 글",
            "detail": "최대 4개 파일, 합 16,000자까지",
            "count": len(att_texts),
            "unit": "개",
            "chars": att_chars,
        },
        {
            "id": "imported_file_text",
            "label": "파일에서 뽑은 글",
            "detail": "'기존 파일로 추가'로 올린 문서에서 뽑은 본문이에요",
            "count": 1 if imp_chars > 0 else 0,
            "unit": "건",
            "chars": imp_chars,
            "hide_when_empty": True,
        },
        {
            "id": "chat_history",
            "label": "이 경험의 최근 대화",
            "detail": "최근 8개 메시지까지(메시지당 최대 800자)",
            "count": len(history_tail),
            "unit": "개",
            "chars": hist_chars,
        },
        {
            "id": "current_message",
            "label": "지금 보내려는 말",
            "detail": "승인한 뒤에 이 대화에 치는 말도 같은 곳으로 가요",
            "count": 1 if msg_chars > 0 else 0,
            "unit": "건",
            "chars": msg_chars,
        },
        {
            "id": "program_guide",
            "label": "프로그램이 덧붙이는 쓰기 안내",
            "detail": "내 글이 아니에요. AI가 지어내지 않고 카드 형식을 지키게 하는 프로그램의 고정 지시문이에요",
            "count": 1,
            "unit": "건",
            "chars": guide_chars,
        },
    ]
    title = (src.get("title") or "이름 없는 경험").strip()
    total_chars = sum(item["chars"] for item in sends)
    return title, sends, total_chars


def _measure_target_sends(db: v3_db.CareerDB, target_id: str, message: str = "") -> tuple:
    tgt = db.get_target_detail(target_id)
    if not tgt:
        raise KeyError("지원할 곳을 찾을 수 없어요.")

    # build_target_intel_prompt 와 정확히 같은 재료
    posting_payload = {
        "company": tgt["company"],
        "role": tgt["role"],
        "job_group": tgt.get("job_group") or "",
        "deadline": tgt["deadline"],
        "url": tgt["url"],
        "posting_text": (tgt.get("posting_text") or "")[:6000],
    }
    posting_chars = len(json.dumps(posting_payload, ensure_ascii=False, indent=1))

    collected_sources = (tgt.get("collected") or {}).get("sources") or []
    compact_collected = [
        {
            "kind": s.get("kind"),
            "title": s.get("title"),
            "url": s.get("url"),
            "excerpt": (s.get("body_excerpt") or s.get("snippet") or "")[:4200],
        }
        for s in collected_sources
    ]
    collected_chars = len(json.dumps(compact_collected, ensure_ascii=False, indent=1)) if compact_collected else 0

    # 기업 분석 대화에 가는 내 소스: 프롬프트를 만드는 그 함수(ai.intel_source_briefs)가 내는 것 그대로 센다
    # (소스마다 종류 · 제목 · 한 줄 요약 · 꼬리표만. 사용자 발언 T80, 결정 Q113 A)
    compact_db = v3_ai.intel_source_briefs(db.list_sources())
    all_sources_chars = len(json.dumps(compact_db, ensure_ascii=False, indent=1)) if compact_db else 0

    # 서류 쓰기에 가는 소스: 이 지원할 곳에 연결한 소스(이력서 · 포트폴리오)와, 자소서 문항마다 고른 소스
    # (문항에서는 연결하지 않은 '다른 내 소스'도 고를 수 있어 그것까지 센다. 2026-12-19 다시 검증)
    _doc_source_ids = [str(sid) for sid in (tgt.get("linked_source_ids") or [])]
    for _o in (tgt.get("outputs") or []):
        if _o.get("kind") == "cover":
            _doc_source_ids += [str(sid) for sid in ((_o.get("content") or {}).get("cited_source_ids") or []) if str(sid).strip()]
    linked = [s for s in (db.get_source(sid) for sid in dict.fromkeys(_doc_source_ids)) if s]
    linked_chars = len(json.dumps(linked, ensure_ascii=False, indent=1)) if linked else 0

    creds = db.list_sources("credential")[:12]
    creds_chars = len(json.dumps(creds, ensure_ascii=False, indent=1)) if creds else 0

    outputs = tgt.get("outputs") or []
    outputs_chars = sum(len(json.dumps(o, ensure_ascii=False, indent=1)) for o in outputs)

    rlhf_prof = v3_rlhf.build_personal_style_profile(db)
    style_block = rlhf_prof.get("prompt_block") or ""
    style_chars = len(style_block)
    corpus_c = rlhf_prof.get("corpus") or {}
    draft_c = rlhf_prof.get("draft") or {}
    style_fb_cnt = int(corpus_c.get("liked_count") or 0) + int(corpus_c.get("disliked_count") or 0) + int(draft_c.get("total_count") or 0)

    # 이 지원할 곳의 대화 기록 합계(각 서류별 최근 8개 · 개당 800자)
    chat_keys = ["target:%s:intel" % target_id] + ["target:%s:%s" % (target_id, o["id"]) for o in outputs]
    chat_msg_cnt = 0
    chat_chars = 0
    for ck in chat_keys:
        c = db.get_chat(ck)
        tail = [{"role": m["role"], "text": (m.get("text") or "")[:800]} for m in (c.get("messages") or [])[-10:]][-8:]
        chat_msg_cnt += len(tail)
        chat_chars += sum(len(m["text"]) for m in tail)

    # 서류 쓰기 프롬프트에 함께 가는 소스의 숫자와 확인 상태(ai.format_source_numbers_section 이 만드는 글 그대로 센다)
    numbers_cnt = sum(len(s.get("numbers") or []) for s in linked)
    numbers_chars = len(v3_ai.format_source_numbers_section(linked))
    # 자소서 문항에 고른 글 유형의 뼈대(style_types.build_blueprint 의 instructions 그대로 센다)
    style_type_cnt = 0
    style_type_chars = 0
    # 자소서 문항에 고른 글의 결정 유형과 받은 계획(decisions.format_* 가 내는 글 그대로 센다)
    dec_type_cnt = 0
    dec_type_chars = 0
    cover_plan_cnt = 0
    cover_plan_chars = 0
    for o in outputs:
        if o.get("kind") != "cover":
            continue
        oc = o.get("content") or {}
        chosen = str(oc.get("style_type_id") or "").strip()
        if chosen:
            bp = v3_style_types.build_blueprint(db, chosen)
            if bp and bp.get("instructions"):
                style_type_cnt += 1
                style_type_chars += len(bp["instructions"].strip())
        dec_id = str(oc.get("decision_type_id") or "").strip()
        if dec_id:
            _qts_o = v3_ai.detect_question_types(o.get("title") or "")
            dec_txt = v3_decisions.format_decision_type_prompt(dec_id, qtype_hint=_qts_o[0] if _qts_o else "")
            if dec_txt:
                dec_type_cnt += 1
                dec_type_chars += len(dec_txt)
        cplan = oc.get("cover_plan")
        if v3_decisions.has_saved_plan(cplan):
            plan_txt = v3_decisions.format_plan_prompt(cplan)
            if plan_txt:
                cover_plan_cnt += 1
                cover_plan_chars += len(plan_txt)

    has_intel = v3_ai._has_saved_intel(tgt.get("intel") or {})
    posting_detail = (
        "회사명 · 직무 · 직무군 · 마감일 · 공고 원문(최대 6,000자 · 이력서 · 포트폴리오는 받은 기업 분석을 써요)"
        if has_intel
        else "회사명 · 직무 · 직무군 · 마감일 · 공고 원문(최대 6,000자 · 받은 기업 분석이 없어 이력서 · 포트폴리오 쓰기에도 공고 원문이 가요)"
    )

    sends = [
        {
            "id": "posting",
            "label": "이 지원할 곳의 공고 정보와 공고 글",
            "detail": posting_detail,
            "count": 1,
            "unit": "건",
            "chars": posting_chars,
        },
        {
            "id": "collected_intel",
            "label": "모아 둔 기업 자료 요약(DART · KIND · 공식 IR 등)",
            "detail": "항목당 최대 4,200자",
            "count": len(compact_collected),
            "unit": "건",
            "chars": collected_chars,
        },
        {
            "id": "all_sources_for_intel",
            "label": "기업 분석 대화에 보내는 내 경험의 이름과 한 줄 요약(최대 24개)",
            "detail": "경험마다 종류 · 제목 · 한 줄 요약 · 꼬리표만 가요. 글 전체는 서류를 쓸 때 그 서류에 쓰는 경험만 가요",
            "count": len(compact_db),
            "unit": "개",
            "chars": all_sources_chars,
        },
        {
            "id": "linked_sources_for_docs",
            "label": "서류 쓰기에 쓰는 경험(연결한 경험과 문항에 고른 경험)",
            "detail": "자소서는 문항마다 고른 경험만, 이력서 · 포트폴리오는 연결한 경험 전부. 문항에서 다른 경험을 더 고르면 그것도 가요",
            "count": len(linked),
            "unit": "개",
            "chars": linked_chars,
        },
        {
            "id": "credentials",
            "label": "이력 · 자격(최대 12개)",
            "detail": "이력서 · 포트폴리오에는 전부, 자소서에는 켰을 때만 보내요",
            "count": len(creds),
            "unit": "개",
            "chars": creds_chars,
        },
        {
            "id": "outputs",
            "label": "이 지원할 곳의 자소서 · 이력서 · 포트폴리오 본문",
            "detail": "지금 작성 중인 서류와 선택한 기업 분석 포인트",
            "count": len(outputs),
            "unit": "개",
            "chars": outputs_chars,
        },
        {
            "id": "style_profile",
            "label": "내가 붙인 좋아요 · 싫어요에서 만든 문체 취향 요약",
            "detail": "통계와 내 메모만 들어가고 남의 합격 글 문장은 없어요(최대 680자)",
            "count": style_fb_cnt,
            "unit": "건",
            "chars": style_chars,
        },
        {
            "id": "chat_history",
            "label": "이 지원할 곳의 최근 대화",
            "detail": "서류별 최근 8개 메시지까지",
            "count": chat_msg_cnt,
            "unit": "개",
            "chars": chat_chars,
        },
        {
            "id": "source_numbers",
            "label": "서류 쓰기에 쓰는 경험의 숫자와 확인 상태",
            "detail": "숫자, 무엇의 숫자인지, 어떻게 쟀는지, 확인됨 · 확인 필요가 가요. '확인 필요인 숫자는 글에 쓰지 않는다'는 줄이 함께 가요",
            "count": numbers_cnt,
            "unit": "개",
            "chars": numbers_chars,
        },
        {
            "id": "style_type",
            "label": "자소서 문항에 고른 글 유형의 뼈대",
            "detail": "합격 글 여러 편에서 낸 문단 수와 길이의 통계예요. 합격 글의 문장은 없어요. 유형을 고른 문항에만 가요",
            "count": style_type_cnt,
            "unit": "개",
            "chars": style_type_chars,
        },
        {
            "id": "decision_type",
            "label": "자소서 문항에 고른 글의 유형(결정과 까닭)",
            "detail": "이 유형은 고른 합격 글 몇 편을 AI 가 읽고 정리한 결정과 까닭이에요. 합격 글의 문장은 없어요. 유형을 고른 문항에만 가요",
            "count": dec_type_cnt,
            "unit": "개",
            "chars": dec_type_chars,
        },
        {
            "id": "cover_plan",
            "label": "자소서 문항에서 받은 계획",
            "detail": "한 줄 주장 · 근거 장면 · 회사 연결 · 뺄 것 · 물어볼 것. 계획을 받은 문항에만 가요",
            "count": cover_plan_cnt,
            "unit": "개",
            "chars": cover_plan_chars,
        },
    ]

    # 프로그램이 덧붙이는 문항 맞춤 안내(안내 문서) · 고정 지시문 · 지금 보내려는 말 측정
    clean_msg = (message or "").strip()
    msg_chars = len(clean_msg)
    all_pts = v3_ai.extract_company_points(tgt.get("intel") or {})
    pt_map = {p["id"]: p for p in all_pts}
    rlhf_ov = rlhf_prof.get("overrides") or {}
    linked_for_rp = [s for s in (db.get_source(sid) for sid in (tgt.get("linked_source_ids") or [])) if s]

    cover_guide_cnt = 0
    max_cover_guide_chars = 0
    intel_prompt = v3_ai.build_target_intel_prompt(tgt, tgt.get("collected") or {}, db.list_sources(), clean_msg, False)
    intel_overhead = max(0, len(intel_prompt) - (posting_chars + collected_chars + all_sources_chars + msg_chars))
    max_actual_prompt_len = len(intel_prompt)

    cp_settings = db.get_settings().get("career_pivot") or None
    cp_block = v3_ai.career_pivot_block(cp_settings)
    has_cover_out = False
    for o in outputs:
        oc = o.get("content") or {}
        c_out = db.get_chat("target:%s:%s" % (target_id, o["id"]))
        hist_o = [{"role": m["role"], "text": (m.get("text") or "")[:800]} for m in (c_out.get("messages") or [])[-10:]][-8:]
        if o.get("kind") == "cover":
            cited_ids = list(dict.fromkeys(str(x) for x in (oc.get("cited_source_ids") or []) if str(x).strip()))
            linked_o = [s for s in (db.get_source(sid) for sid in cited_ids) if s]
            creds_o = creds if bool(oc.get("include_credentials")) else []
            sel_pts_o = [pt_map[pid] for pid in dict.fromkeys(str(x) for x in (oc.get("selected_point_ids") or [])) if pid in pt_map]
            lv_o = v3_ai.normalize_appeal_level(oc.get("appeal_level"))
            has_cover_out = True
            assembled_o, loaded_mods_o = v3_ai.assemble_cover_guide(
                tgt, o, linked_o, user_message=clean_msg, appeal_level=lv_o, career_pivot=cp_settings
            )
            if not assembled_o:
                assembled_o = v3_ai.playbooks.load_for_cover(
                    qtypes=v3_ai.detect_question_types(o.get("title") or ""),
                    limit=o.get("limit_chars"),
                    company=tgt.get("company") or "",
                    posting_title=tgt.get("role") or "",
                    question=o.get("title") or "",
                    root=v3_ai.ROOT,
                )
            if assembled_o:
                cover_guide_cnt += 1
                g_block_len = len("<이 문항에 적용할 맞춤 가이드 (%s)>\n%s\n</이 문항에 적용할 맞춤 가이드>" % (", ".join(loaded_mods_o), assembled_o))
                if g_block_len > max_cover_guide_chars:
                    max_cover_guide_chars = g_block_len

            chosen_st = str(oc.get("style_type_id") or "").strip()
            bp_o = v3_style_types.build_blueprint(db, chosen_st) if chosen_st else None
            dec_id_o = str(oc.get("decision_type_id") or "").strip()
            _qts_o = v3_ai.detect_question_types(o.get("title") or "")
            dec_block_o = v3_decisions.format_decision_type_prompt(dec_id_o, qtype_hint=_qts_o[0] if _qts_o else "") if dec_id_o else ""
            cplan_o = oc.get("cover_plan")
            plan_block_o = v3_decisions.format_plan_prompt(cplan_o) if v3_decisions.has_saved_plan(cplan_o) else ""
            checks_inst_o = v3_decisions.format_checks_instruction() if (dec_block_o or plan_block_o) else ""

            p_draft = v3_ai.build_write_prompt(
                tgt, o, linked_o, creds_o, hist_o, clean_msg, False,
                selected_company_points=sel_pts_o,
                appeal_level=lv_o,
                rlhf_profile_block=style_block,
                rlhf_overrides=rlhf_ov,
                blueprint=bp_o,
                ab_mode=False,
                decision_block=dec_block_o,
                plan_block=plan_block_o,
                checks_instruction=checks_inst_o,
                career_pivot=cp_settings,
            )
            p_plan = v3_decisions.build_plan_prompt(
                tgt, o, linked_o, creds_o, sel_pts_o, hist_o, clean_msg, decision_type_id=dec_id_o
            )
            max_actual_prompt_len = max(max_actual_prompt_len, len(p_draft), len(p_plan))
        else:
            p_doc = v3_ai.build_write_prompt(tgt, o, linked_for_rp, creds, hist_o, clean_msg, False)
            max_actual_prompt_len = max(max_actual_prompt_len, len(p_doc))

    cp_chars = len(cp_block) if (cp_block and has_cover_out) else 0
    if cp_chars:
        sends.append({
            "id": "career_pivot",
            "label": "설정에 적은 내 직무 · 바꾸려는 직무",
            "detail": "설정 › 내 직무에 적은 두 직무예요. 자소서를 쓸 때만 가요",
            "count": 1,
            "unit": "건",
            "chars": cp_chars,
        })
    base_sends_sum = sum(item["chars"] for item in sends)
    floor_needed = max(0, max_actual_prompt_len - (base_sends_sum + max_cover_guide_chars + msg_chars))
    inst_chars = max(intel_overhead, floor_needed)

    sends.extend([
        {
            "id": "cover_guides",
            "label": "프로그램이 덧붙이는 문항 맞춤 안내",
            "detail": "내 글이 아니에요. 자소서 문항 유형과 분량에 맞춰 프로그램이 덧붙이는 쓰기 안내 문서예요",
            "count": cover_guide_cnt,
            "unit": "건",
            "chars": max_cover_guide_chars,
        },
        {
            "id": "program_instructions",
            "label": "프로그램이 덧붙이는 쓰기 지시문",
            "detail": "내 글이 아니에요. 지어내지 않기 · 형식 지키기 등 프로그램의 고정 지시문이에요",
            "count": 1,
            "unit": "건",
            "chars": inst_chars,
        },
        {
            "id": "current_message",
            "label": "지금 보내려는 말",
            "detail": "승인한 뒤에 이 대화에 치는 말도 같은 곳으로 가요",
            "count": 1 if msg_chars > 0 else 0,
            "unit": "건",
            "chars": msg_chars,
        },
    ])
    co = (tgt.get("company") or "지원할 곳").strip()
    rl = (tgt.get("role") or "").strip()
    title = ("%s · %s" % (co, rl)) if rl else co
    total_chars = sum(item["chars"] for item in sends)
    return title, sends, total_chars


def _measure_new_target_sends(
    db: v3_db.CareerDB,
    url: str = "",
    company: str = "",
    role: str = "",
    posting_text: str = "",
    collect_intel: bool = True,
) -> tuple:
    clean_url = (url or "").strip()
    clean_co = (company or "").strip()
    clean_role = (role or "").strip()
    clean_pt = (posting_text or "").strip()

    # extract_posting_identity_ai 가 실제로 자르는 범위: 앞 1,800자 + (2,200자 초과 시) 뒤 650자
    pt_excerpt_chars = len(clean_pt[:1800]) + (len(clean_pt[-650:]) if len(clean_pt) > 2200 else 0)
    query_chars = len(clean_co) + len(clean_role[:24])

    # 기업 분석 대화에 가는 내 소스: 프롬프트를 만드는 그 함수(ai.intel_source_briefs)가 내는 것 그대로 센다
    # (소스마다 종류 · 제목 · 한 줄 요약 · 꼬리표만. 사용자 발언 T80, 결정 Q113 A)
    compact_db = v3_ai.intel_source_briefs(db.list_sources())
    all_sources_chars = len(json.dumps(compact_db, ensure_ascii=False, indent=1)) if compact_db else 0

    creds = db.list_sources("credential")[:12]
    creds_chars = len(json.dumps(creds, ensure_ascii=False, indent=1)) if creds else 0

    rlhf_prof = v3_rlhf.build_personal_style_profile(db)
    style_block = rlhf_prof.get("prompt_block") or ""
    style_chars = len(style_block)
    corpus_c = rlhf_prof.get("corpus") or {}
    draft_c = rlhf_prof.get("draft") or {}
    style_fb_cnt = int(corpus_c.get("liked_count") or 0) + int(corpus_c.get("disliked_count") or 0) + int(draft_c.get("total_count") or 0)

    sends = [
        {
            "id": "posting_url",
            "label": "입력한 공고 주소(원문 받아오기)",
            "detail": "주소가 있을 때 그 공고 페이지를 읽어 와요",
            "count": 1 if clean_url else 0,
            "unit": "건",
            "chars": len(clean_url),
        },
        {
            "id": "posting_identity_excerpt",
            "label": "공고 원문 일부(회사명 · 직무 AI 판독용)",
            "detail": "회사명이나 직무가 확실하지 않을 때만 앞 1,800자 · 뒤 650자를 AI에 보내요",
            "count": 1 if (clean_url or clean_pt) else 0,
            "unit": "건",
            "chars": pt_excerpt_chars,
        },
        {
            "id": "intel_search_terms",
            "label": "기업 자료 모으기 검색어(회사 이름 · 지원 직무)",
            "detail": "DART · KIND · 네이버 금융 · 공식 IR 검색에 써요(내 글은 보내지 않아요)",
            "count": 1 if collect_intel else 0,
            "unit": "건",
            "chars": query_chars,
        },
        {
            "id": "all_sources_for_intel",
            "label": "이어지는 기업 분석 대화에 보내는 내 경험의 이름과 한 줄 요약(최대 24개)",
            "detail": "경험마다 종류 · 제목 · 한 줄 요약 · 꼬리표만 가요. 만들어진 지원할 곳의 승인으로 이어져 바로 기업 분석과 서류 쓰기를 할 수 있어요",
            "count": len(compact_db),
            "unit": "개",
            "chars": all_sources_chars,
        },
        {
            "id": "credentials",
            "label": "이력 · 자격(최대 12개)",
            "detail": "만들어진 지원할 곳의 이력서 · 포트폴리오(자소서는 켰을 때만)에 쓰여요",
            "count": len(creds),
            "unit": "개",
            "chars": creds_chars,
        },
        {
            "id": "style_profile",
            "label": "내가 붙인 좋아요 · 싫어요에서 만든 문체 취향 요약",
            "detail": "통계와 내 메모만 들어가고 남의 합격 글 문장은 없어요(최대 680자)",
            "count": style_fb_cnt,
            "unit": "건",
            "chars": style_chars,
        },
        # 아래 둘은 지원할 곳이 만들어지고 서류를 쓸 때에야 간다. 이 승인이 만들어진 지원할 곳으로 이어지므로 종류는 여기에도 보인다
        # (얼마나 갈지는 아직 알 수 없어 글자 수는 0 으로 둔다. 만든 뒤의 승인 창인 _measure_target_sends 가 실제 양을 센다)
        {
            "id": "source_numbers",
            "label": "서류 쓰기에 쓰는 경험의 숫자와 확인 상태",
            "detail": "만든 뒤 서류를 쓸 때, 그 서류에 쓰는 경험의 숫자와 확인됨 · 확인 필요가 함께 가요(내 경험에 적어 둔 숫자 가운데 그 경험의 것만)",
            "count": sum(len(s.get("numbers") or []) for s in db.list_sources()),
            "unit": "개",
            "chars": 0,
        },
        {
            "id": "style_type",
            "label": "자소서 문항에 고른 글 유형의 뼈대",
            "detail": "만든 뒤 문항에 글 유형을 골랐을 때만 가요. 합격 글 여러 편에서 낸 통계이고 합격 글의 문장은 없어요",
            "count": 0,
            "unit": "개",
            "chars": 0,
        },
        {
            "id": "decision_type",
            "label": "자소서 문항에 고른 글의 유형(결정과 까닭)",
            "detail": "만든 뒤 문항에 글의 유형을 골랐을 때만 가요. 이 유형은 고른 합격 글 몇 편을 AI 가 읽고 정리한 것이고 합격 글의 문장은 없어요",
            "count": 0,
            "unit": "개",
            "chars": 0,
        },
        {
            "id": "cover_plan",
            "label": "자소서 문항에서 받은 계획",
            "detail": "만든 뒤 문항에서 계획을 먼저 짜서 받았을 때만 가요",
            "count": 0,
            "unit": "개",
            "chars": 0,
        },
        {
            "id": "career_pivot",
            "label": "설정에 적은 내 직무 · 바꾸려는 직무",
            "detail": "만든 뒤 자소서를 쓸 때, 설정 › 내 직무에 두 직무를 다 적었으면 가요",
            "count": 1 if v3_ai.career_pivot_block(db.get_settings().get("career_pivot") or None) else 0,
            "unit": "건",
            "chars": 0,
        },
        {
            "id": "cover_guides",
            "label": "프로그램이 덧붙이는 문항 맞춤 안내",
            "detail": "내 글이 아니에요. 만든 뒤 자소서를 쓸 때 문항 유형과 분량에 맞춰 덧붙이는 쓰기 안내 문서예요",
            "count": 0,
            "unit": "건",
            "chars": 0,
        },
        {
            "id": "program_instructions",
            "label": "프로그램이 덧붙이는 쓰기 지시문",
            "detail": "내 글이 아니에요. 지어내지 않기 · 형식 지키기 등 프로그램의 고정 지시문이에요",
            "count": 1,
            "unit": "건",
            "chars": len(v3_ai.CORE_RULES),
        },
        {
            "id": "current_message",
            "label": "지금 보내려는 말",
            "detail": "승인한 뒤에 이 대화에 치는 말도 같은 곳으로 가요",
            "count": 0,
            "unit": "건",
            "chars": 0,
        },
    ]
    title = ("새 지원할 곳 만들기 · %s" % clean_co) if clean_co else "새 지원할 곳 만들기"
    total_chars = sum(item["chars"] for item in sends)
    return title, sends, total_chars


def _extra_calls_info(scope: str) -> dict:
    if scope == "source":
        return {
            "max_extra": 1,
            "summary": "응답이 시작되기 전에 연결이 끊기면 뒤에서 최대 1번 다시 불러요.",
            "details": [
                "스트리밍 응답 시작 전 연결이 끊기면 새 세션으로 최대 1번 다시 불러요.",
            ],
        }
    details = [
        "자소서 초안 쓰기: 결함이 발견되면 보정 1번 + 영어 번역체 구문이 있으면 다듬기 1번(최대 2번 추가)",
        "먼저 짜기는 누를 때마다 AI를 1번 불러요.",
        "두 방식으로 써서 견주기는 누를 때마다 AI를 2번 불러요(결정·계획 방식 1번 + 지금 방식 1번).",
        "응답이 시작되기 전에 연결이 끊기면 새 세션으로 최대 1번 다시 불러요.",
    ]
    if scope == "new_target":
        details.insert(0, "공고에서 회사명이나 직무가 확실하지 않으면 AI로 1번 읽어 확인해요.")
    return {
        "max_extra": 3,
        "summary": "자소서 초안 하나를 만들 때 뒤에서 최대 2번 더 부를 수 있어요(결함 보정 1번, 번역체 다듬기 1번). 먼저 짜기는 누를 때마다 1번, 견주기는 2번 불러요. 연결이 끊기면 1번 다시 불러요.",
        "details": details,
    }


def compute_digest(
    scope: str,
    scope_id: str,
    agent_id: str,
    command: str,
    send_kinds: list,
    not_sent: list,
    external_host_keys: list,
    model: str = "",
    effort: str = "",
) -> str:
    """보내는 종류 · 보낼 곳 · 모델 · 세기 · 명령 · 바깥 사이트를 묶어 지문을 만든다(글 내용의 길이는 넣지 않는다)."""
    raw = json.dumps(
        {
            "v": 1,
            "scope": scope,
            "scope_id": scope_id,
            "agent_id": agent_id,
            "model": str(model or ""),
            "effort": str(effort or ""),
            "command": command,
            "send_kinds": list(send_kinds),
            "not_sent": list(not_sent),
            "external_host_keys": list(external_host_keys),
        },
        ensure_ascii=False,
        sort_keys=True,
    )
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()


class ApprovalStore:
    """서버 메모리에만 승인을 기록하는 장부. 파일이나 DB 에 쓰지 않는다."""

    def __init__(self):
        self._lock = threading.Lock()
        self._items = {}  # key -> {"scope", "scope_id", "digest", "title", "agent_id", "approved_at"}

    @staticmethod
    def key_for(scope: str, scope_id: str = "") -> str:
        if scope == "new_target":
            return "new_target"
        return "%s:%s" % (scope, scope_id)

    def is_approved(self, scope: str, scope_id: str, expected_digest: str) -> bool:
        key = self.key_for(scope, scope_id)
        with self._lock:
            entry = self._items.get(key)
            return bool(entry and entry.get("digest") == expected_digest)

    def approve(self, scope: str, scope_id: str, digest: str, title: str = "", agent_id: str = "") -> dict:
        key = self.key_for(scope, scope_id)
        rec = {
            "scope": scope,
            "scope_id": "new" if scope == "new_target" else scope_id,
            "digest": digest,
            "title": title,
            "agent_id": agent_id,
            "approved_at": v3_db.now_iso(),
        }
        with self._lock:
            self._items[key] = rec
        return dict(rec)

    def transfer_new_target(self, new_target_id: str, target_digest: str, target_title: str = "", agent_id: str = "") -> dict:
        """새 지원할 곳 승인을 방금 만든 지원할 곳의 승인으로 이어 주고, 대기 중인 new_target 승인은 비운다."""
        rec = {
            "scope": "target",
            "scope_id": new_target_id,
            "digest": target_digest,
            "title": target_title,
            "agent_id": agent_id,
            "approved_at": v3_db.now_iso(),
        }
        with self._lock:
            self._items.pop("new_target", None)
            self._items[self.key_for("target", new_target_id)] = rec
        return dict(rec)

    def revoke(self, scope: str, scope_id: str = "") -> bool:
        key = self.key_for(scope, scope_id)
        with self._lock:
            return self._items.pop(key, None) is not None

    def list_approved(self) -> list:
        with self._lock:
            return [
                {
                    "scope": v["scope"],
                    "scope_id": v["scope_id"],
                    "title": v["title"],
                    "agent_id": v["agent_id"],
                    "approved_at": v["approved_at"],
                }
                for v in self._items.values()
            ]

    def clear(self) -> None:
        with self._lock:
            self._items.clear()


def filter_cover_intel(target, excluded):
    """제외한 공고 요건을 기본 브리프에서 다시 보내지 않는다."""
    intel = target.get("intel") or {}
    posting = intel.get("posting_breakdown") or {}
    must = posting.get("must_haves") or []
    if not any("point:req_%d" % i in excluded for i in range(min(len(must), 6))):
        return target
    kept = [m for i, m in enumerate(must[:6]) if "point:req_%d" % i not in excluded]
    return dict(target, intel=dict(intel, posting_breakdown=dict(posting, must_haves=kept)))


def filter_cover_output(output, linked, credentials, points, has_plan, excluded):
    if not excluded:
        return output
    content = dict(output.get("content") or {})
    if any(key.startswith("source:") for key in excluded):
        content["cited_source_ids"] = [s["id"] for s in linked]
    if any(key.startswith("credential:") for key in excluded) and not credentials:
        content["include_credentials"] = False
    if any(key.startswith("point:") for key in excluded):
        content["selected_point_ids"] = [point["id"] for point in points]
    if "cover_plan" in excluded or not has_plan:
        content.pop("cover_plan", None)
    return dict(output, content=content)


def request_history(chat):
    """보여 주는 열쇠는 고정하고, AI 에게는 role/text만 전달한다."""
    return [{"id": m.get("id"), "at": m.get("at"), "role": m["role"], "text": (m.get("text") or "")[:800]}
            for m in (chat.get("messages") or [])[-10:] if (m.get("text") or "").strip()]


def compare_request_bodies(body):
    common = dict(body, compare_mode=False, ab_mode=False, plan_mode=False, style_type_id="")
    return common, dict(common, decision_type_id="", cover_plan={})


class RequestMaterials:
    """한 요청의 재료를 기록하면서 제외한다. ID는 이미 고른 재료에만 적용한다."""

    def __init__(self, excluded):
        self.excluded = {x for x in excluded if isinstance(x, str)} if isinstance(excluded, list) else set()
        self.items = []
        self.key_counts = {}

    def stable_key(self, prefix, identity):
        """ID 없는 예전 자료에도 순서와 무관한 열쇠를 붙인다."""
        fingerprint = hashlib.sha256(json.dumps(identity, ensure_ascii=False, sort_keys=True).encode("utf-8")).hexdigest()
        base = prefix + ":" + fingerprint
        count = self.key_counts.get(base, 0) + 1
        self.key_counts[base] = count
        # 내용까지 같은 중복 항목은 React 목록에서도 서로 다른 열쇠를 가진다.
        return base if count == 1 else "%s:%d" % (base, count)

    def take(self, key, label, value, *, optional=True, chars=None, empty=None):
        if not value:
            return value
        if chars is None:
            chars = len(v3_ai._escape_prompt_json(value))
        excluded = optional and key in self.excluded
        self.items.append({"id": key, "label": label, "chars": chars,
                           "can_exclude": optional, "excluded": excluded})
        return empty if excluded else value

    def applied_exclusions(self):
        return {item["id"] for item in self.items if item["excluded"]}

    def cards(self, prefix, cards, label_prefix="경험", *, compact=False):
        kept = []
        for card in cards:
            material = v3_ai.intel_source_briefs([card])[0] if compact else card
            if self.take(prefix + ":" + card["id"], label_prefix + " · " + (card.get("title") or "이름 없는 경험"), material):
                kept.append(card)
        return kept

    def history(self, history):
        kept = []
        for m in history[-8:]:
            material = {"role": m["role"], "text": m["text"]}
            key = ("history:" + str(m["id"]) if m.get("id") else
                   self.stable_key("history", dict(material, at=m.get("at"))))
            if self.take(key, ("내 말" if m["role"] == "user" else "AI 답변") + " · " + m["text"][:45], material):
                kept.append(material)
        return kept

    def finish(self, prompt):
        # 각 JSON 객체·텍스트의 길이를 직접 세고, 남은 구획 표지와 지시를 안내에 포함한다.
        count = sum(i["chars"] for i in self.items if not i["excluded"])
        self.take("program_instructions", "프로그램이 덧붙이는 안내와 형식", True,
                  optional=False, chars=max(0, len(prompt) - count))
        return {"request_items": self.items, "request_total_chars": len(prompt)}

    def fixed_section(self, prompt, key, label, tag):
        start = prompt.find("<" + tag + ">\n")
        if start >= 0:
            start += len(tag) + 3
            end = prompt.find("\n</" + tag + ">", start)
            if end >= 0:
                self.take(key, label, True, optional=False, chars=end - start)

    def posting(self, target, limit):
        text = (target.get("posting_text") or "")[:limit]
        if text and not self.take("posting_text", "공고 원문", text, chars=len(v3_ai._escape_prompt_json(text)) - 2):
            return dict(target, posting_text="")
        return target


def build_preview(
    db: v3_db.CareerDB,
    approvals: ApprovalStore,
    scope: str,
    scope_id: str = "",
    agent: str = None,
    url: str = "",
    company: str = "",
    role: str = "",
    posting_text: str = "",
    collect_intel: bool = True,
    att_extractor=None,
    message: str = "",
    imported_text: str = "",
) -> dict:
    """승인 창에 보일 모든 정보와 지문, 현재 승인 여부를 돌려준다."""
    if scope not in SCOPES:
        raise ValueError("승인 작업 종류가 올바르지 않아요.")

    settings = db.get_settings()
    has_dart_key = bool(str(settings.get("dart_api_key") or "").strip())
    dest = _agent_destination(db, agent_override=agent, scope=scope)
    clean_scope_id = "new" if scope == "new_target" else str(scope_id or "").strip()

    if scope == "source":
        if not clean_scope_id:
            raise ValueError("경험 번호가 필요해요.")
        title, sends, total_chars = _measure_source_sends(
            db,
            clean_scope_id,
            att_extractor=att_extractor,
            message=message,
            imported_text=imported_text,
        )
    elif scope == "target":
        if not clean_scope_id:
            raise ValueError("지원할 곳 번호가 필요해요.")
        title, sends, total_chars = _measure_target_sends(db, clean_scope_id, message=message)
    else:
        title, sends, total_chars = _measure_new_target_sends(
            db,
            url=url,
            company=company,
            role=role,
            posting_text=posting_text,
            collect_intel=bool(collect_intel),
        )

    not_sent = list(NOT_SENT[scope])
    sites = _external_sites(scope, has_dart_key=has_dart_key, url=url, collect_intel=bool(collect_intel))
    send_kinds = [item["id"] for item in sends]
    host_keys = [s["host_key"] for s in sites]
    browser = research_browser.status()["browser"] if sites else ""
    if sites:
        # 브라우저가 바뀌면 이전 브라우저에서 받은 승인을 재사용하지 않는다.
        host_keys.append("browser:" + (browser or "manual"))
    if browser in ("Chrome", "Edge"):
        sites.append({
            "name": "Playwright 브라우저 도구",
            "host": "files.pythonhosted.org",
            "what_sent": "첫 사용 또는 복구 시 운영체제에 맞는 도구만 받습니다. 공고 주소와 개인 자료는 보내지 않아요.",
        })
        host_keys.append("files.pythonhosted.org")
    research = bool(browser and dest.get("installed") and (scope == "target" or collect_intel))
    if research:
        send_kinds.append("public_followups_v1")
    digest = compute_digest(
        scope=scope,
        scope_id=clean_scope_id,
        agent_id=dest["agent_id"],
        command=dest["command"],
        send_kinds=send_kinds,
        not_sent=not_sent,
        external_host_keys=host_keys,
        model=dest.get("model") or "",
        effort=dest.get("effort") or "",
    )
    approved = approvals.is_approved(scope, clean_scope_id, digest) if approvals is not None else False

    approve_payload = {
        "scope": scope,
        "scope_id": clean_scope_id,
        "digest": digest,
    }
    if agent and v3_ai.AGENTS.default_id(agent) != v3_ai.AGENTS.default_id(settings.get("agent")):
        approve_payload["agent"] = dest["agent_id"]
    if scope == "new_target":
        approve_payload["url"] = (url or "").strip()
        approve_payload["collect_intel"] = bool(collect_intel)

    return {
        "scope": scope,
        "scope_id": clean_scope_id,
        "title": title,
        "approved": approved,
        "digest": digest,
        "destination": dest,
        "sends": sends,
        "total_chars": total_chars,
        "not_sent": not_sent,
        "extra_calls": _extra_calls_info(scope),
        "browser": browser,
        "research_note": ("추가 조사에만 AI를 1회 불러요. 회사명·직무, 공고 앞 2,400자까지와 공개 검색 결과 제목·요약 10건까지로 "
                          "더 찾을 주제를 고릅니다. 개인 기록과 로그인 정보는 이 요청에 넣지 않아요. 기본 검색 6회에 최대 2회 추가해요.") if research else "",
        "external_sites": [
            {"name": s["name"], "host": s["host"], "what_sent": s["what_sent"]}
            for s in sites
        ],
        "can": CAN_DESC,
        "once_note": ONCE_NOTE,
        "approve_payload": approve_payload,
    }
