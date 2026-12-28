#!/usr/bin/env python3
"""커리어 스튜디오 v3 바깥 전송 범위의 하나뿐인 자리(목록 · 승인 창 재료 계산 · 지문 · 메모리 승인 장부).

지키는 것:
- 이 Mac 밖(로컬 AI CLI 에이전트 · 외부 웹 사이트 · 선택 OpenDART API)으로 나가는 길과 보내는/보내지 않는 범위를 한 곳에 둔다.
- 승인 창에 보이는 개수와 글자 수는 실제 프롬프트를 만드는 코드(ai.py · style_profile.py · server.py)와 같은 자료에서 바로 센다.
- 승인 장부(ApprovalStore)는 서버 메모리에만 둔다. 파일이나 DB 에 적지 않으므로 프로그램을 다시 띄우면 다시 묻는다.
- 지문(digest)은 작업 단위 · 보낼 곳(에이전트와 실행 명령) · 보내는 종류 · 보내지 않는 것 · 묻는 바깥 사이트만 묶는다.
  글을 고치거나 소스를 보태도 지문은 바뀌지 않고, 보낼 곳이나 보내는 종류 · 바깥 사이트가 바뀌었을 때만 다시 묻는다.
- 새 자소서에 선택한 한 편의 답변은 보낼 자료에서 확인한 요청에만 넣는다.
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
import ai_prompts  # noqa: E402
import ai_guides  # noqa: E402
import ai_text  # noqa: E402
import dialogue
import lexicon
import record_flow
import research_notes
import company_chat
import cover_prompt  # noqa: E402
import cover_request  # noqa: E402
import decisions  # noqa: E402
import private_material
import prose_guide  # noqa: E402
import research_browser  # noqa: E402
import ai_engine as base_ai  # noqa: E402
import ai_preflight as v3_ai_preflight  # noqa: E402
import db as v3_db  # noqa: E402
import request_model  # noqa: E402
import style_profile  # noqa: E402

SCOPES = ("target", "new_target", "source", "style_recommend", "posting_read")
WORK_PLACEHOLDER = "<작업 폴더>"
STYLE_RECOMMEND_NOT_SENT = [
    "합격 자소서 원문과 문장(한 줄도 보내지 않아요)",
    "내 경험 · 이력 · 자소서 원고",
    "OpenDART 인증키와 설정 · 프로필",
]
DOC_STYLE_RECOMMEND_NOT_SENT = [
    "참고 이력서·포트폴리오 원문과 본문 문장",
    "내 경험 · 이력 · 자소서 · 이력서 · 포트폴리오 원고",
    "OpenDART 인증키와 설정 · 프로필",
]

SOURCE_HISTORY_LIMIT = dialogue.MESSAGE_COUNT
SOURCE_REPLY_LIMIT = dialogue.QUESTION_CHARS
_CHAT_RANGE = (f"최근 메시지 {SOURCE_HISTORY_LIMIT}개와 직접 고정한 내 말 {dialogue.PIN_LIMIT}개까지, "
               f"합계 {dialogue.HISTORY_CHARS:,}자 이내")

# 커리어 스튜디오에서 이 Mac 밖으로 나가는 길의 목록
OUTBOUND_PATHS = [
    {
        "id": "posting_read", "endpoint": "POST /api/v3/postings/preview",
        "approval_scope": "posting_read", "destination": "공개 채용 공고 페이지",
        "sends": ["입력한 채용 공고 주소"],
        "not_sent": ["직접 적은 글과 첨부 이미지", "내 경험과 서류", "AI 요청"],
        "extra_calls": "공고 페이지를 열어 공개된 본문과 모집 이미지를 확인합니다.",
    },
    {
        "id": "style_recommend",
        "endpoint": "POST /api/v3/rlhf/references/recommend-ai",
        "approval_scope": "style_recommend",
        "destination": "연결한 AI 에이전트(Claude Code · Codex · Gemini (Antigravity))",
        "sends": [
            "회사명 · 직무 · 직무군 · 문항 · 글자 수 한도",
            "참고 글 최대 16편의 전개 단계 · 문장 리듬 · 도입 · 문단 수 · 합격 연도 등 구조 요약",
            "지원할 곳에서 열면 신입·경력 구분과 기업의 요약·전략·직무 핵심, 내 기업조사 메모 앞 400자(해당 지원의 승인 사용)",
        ],
        "not_sent": STYLE_RECOMMEND_NOT_SENT,
        "extra_calls": "추천을 요청할 때 최대 한 번 불러요",
    },
    {
        "id": "doc_style_recommend",
        "endpoint": "POST /api/v3/rlhf/doc-references/recommend-ai",
        "approval_scope": "style_recommend",
        "destination": "연결한 AI 에이전트(Claude Code · Codex · Gemini (Antigravity))",
        "sends": [
            "회사명 · 직무 · 직무군 · 신입 또는 경력 구분",
            "참고 문서 최대 16편의 제목 · 직무 · 연도 · 유형과 구성 순서 · 분량 등 구조 요약",
            "지원할 곳에서 열면 저장한 기업 요약·전략·직무 핵심과 내 기업조사 메모 앞 400자(해당 지원의 승인 사용)",
        ],
        "not_sent": DOC_STYLE_RECOMMEND_NOT_SENT,
        "extra_calls": "추천을 요청할 때 최대 한 번 불러요",
    },
    {
        "id": "source_chat",
        "endpoint": "POST /api/v3/ai/stream (mode=source_chat)",
        "approval_scope": "source",
        "destination": "연결한 AI 에이전트(Claude Code · Codex · Gemini (Antigravity))",
        "sends": [
            "그 경험 카드 1개(제목 · 소속 · 기간 · 정리 칸 · 꼬리표 · 숫자 확인 상태)",
            "그 경험에 붙인 문서 파일에서 뽑은 글(최대 4개 · 파일당 10,000자 · 합 16,000자)",
            f"이번에 보낸 말과 이 경험의 {_CHAT_RANGE}. AI가 물은 내용은 각 {SOURCE_REPLY_LIMIT}자까지",
            "'카드로 나누기'를 누르면 그 카드의 '가져온 원문'(앞 40,000자까지)과 내가 보낸 말만",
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
            f"기업 분석에는 공고 앞 {ai_prompts.INTEL_POSTING_CHARS:,}자까지, 공고에 관해 물을 때는 앞 {company_chat.POSTING_LIMIT:,}자까지",
            f"공고 질문에는 회사와 직무, 고른 공개 자료(본문 합계 {company_chat.SOURCES_LIMIT:,}자까지), 같은 자료로 나눈 대화({_CHAT_RANGE})와 지금 질문만",
            "모아 둔 기업 자료 요약(DART · KIND · 공식 IR · 실적 등 항목당 최대 4,200자)",
            "기업 분석을 만들 때 내 기업조사 메모 앞 6,000자",
            "기업 분석을 만들 때만 내 경험 가운데 최근 24개의 종류 · 제목 · 한 줄 요약 · 꼬리표",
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
            "이 문항의 제목 · 글자 수 한도 · 현재 본문, 직접 고른 신입·경력 구분과 글의 방향",
            "이 문항에 고른 내 경험만(고르지 않은 경험은 보내지 않아요)",
            "이 문항에 고른 참고 글 한 편의 답변 원문(새 초안을 요청하며 보낼 자료에서 확인할 때만)",
            "이력 · 자격(이 문항에서 켰을 때만, 최대 12개)",
            "기본 회사 · 공고 맥락(공고 글 앞 1,800자)과 이 문항에 고른 기업 분석 포인트",
            "회사·직무를 묻거나 메모를 고른 문항의 내 기업조사 메모 앞 1,500자",
            "글을 쓰는 법과 문항 안내, 내 문체 취향 요약(최대 1,100자. 통계 · 내 메모 · 이 문항에서 👍 👎를 붙인 내 초안 문장 넷까지)",
            "이 문항에 고른 경험의 숫자와 확인 상태(확인됨 · 확인 필요)",
            "고른 글의 유형(결정과 까닭. 좋아요를 붙인 글에서 뽑아 정리한 글이고 합격 글의 문장은 없어요)과 먼저 짠 계획(받은 경우에만)",
            "겉모양 참고로 고른 유형의 뼈대(합격 글 여러 편에서 낸 통계. 합격 글의 문장은 없어요. 고른 경우에만)",
            f"같은 재료를 고른 이 문항의 대화({_CHAT_RANGE})와 내가 보낸 말",
        ],
        "not_sent": [
            "이 문항에서 고르지 않은 다른 경험 · 관점",
            "꺼 둔 이력 · 자격과 체크하지 않은 기업 분석 포인트",
            "경험에 붙인 첨부 파일 원문",
            "다른 문항 · 다른 지원할 곳의 서류",
            "선택한 한 편을 제외한 참고 글과 OpenDART 인증키",
        ],
        "extra_calls": "초안 하나에 뒤에서 1번 더 불러 걸리는 문장을 다듬어요(공고가 적지 말라고 한 말이 남거나 분량을 넘기면 1번씩 더), 계획 짜기는 누를 때마다 1번, 견주기는 2번, 끊기면 1번 다시 시도해요",
    },
    {
        "id": "write_resume_portfolio",
        "endpoint": "POST /api/v3/ai/stream (mode=write, kind=resume|portfolio|career|project)",
        "approval_scope": "target",
        "destination": "연결한 AI 에이전트(Claude Code · Codex · Gemini (Antigravity))",
        "sends": [
            "이력서와 포트폴리오에는 해당 서류에 남긴 경험과 공개를 허용한 확인 수치, 이력 · 자격(최대 12개), 기업 분석 또는 공고",
            "이력서와 포트폴리오에 직접 고른 비식별 참고 문서 한 편과 구조 설계도(보낼 자료에서 확인할 때만)",
            "이력서와 포트폴리오에는 내 기업조사 메모 앞 2,400자",
            "이력서에는 직접 고른 신입·경력 구분과 글의 방향",
            "경력기술서와 프로젝트 정리에는 해당 서류에 고른 경험과 공개를 허용한 확인 수치, 회사·직무 요약과 공고 요건",
            f"작성 중인 서류, 같은 자료로 이어진 대화({_CHAT_RANGE})와 지금 부탁한 말",
        ],
        "not_sent": [
            "이 지원할 곳에 연결하지 않은 경험 · 관점",
            "경험에 붙인 첨부 파일 원문",
            "자소서 문항 글과 다른 지원할 곳의 서류",
            "선택한 한 편을 제외한 참고 문서 · 합격 자소서 원문 · 문체 취향 요약 · OpenDART 인증키",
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
            "등록한 지원의 기업 분석·서류·합격 스타일 추천을 요청할 때 내 기업조사 메모 발췌",
            "회사명 · 직무가 비었거나 확실하지 않을 때 공고 원문 최대 24,000자(넘으면 앞 18,000자와 뒤 6,000자)를 AI에 보냄",
            "추가 조사 선택 시 회사명 · 직무 · 공고 일부와 공개 검색 결과 제목 · 요약만 AI에 보냄",
            "기업 자료 모으기가 켜져 있으면 회사 이름과 지원 직무(24자까지)를 바깥 사이트에 검색(Aside 가 있을 때만. OpenDART 키 설정 시 OpenDART API 포함)",
        ],
        "not_sent": [
            "내 경험 · 이력 · 관점 · 자소서 · 포트폴리오 글(단, 이어지는 기업 분석 작업 승인까지 함께 포함됨을 미리 안내)",
            "남의 합격 자소서 원문",
        ],
        "extra_calls": "공고 판독 AI 0~1회 + 바깥 웹 검색 기본 5회 · AI 판단 1회로 추가 최대 2회 · 페이지 읽기 최대 5곳(웹 검색은 Aside 가 있을 때만)",
    },
    {
        "id": "collect_intel",
        "endpoint": "POST /api/v3/targets/<id>/collect-intel",
        "approval_scope": "target",
        "destination": "DART · KIND · 웹 검색/공식 IR 페이지(Aside 우선, 없으면 연결한 AI 웹검색 폴백) · OpenDART API(키 설정 시)",
        "sends": [
            "지원할 곳의 회사 이름과 지원 직무(24자까지)",
            "추가 조사 선택(Aside) 또는 AI 웹검색 폴백(Aside 미설치) 시 회사명 · 직무 · 공고 앞 2,400자만 AI에 보냄(개인 자료 0바이트)",
            "설정에 OpenDART 인증키가 있으면 OpenDART 공식 API(opendart.fss.or.kr)에 인증키와 회사 이름 조회",
        ],
        "not_sent": [
            "내 경험 · 이력 · 관점 · 증빙 · 자소서 · 이력서 · 포트폴리오 글 전부",
            "남의 합격 자소서 원문",
        ],
        "extra_calls": "Aside가 있으면 웹 검색 기본 5회 · AI 판단 1회로 추가 최대 2회 + 공개 페이지 원문 받기 최대 5곳; Aside가 없으면 연결한 AI 웹검색 폴백 1회(파일·명령 도구 끔) + OpenDART API 조회 최대 5회",
    },
    {
        "id": "intel_from_url",
        "endpoint": "POST /api/v3/targets/<id>/intel-sources/from-url",
        "approval_scope": "target",
        "destination": "내가 넣은 주소의 페이지(Aside · Chrome · Edge 중 하나로 읽고, PDF 는 바로 받아요)",
        "sends": [
            "내가 넣은 주소(그 페이지를 여는 요청)",
        ],
        "not_sent": [
            "내 경험 · 이력 · 관점 · 증빙 · 자소서 · 이력서 · 포트폴리오 글 전부",
            "남의 합격 자소서 원문",
        ],
        "extra_calls": "한 번에 주소 다섯 개까지",
    },
]

NOT_SENT = {
    "style_recommend": STYLE_RECOMMEND_NOT_SENT,
    "source": [
        "다른 내 경험(경험 · 이력 · 관점 · 증빙)",
        "지원할 곳의 공고 · 기업 자료 · 자소서 · 이력서 · 포트폴리오",
        "남의 합격 자소서 원문과 문체 고르기 기록",
        "설정의 OpenDART 인증키와 내 프로필",
    ],
    "target": [
        "작성에 직접 선택한 비식별 참고 문서 한 편을 뺀 나머지 참고 글·문서",
        "기업 분석 대화에는 내 경험의 글 전체를 보내지 않아요(경험마다 종류 · 제목 · 한 줄 요약 · 꼬리표만 가요)",
        "자소서 문항에서 고르지 않은 다른 내 경험(문항 쓰기 때)",
        "이력 · 자격(자소서 문항에서 끄면 보내지 않아요)",
        "경험에 붙인 첨부 파일 원문(기업 분석 · 서류 쓰기에는 보내지 않아요)",
        "다른 지원할 곳의 공고 · 기업 자료 · 서류",
        "설정의 OpenDART 인증키는 AI 에이전트에 보내지 않아요(OpenDART 조회에만 써요)",
        "기업 자료 모으기와 주소 읽기에는 내 경험 · 이력 · 자소서를 보내지 않아요",
    ],
    "new_target": [
        "작성에 직접 선택한 비식별 참고 문서 한 편을 뺀 나머지 참고 글·문서",
        "공고 받기, 기업 자료 모으기, 주소 읽기에는 내 경험 · 이력 · 자소서를 보내지 않아요",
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


def _agent_destination(
    db: v3_db.CareerDB, agent_override: str = None, scope: str = "target", *, ai_choice: dict = None,
) -> dict:
    settings = db.get_settings()
    if ai_choice is None:
        agent_id, agent = v3_ai_preflight.resolve_selected_agent(settings, agent_override=agent_override)
        ai_opts = (settings.get("ai_options") or {}).get(agent_id) or {}
        selected_model = str(ai_opts.get("model") or "").strip()
        selected_effort = str(ai_opts.get("effort") or "").strip()
    else:
        ai_choice, agent = request_model.resolve(settings, ai_choice, agent_override=agent_override)
        agent_id = ai_choice["agent"]
        selected_model = ai_choice["model"]
        selected_effort = ai_choice["effort"]
    exe = agent.get("bin") or ("agy" if agent_id == "gemini" else agent_id)
    effective_effort = selected_effort or None
    default_eff_label = "기본 (프로그램이 정한 세기)"
    if agent_id == "claude":
        if ai_choice is None:
            effective_effort = selected_effort or ("low" if scope == "source" else "medium")
            default_eff_label = "기본 (이 작업은 낮음)" if scope == "source" else "기본 (이 작업은 보통)"
        cmd = base_ai._claude_cmd(
            exe,
            cli_session_id=None,
            effort=effective_effort,
            model=selected_model or None,
        )
    elif agent_id == "gemini":
        effective_effort = base_ai.gemini_effort(selected_model, selected_effort)
        selected_effort = effective_effort or ""
        cmd = base_ai._gemini_cmd(
            exe,
            cli_session_id=None,
            model=selected_model or None,
            effort=effective_effort,
        )
    else:
        cmd = base_ai._codex_cmd(
            exe,
            pathlib.Path(WORK_PLACEHOLDER),
            cli_session_id=None,
            model=selected_model or None,
            effort=effective_effort,
        )
    model_label = selected_model if selected_model else "기본 (프로그램이 정한 모델)"
    effort_label = _EFFORT_LABELS.get(selected_effort, selected_effort) if selected_effort else default_eff_label
    destination = {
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
    if ai_choice is not None:
        destination["ai_choice"] = ai_choice
    return destination


def _external_sites(scope: str, has_dart_key: bool, url: str = "", collect_intel: bool = True, web_search: bool = True) -> list:
    """이 작업에서 실제로 부르는 바깥 사이트. 웹 검색은 Aside 가 있을 때만 한다(intel.collect_target_intel)."""
    if scope in ("source", "style_recommend"):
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
    collecting = scope == "target" or collect_intel
    if collecting and web_search:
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
                "host_key": "aside_web_search",
                "name": "웹 검색 · 공식 홈페이지와 제품·사례·채용 · IR·뉴스(원문 최대 5곳)",
                "host": "검색 결과 페이지",
                "what_sent": "회사 이름과 지원 직무(24자까지)로 공개 페이지 검색 · 읽기(내 글은 보내지 않아요)",
            },
        ])
    if collecting and has_dart_key:
        sites.append({
            "host_key": "opendart.fss.or.kr",
            "name": "OpenDART 공식 API",
            "host": "opendart.fss.or.kr",
            "what_sent": "설정한 OpenDART 인증키와 회사 이름 조회",
        })
    if collecting:
        # 새 지원할 곳의 승인은 만든 뒤의 작업으로 이어지므로 거기서 하는 주소 읽기도 함께 보인다
        sites.append({
            "host_key": "typed_url",
            "name": "내가 '주소로 읽어 오기'에 넣은 페이지(한 번에 5곳까지)",
            "host": "내가 넣은 주소",
            "what_sent": "그 페이지를 여는 요청(내 글은 보내지 않아요)",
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
    items = RequestMaterials(None)
    items.privacy = private_material.Scope(db, ids=[source_id], sources=[src])
    stamp = source_context(src, att_texts)
    att_texts = [att for att in att_texts if not items.privacy.find([att.get("name"), att.get("text")])]
    history_tail = items.history(request_history(chat), interview=True, stamp=stamp, legacy=True)
    src = source_chat_card(src, privacy=items.privacy)
    card_chars = len(ai_text._escape_prompt_json(src))
    att_chars = sum(len(a.get("text") or "") for a in att_texts)
    hist_chars = sum(len(m.get("text") or "") for m in history_tail)
    raw_msg = (message or "").strip()
    imp_text, user_msg = _split_source_message(raw_msg, imported_text)
    imp_chars = len(imp_text)
    msg_chars = len(user_msg)
    full_prompt = ai_prompts.build_source_chat_prompt(src, history_tail, raw_msg, False, attachments_text=att_texts)
    if note := items.privacy.current_note(raw_msg):
        full_prompt += "\n\n" + note
    guide_chars = max(0, len(full_prompt) - (card_chars + att_chars + hist_chars + imp_chars + msg_chars))

    sends = [
        {
            "id": "source_card",
            "label": "이 경험 카드의 내용",
            "detail": "제목 · 소속 · 기간 · 정리 칸 · 꼬리표 · 숫자 확인 상태. 파일 이름은 고른 문서의 것만 보내요.",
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
            "detail": f"{_CHAT_RANGE}. 길면 내 말의 처음과 끝, 정정한 부분을 우선해요. AI의 마지막 질문이나 답변 끝은 {SOURCE_REPLY_LIMIT}자까지 남겨요.",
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


def _research_notes_sends(notes):
    target = {research_notes.FIELD: notes}
    intel = research_notes.excerpt(target, research_notes.INTEL_CHARS)
    document = research_notes.excerpt(target, research_notes.DOCUMENT_CHARS)
    document_chars = len(ai_text._escape_prompt_json(document)) if document else 0
    chars = max(len(ai_text._escape_prompt_text(intel)), document_chars)
    return {
        "id": research_notes.FIELD,
        "label": research_notes.LABEL,
        "detail": "연결한 AI에만 보내요. 기업 분석 앞 6,000자, 이력서·포트폴리오 앞 2,400자, "
                  "회사·직무 문항이나 메모를 고른 자소서 앞 1,500자, 합격 스타일 추천 앞 400자까지 읽어요.",
        "count": int(bool(notes)),
        "unit": "건",
        "chars": chars,
    }


def _measure_target_sends(db: v3_db.CareerDB, target_id: str, message: str = "", agent: str = "") -> tuple:
    tgt = db.get_target_detail(target_id)
    if not tgt:
        raise KeyError("지원할 곳을 찾을 수 없어요.")

    # 작업 1회의 승인 범위에는 분석과 공고 질문이 모두 있다. 아래의 요청별 목록은 실제 전송량이다.
    posting_payload = {
        "company": tgt["company"],
        "role": tgt["role"],
        "job_group": tgt.get("job_group") or "",
        "deadline": tgt["deadline"],
        "url": tgt["url"],
        "posting_text": dialogue.prefix(tgt.get("posting_text") or "", company_chat.POSTING_LIMIT),
    }
    posting_chars = len(json.dumps(posting_payload, ensure_ascii=False, indent=1))

    collected_sources = [s for _, s in company_chat.eligible_sources(tgt)]
    compact_collected = ai_prompts.intel_collected_briefs(collected_sources)
    collected_chars = len(json.dumps(compact_collected, ensure_ascii=False, indent=1)) if compact_collected else 0

    # 기업 분석 대화에 가는 내 소스: 프롬프트를 만드는 그 함수(ai_prompts.intel_source_briefs)가 내는 것 그대로 센다
    # (소스마다 종류 · 제목 · 한 줄 요약 · 꼬리표만. 사용자 발언 T80, 결정 Q113 A)
    all_sources = db.list_sources()          # 요청 하나에 한 번만 읽어 넘겨 쓴다
    compact_db = ai_prompts.intel_source_briefs(all_sources)
    all_sources_chars = len(json.dumps(compact_db, ensure_ascii=False, indent=1)) if compact_db else 0

    # 서류 쓰기에 가는 소스: 이 지원할 곳에 연결한 소스(이력서 · 포트폴리오)와, 자소서 문항마다 고른 소스
    # (문항에서는 연결하지 않은 '다른 내 소스'도 고를 수 있어 그것까지 센다. 2026-12-19 다시 검증)
    _doc_source_ids = [str(sid) for sid in (tgt.get("linked_source_ids") or [])]
    for _o in (tgt.get("outputs") or []):
        if _o.get("kind") == "cover":
            _doc_source_ids += [str(sid) for sid in ((_o.get("content") or {}).get("cited_source_ids") or []) if str(sid).strip()]
    linked = [s for s in (db.get_source(sid) for sid in dict.fromkeys(_doc_source_ids)) if s]
    linked_chars = len(json.dumps(linked, ensure_ascii=False, indent=1)) if linked else 0

    creds = [s for s in all_sources if s["kind"] == "credential"][:12]
    creds_chars = len(json.dumps(creds, ensure_ascii=False, indent=1)) if creds else 0

    outputs = tgt.get("outputs") or []
    outputs_chars = sum(len(json.dumps(o, ensure_ascii=False, indent=1)) for o in outputs)

    rlhf_prof = style_profile.build_personal_style_profile(db)
    style_block = rlhf_prof.get("prompt_block") or ""
    style_chars = len(style_block)
    corpus_c = rlhf_prof.get("corpus") or {}
    draft_c = rlhf_prof.get("draft") or {}
    style_fb_cnt = int(corpus_c.get("liked_count") or 0) + int(corpus_c.get("disliked_count") or 0) + int(draft_c.get("total_count") or 0)

    consult_items = RequestMaterials(None)
    consult_prompt = company_chat.build(db, tgt, (message or "").strip(), consult_items)
    thread = [i for i in consult_items.items if i["id"].startswith("history:")]
    chat_msg_cnt = len(thread)
    chat_chars = sum(i["chars"] for i in thread)
    available = record_flow.available(db, tgt)
    selected = {o["id"]: record_flow.selection(o, available.values()) for o in outputs if o.get("kind") in record_flow.LABELS}

    # 서류 쓰기 프롬프트에 함께 가는 소스의 숫자와 확인 상태(ai_prompts.format_source_numbers_section 이 만드는 글 그대로 센다)
    numbers_cnt = sum(len(s.get("numbers") or []) for s in linked)
    numbers_chars = len(ai_prompts.format_source_numbers_section(linked))
    # 자소서 문항마다의 재료는 실제로 부탁할 때와 같은 함수로 모은다
    clean_msg = (message or "").strip()
    histories = {}
    covers = []
    for o in outputs:
        chat = db.get_chat("target:%s:%s" % (target_id, o["id"]))
        if o["id"] in selected:
            refs = selected[o["id"]]
            tail = record_flow.previous(chat, o, refs, {s["id"]: available[s["id"]]["updated_at"] for s in refs},
                                        record_flow.target_context(tgt, o["kind"]))
        else:
            tail = request_history(chat)
        histories[o["id"]] = RequestMaterials(None).history(tail)
        chat_msg_cnt += len(histories[o["id"]])
        chat_chars += sum(len(m["text"]) for m in histories[o["id"]])
        if o.get("kind") == "cover":
            # 지원서 전체의 예상량을 재며 다른 문항의 참고 글을 열지 않는다.
            covers.append(cover_request.collect(db, {"agent": agent}, RequestMaterials(None, scope_totals=True),
                                                tgt, o, tail, clean_msg, taste=rlhf_prof))
    style_chars = max([style_chars] + [len(c.taste_block) for c in covers])  # 문항마다 그 문항에서 붙인 문장이 더해진다. 가장 긴 것을 보인다
    types_shown = [c.blueprint["instructions"].strip() for c in covers if c.blueprint and c.blueprint.get("instructions")]
    # 계획을 짤 때는 피할 것까지 붙어 더 길다. 긴 쪽을 센다
    decisions_shown = [decisions.format_decision_type_prompt(c.decision_id, qtype_hint=(c.qtypes or [""])[0]) for c in covers if c.decision_block]
    plans_shown = [c.plan_block for c in covers if c.plan_block]

    has_intel = ai_prompts._has_saved_intel(tgt.get("intel") or {})
    posting_detail = (
        f"회사명 · 직무 · 직무군 · 마감일 · 기업 분석용 공고 원문(최대 {ai_prompts.INTEL_POSTING_CHARS:,}자). "
        + ("이력서 · 포트폴리오에는 받은 기업 분석을 써요." if has_intel
           else f"받은 기업 분석이 없어 이력서 · 포트폴리오에도 공고 앞 {ai_prompts.DOCUMENT_POSTING_CHARS:,}자까지 보내요.")
    )

    posting_detail += f" 공고에 관해 물으면 원문 앞 {company_chat.POSTING_LIMIT:,}자까지 읽어요."
    if tgt.get("posting_focus"):
        posting_detail += " 확인한 지원 직무와 공통 공고, 직접 보완한 글과 이미지에서 읽어 반영한 글이 포함돼요. 이미지 파일은 보내지 않아요."

    notes_send = _research_notes_sends(tgt.get(research_notes.FIELD) or "")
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
        notes_send,
        {
            "id": "all_sources_for_intel",
            "label": "기업 분석 대화에 보내는 내 경험의 이름과 한 줄 요약(최대 24개)",
            "detail": "경험마다 종류 · 제목 · 한 줄 요약 · 꼬리표만 가요. 공고에 관해 물을 때는 경험을 넣지 않아요",
            "count": len(compact_db),
            "unit": "개",
            "chars": all_sources_chars,
        },
        {
            "id": "linked_sources_for_docs",
            "label": "서류 쓰기에 쓰는 경험(연결한 경험과 문항에 고른 경험)",
            "detail": "자소서는 문항에 고른 경험만, 나머지 서류는 그 서류에 남긴 경험만 가요",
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
            "label": "현재 서류 본문 · 자소서, 이력서, 포트폴리오, 경력기술서, 프로젝트 정리",
            "detail": "지금 작성 중인 서류와 선택한 기업 분석 포인트. 받지 않은 AI 초안을 고쳐 달라고 하면 그 초안도 가요",
            "count": len(outputs),
            "unit": "개",
            "chars": outputs_chars + sum(len(c.waiting) for c in covers),
        },
        {
            "id": "style_profile",
            "label": "내가 붙인 좋아요 · 싫어요에서 만든 문체 취향 요약",
            "detail": "통계와 내 메모, 그 문항에서 👍 👎를 붙인 내 초안 문장만 들어가고 남의 합격 글 문장은 없어요(문항마다 최대 1,100자)",
            "count": style_fb_cnt,
            "unit": "건",
            "chars": style_chars,
        },
        {
            "id": "chat_history",
            "label": "이 지원할 곳의 최근 대화",
            "detail": f"서류와 공고 질문마다 같은 자료로 이어진 대화 중 {_CHAT_RANGE}에서 내 말을 우선해요.",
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
            "count": len(types_shown),
            "unit": "개",
            "chars": sum(map(len, types_shown)),
        },
        {
            "id": "decision_type",
            "label": "자소서 문항에 고른 글의 유형(결정과 까닭)",
            "detail": "이 유형은 고른 합격 글 몇 편을 AI 가 읽고 정리한 결정과 까닭이에요. 합격 글의 문장은 없어요. 유형을 고른 문항에만 가요",
            "count": len(decisions_shown),
            "unit": "개",
            "chars": sum(map(len, decisions_shown)),
        },
        {
            "id": "cover_plan",
            "label": "자소서 문항에서 받은 계획",
            "detail": "한 줄 주장 · 근거 장면 · 회사 연결 · 뺄 것 · 물어볼 것. 계획을 받은 문항에만 가요",
            "count": len(plans_shown),
            "unit": "개",
            "chars": sum(map(len, plans_shown)),
        },
    ]

    # 프로그램이 덧붙이는 말투와 문항 안내 · 고정 지시문 · 지금 보내려는 말
    msg_chars = len(clean_msg)
    linked_docs = [x for x in (db.get_source(sid) for sid in (tgt.get("linked_source_ids") or [])) if x]
    intel_prompt = ai_prompts.build_target_intel_prompt(
        tgt, dict(tgt.get("collected") or {}, sources=collected_sources), all_sources, clean_msg, False)
    intel_notes_chars = len(ai_text._escape_prompt_text(research_notes.excerpt(tgt, research_notes.INTEL_CHARS)))
    intel_overhead = max(0, len(intel_prompt) - (posting_chars + collected_chars + all_sources_chars + msg_chars + intel_notes_chars))
    prompts = [intel_prompt, consult_prompt]
    prompts += [f(c) for c in covers for f in (cover_request.draft_prompt, cover_request.plan_prompt)]
    prompts += [ai_prompts.build_document_prompt(tgt, o, linked_docs, creds, histories[o["id"]], clean_msg) for o in outputs if o.get("kind") in ("resume", "portfolio")]
    prompts += [record_flow.build_prompt(tgt, o, selected[o["id"]], clean_msg, histories[o["id"]], sources=available)
                for o in outputs if o.get("kind") in record_flow.LABELS]
    max_actual_prompt_len = max(map(len, prompts))
    guides = [prose_guide.flow_block(edit) + (prose_guide.subtitle_rule(edit) if c.subtitle else "") + cover_prompt.answering(c.qtypes, c.appeal, c.linked, fresh=not edit, subtitle=c.subtitle)
              for c in covers for edit in (False, True)]
    max_cover_guide_chars = max(map(len, guides), default=0)
    cp_chars = max((len(ai_guides.career_pivot_block(c.career_pivot)) for c in covers), default=0)
    if cp_chars:
        sends.append({
            "id": "career_pivot",
            "label": "설정에 적은 내 직무 · 바꾸려는 직무",
            "detail": "전환할 직무와 지원 직무가 같아 자소서에 참고해요. 요청마다 뺄 수 있어요",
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
            "detail": "내 글이 아니에요. 글을 쓰는 법과 문항마다 답하는 법을 적은 안내예요",
            "count": len(covers),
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
    web_search: bool = True,
    user_research_notes: str = "",
) -> tuple:
    clean_url = (url or "").strip()
    clean_co = (company or "").strip()
    clean_role = (role or "").strip()
    clean_pt = (posting_text or "").strip()

    pt_excerpt_chars = sum(map(len, v3_ai.identity_sections(clean_pt)))
    query_chars = len(clean_co) + len(clean_role[:24])

    # 기업 분석 대화에 가는 내 소스: 프롬프트를 만드는 그 함수(ai_prompts.intel_source_briefs)가 내는 것 그대로 센다
    # (소스마다 종류 · 제목 · 한 줄 요약 · 꼬리표만. 사용자 발언 T80, 결정 Q113 A)
    all_sources = db.list_sources()          # 요청 하나에 한 번만 읽어 넘겨 쓴다
    compact_db = ai_prompts.intel_source_briefs(all_sources)
    all_sources_chars = len(json.dumps(compact_db, ensure_ascii=False, indent=1)) if compact_db else 0

    creds = [s for s in all_sources if s["kind"] == "credential"][:12]
    creds_chars = len(json.dumps(creds, ensure_ascii=False, indent=1)) if creds else 0

    rlhf_prof = style_profile.build_personal_style_profile(db)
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
            "label": "공고 원문(회사명 · 직무 AI 판독용)",
            "detail": "회사명이나 직무가 확실하지 않을 때만 최대 24,000자를 보내요. 더 길면 앞 18,000자와 뒤 6,000자를 읽어요",
            "count": 1 if (clean_url or clean_pt) else 0,
            "unit": "건",
            "chars": pt_excerpt_chars,
        },
        {
            "id": "intel_search_terms",
            "label": "기업 자료 모으기 검색어(회사 이름 · 지원 직무)",
            "detail": "DART · KIND · 공식 IR 검색에 써요(내 글은 보내지 않아요)",
            "count": 1 if web_search else 0,
            "unit": "건",
            "chars": query_chars if web_search else 0,
            "hide_when_empty": not web_search,
        },
        _research_notes_sends(user_research_notes),
        {
            "id": "all_sources_for_intel",
            "label": "이어지는 기업 분석 대화에 보내는 내 경험의 이름과 한 줄 요약(최대 24개)",
            "detail": f"분석에는 종류 · 제목 · 한 줄 요약 · 꼬리표만 가요. 공고에 관해 물을 때는 경험을 빼고 공고 앞 {company_chat.POSTING_LIMIT:,}자와 공개 자료를 읽어요. 서류에는 고른 경험과 글, 회사·직무 요약과 요건, 이어진 대화와 지금 부탁한 말을 써요.",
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
            "detail": "통계와 내 메모, 그 문항에서 👍 👎를 붙인 내 초안 문장만 들어가고 남의 합격 글 문장은 없어요(문항마다 최대 1,100자)",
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
            "count": sum(len(s.get("numbers") or []) for s in all_sources),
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
            "detail": "설정한 전환 직무와 지원 직무가 같을 때만 자소서에 참고해요. 요청마다 뺄 수 있어요",
            "count": 1 if ai_guides.career_pivot_block(db.get_settings().get("career_pivot") or None) else 0,
            "unit": "건",
            "chars": 0,
        },
        {
            "id": "cover_guides",
            "label": "프로그램이 덧붙이는 문항 맞춤 안내",
            "detail": "내 글이 아니에요. 만든 뒤 자소서를 쓸 때 글을 쓰는 법과 문항마다 답하는 법을 적은 안내예요",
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
            "chars": len(ai_text.CORE_RULES),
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
    if scope == "style_recommend":
        return {"max_extra": 0, "summary": "추천을 요청할 때 최대 한 번 불러요.", "details": []}
    if scope == "source":
        return {
            "max_extra": 1,
            "summary": "응답이 시작되기 전에 연결이 끊기면 뒤에서 최대 1번 다시 불러요.",
            "details": [
                "스트리밍 응답 시작 전 연결이 끊기면 새 세션으로 최대 1번 다시 불러요.",
            ],
        }
    details = [
        "한 편을 고르면 새 자소서가 그 글의 짜임과 크게 다르거나 저장한 글 또는 직전 AI 초안과 본문이 같을 때 같은 자료와 구성 안내로 1번 더 써요. 참고 원문은 다시 보내지 않아요. 분량 조정은 최대 2번 해요.",
        "참고 글을 쓰지 않는 자소서는 문장 다듬기, 공고에서 금지한 표현 수정, 분량 조정에 각각 1번씩 더 불러요. 고른 경험이 있는 새 초안이면 첫 번째와 분량을 줄일 때, 맞춰 볼 자료(고른 경험 · 켜 둔 이력 · 기업 자료 · 받은 계획 · 설정에 적은 두 직무 · 지금 글 · 내가 한 말)도 같은 곳으로 다시 가요. 공고의 말을 고칠 때는 초안과 공고의 그 문장만 가요.",
        "계획 짜기는 누를 때마다 AI를 1번 불러요.",
        "두 방식으로 써서 견주기는 누를 때마다 AI를 2번 불러요(결정·계획 방식 1번 + 지금 방식 1번).",
        "응답이 시작되기 전에 연결이 끊기면 새 세션으로 최대 1번 다시 불러요.",
    ]
    if scope == "new_target":
        details.insert(0, "공고에서 회사명이나 직무가 확실하지 않으면 AI로 1번 읽어 확인해요.")
    return {
        "max_extra": 4,
        "summary": "자소서 초안은 구성 맞추기나 문장 교열과 분량 조정으로 최대 3번 더 부를 수 있어요. 계획 짜기는 누를 때마다 1번, 견주기는 2번 불러요. 연결이 끊기면 1번 다시 불러요.",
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
    *,
    ai_choice: dict = None,
) -> str:
    """보내는 종류 · 보낼 곳 · 모델 · 세기 · 명령 · 바깥 사이트를 묶어 지문을 만든다(글 내용의 길이는 넣지 않는다)."""
    signed = {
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
    }
    if ai_choice is not None:
        # 실행 명령이 같아도 이번 선택으로 받은 승인과 설정을 따른 승인은 구분한다.
        signed["ai_choice"] = ai_choice
    raw = json.dumps(signed, ensure_ascii=False, sort_keys=True)
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()


def covers(approved: dict, wanted: dict) -> bool:
    """사람이 본 승인 창(approved)이 이어지는 작업(wanted)의 보낼 곳과 바깥 사이트를 모두 보였는지."""
    return (all(approved[key] == wanted[key] for key in ("browser", "destination"))
            and all(site in approved["external_sites"] for site in wanted["external_sites"]))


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

    def approve(self, scope: str, scope_id: str, digest: str, title: str = "", agent_id: str = "",
                *, destination: dict = None) -> dict:
        key = self.key_for(scope, scope_id)
        rec = {
            "scope": scope,
            "scope_id": "new" if scope == "new_target" else scope_id,
            "digest": digest,
            "title": title,
            "agent_id": agent_id,
            "approved_at": v3_db.now_iso(),
        }
        if destination and destination.get("uses_ai") and destination.get("ai_choice"):
            # 요청별로 고른 경우에만 승인 당시의 표시 이름을 남긴다. 명령과 요청 본문은 저장하지 않는다.
            for name in ("model_label", "effort_label"):
                if destination.get(name):
                    rec[name] = destination[name]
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
            origin = self._items.pop("new_target", None) or {}
            for name in ("model_label", "effort_label"):
                if name in origin:
                    rec[name] = origin[name]
            self._items[self.key_for("target", new_target_id)] = rec
        return dict(rec)

    def revoke(self, scope: str, scope_id: str = "") -> bool:
        key = self.key_for(scope, scope_id)
        with self._lock:
            return self._items.pop(key, None) is not None

    def list_approved(self) -> list:
        with self._lock:
            return [
                {k: v[k] for k in ("scope", "scope_id", "title", "agent_id", "approved_at",
                                   "model_label", "effort_label") if k in v}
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
    """입력 전달과 보낼 분량 계산은 제외 항목과 자료 종류가 정해진 뒤 한 번에 한다."""
    import cover_revision
    return cover_revision.history_for_request(dialogue.recent(chat), chat)


def source_chat_card(source, *, privacy=None):
    """작성 중인 카드의 내용만. 첨부 문서의 이름과 발췌문은 개별 선택을 통과할 때 한 번만 붙인다."""
    card = {k: source[k] for k in ("id", "kind", "title", "org", "period", "blocks", "tags", "numbers")
            if k in source}
    # 숫자 근거 메모와 파일·가져온 경로는 문장을 고치는 데 불필요하다.
    card["numbers"] = [{k: row[k] for k in ("value", "meaning", "checked", "public") if k in row}
                       for row in source.get("numbers") or [] if isinstance(row, dict)]
    if privacy:
        for key in ("title", "org", "period"):
            if key in card:
                card[key] = privacy.without(card[key])
        card["blocks"] = {key: privacy.without(value) for key, value in (card.get("blocks") or {}).items()}
        card["tags"] = [kept for tag in card.get("tags") or [] if (kept := privacy.without(tag))]
        card["numbers"] = [dict(row, **({"meaning": privacy.without(row["meaning"])} if "meaning" in row else {}))
                           for row in card["numbers"] if not private_material.status(row)]
    return card


def source_context(source, attachments):
    files = sorted((a.get("id") or "", a.get("name") or "", a.get("text") or "") for a in attachments)
    return dialogue.token("source", source["id"], files, source_chat_card(source)["numbers"])


def compare_request_bodies(body):
    common = dict(body, compare_mode=False, ab_mode=False, plan_mode=False, style_type_id="", write_new=True)
    return common, dict(common, decision_type_id="", cover_plan={})


class RequestMaterials:
    """한 요청의 재료를 기록하면서 제외한다. ID는 이미 고른 재료에만 적용한다."""

    def __init__(self, excluded, *, scope_totals=False):
        self.scope_totals = scope_totals
        self.reference_answer = ""  # 이번 요청·복제 검사에만 사용한다. 응답이나 저장할 자료에 싣지 않는다.
        self.reference_question = ""  # 선택한 한 편의 비식별 문항. 승인에는 글자 수와 판만 보인다.
        self.reference_binding = None
        self.excluded = {x for x in excluded if isinstance(x, str)} if isinstance(excluded, list) else set()
        self.items = []
        self.notes = []
        self.privacy = None
        self.inactive_pins = []
        self.context_token = ""
        self.current_message = ""
        self.key_counts = {}
        self.source_titles = {}
        self.cover_ctx = None  # 이 재료로 만든 자소서 부탁(cover_request.collect). 받은 답을 다듬을 때 같은 것을 쓴다
        self.split_source = None  # 줄 번호를 붙여 보낸 카드(card_split). 답이 오는 사이 원문을 고쳐도 번호는 보낸 글의 것이다

    def stable_key(self, prefix, identity):
        """ID 없는 예전 자료에도 순서와 무관한 열쇠를 붙인다."""
        fingerprint = hashlib.sha256(json.dumps(identity, ensure_ascii=False, sort_keys=True).encode("utf-8")).hexdigest()
        base = prefix + ":" + fingerprint
        count = self.key_counts.get(base, 0) + 1
        self.key_counts[base] = count
        # 내용까지 같은 중복 항목은 React 목록에서도 서로 다른 열쇠를 가진다.
        return base if count == 1 else "%s:%d" % (base, count)

    def take(self, key, label, value, *, optional=True, chars=None, empty=None, withheld=()):
        if not value:
            return value
        if withheld:
            reason = "공개할 수 없는 원수치" if "restricted" in withheld else "아직 확인하지 않은 수치"
            self.note(f"‘{label}’에 {reason}가 있어 이번에 보내지 않아요.")
            return empty
        if chars is None:
            chars = len(ai_text._escape_prompt_json(value))
        excluded = optional and key in self.excluded
        self.items.append({"id": key, "label": label, "chars": chars,
                           "can_exclude": optional, "excluded": excluded})
        return empty if excluded else value

    def applied_exclusions(self):
        return {item["id"] for item in self.items if item["excluded"]}

    def cards(self, prefix, cards, label_prefix="경험", *, compact=False, note=None):
        """note 는 카드를 글로 적는 함수(자소서). 없으면 JSON 으로 나가는 길이를 센다."""
        kept = []
        for card in cards:
            material = ai_prompts.intel_source_briefs([card])[0] if compact else card
            held = self.privacy.find(material, source_id=card["id"]) if self.privacy else ()
            label = label_prefix if held else label_prefix + " · " + (card.get("title") or "이름 없는 경험")
            if self.take(prefix + ":" + card["id"], label, material,
                         chars=len(note(card)) if note else None, withheld=held):
                self.source_titles[card["id"]] = card.get("title") or "이름 없는 경험"
                kept.append(card)
        return kept

    def history(self, history, *, stamp="", legacy=False, interview=False, matched=None):
        """자료 경계를 먼저 확인하고 제외한 메시지를 뺀 뒤 남은 분량을 나눈다."""
        self.context_token = stamp
        same = dialogue.matching(history, stamp, legacy=legacy) if matched is None else matched
        if any(m.get("older_omitted") for m in history):
            self.note(f"최근 메시지 {dialogue.MESSAGE_COUNT}개와 직접 고정한 내 말만 참고해요. 더 오래된 내용은 필요한 부분만 다시 적어 주세요.")
        if len(same) < len(history):
            self.note("다른 자료로 나눈 대화는 이번에 보내지 않아요.")
            visible = {m.get("id") for m in same}
            self.inactive_pins = [{"id": m["id"], "label": ("공개 범위 확인이 필요한 내 말" if self.privacy and
                                   self.privacy.find(m["text"], related=True) else m["text"][:45])} for m in history
                                  if m.get("pinned") and m.get("id") and m["id"] not in visible]
        rows = []
        user_messages = {}
        consultations = set()
        self.consultations = []
        for m in dialogue.without_retries(same, self.current_message):
            original = {"role": m["role"], "text": m["text"]}
            key = ("history:" + str(m["id"]) if m.get("id") else
                   self.stable_key("history", dict(original, at=m.get("at"))))
            held = self.privacy.find(m["text"], related=True) if self.privacy else ()
            if held:
                self.take(key, "이전 대화", original, withheld=held)
                if m.get("pinned") and m.get("id"):
                    self.inactive_pins.append({"id": m["id"], "label": "공개 범위 확인이 필요한 내 말"})
                continue
            if m["role"] == "user" and m.get("id"):
                user_messages[key] = {"message_id": m["id"], "pinned": bool(m.get("pinned"))}
                if m.get("consultation") and m.get("context_token") == stamp and not m.get("pinned"):
                    consultations.add(key)
            rows.append((key, original))
        packed = iter(dialogue.pack([m for key, m in rows if key not in self.excluded], interview=interview))
        kept = []
        for key, original in rows:
            text = original["text"]
            user = original["role"] == "user"
            material = original if key in self.excluded else dict(original, text=next(packed))
            if self.take(key, ("내 말" if user else "AI 답변") + " · " + text[:45], material):
                kept.append(material)
                if key in consultations and material["text"] == text:
                    self.consultations.append(text)
                if material["text"] != text:
                    self.items[-1].update(original_chars=len(text), included_chars=len(material["text"]), excerpt=material["text"])
                    if user:
                        self.note("긴 대화는 내 말의 일부만 보내요. 목록에서 발췌한 부분을 확인할 수 있어요.")
            if key in user_messages:
                self.items[-1].update(user_messages[key])
        self.kept_words = dialogue.kept_words(kept, self.current_message)
        return kept

    def note(self, message):
        if message not in self.notes:
            self.notes.append(message)

    def shortened(self, original, included, label):
        if self.items and original > included and not self.items[-1]["excluded"]:
            self.items[-1].update(original_chars=original, included_chars=included)
            self.note(f"{label} {original:,}자 중 앞 {included:,}자만 보내요.")

    def finish(self, prompt):
        # 각 JSON 객체·텍스트의 길이를 직접 세고, 남은 구획 표지와 지시를 안내에 포함한다.
        count = sum(i["chars"] for i in self.items if not i["excluded"])
        self.take("program_instructions", "프로그램이 덧붙이는 안내와 형식", True,
                  optional=False, chars=max(0, len(prompt) - count))
        result = {"request_items": self.items, "request_total_chars": len(prompt)}
        if self.notes:
            result["request_notes"] = self.notes
        if self.inactive_pins:
            result["inactive_pins"] = self.inactive_pins
        if len(prompt) > dialogue.PROMPT_CHARS:
            result["too_long"] = True
            result["prompt_limit"] = dialogue.PROMPT_CHARS
        return result

    def fixed_section(self, prompt, key, label, tag):
        start = prompt.find("<" + tag + ">\n")
        if start >= 0:
            start += len(tag) + 3
            end = prompt.find("\n</" + tag + ">", start)
            if end >= 0:
                self.take(key, label, True, optional=False, chars=end - start)

    def posting(self, target, limit, as_text=False):
        original = target.get("posting_text") or ""
        text = dialogue.prefix(original, limit)
        if original and not text:
            self.note("공고 앞부분이 한 숫자로 길게 이어져 공고를 읽지 못했어요.")
            return dict(target, posting_text="")
        chars = len(ai_text._escape_prompt_text(text.strip())) if as_text else len(ai_text._escape_prompt_json(text)) - 2
        if text:
            if not self.take("posting_text", "공고 원문", text, chars=chars):
                return dict(target, posting_text="")
            self.shortened(len(original), len(text), "공고")
        # 자소서는 공고 전체로 블라인드 금지 항목과 자료 변경 여부를 확인한다. 외부로 가는 글만 같은 범위로 자른다.
        return target


def style_recommend_scope_id(company: str) -> str:
    return lexicon.company_key(company).casefold() or "home"


def style_recommend_sends(chars: int, *, target=False, notes_chars=0) -> list:
    detail = "회사명 · 직무 · 직무군 · 문항 · 글자 수 한도와 추천에 쓰는 안내가 함께 가요."
    if target:
        detail += " 해당 지원의 신입·경력 구분과 저장한 회사 요약, 포지셔닝, 공략 제목, 직무 핵심도 함께 가요."
    sends = [{
        "id": "style_recommend_structure",
        "label": "후보 스타일의 구조 요약(전개 단계 · 문장 리듬 · 연도)",
        "detail": detail, "count": 1 if chars else 0, "unit": "건", "chars": chars - notes_chars,
    }]
    if notes_chars:
        sends.append({"id": research_notes.FIELD, "label": research_notes.LABEL, "detail": "메모의 앞부분을 보내요.",
                      "count": 1, "unit": "건", "chars": notes_chars})
    return sends


def doc_style_recommend_sends(total_chars, *, target=False, notes_chars=0, kind="resume"):
    name = "포트폴리오" if kind == "portfolio" else "이력서"
    detail = "지원 회사명 · 직무 · 직무군 · 신입 또는 경력 구분이 함께 가요. 참고 문서 원문은 보내지 않아요."
    if target:
        detail += " 저장한 회사 요약, 포지셔닝, 공략 제목, 직무 핵심도 함께 가요."
    sends = [{
        "id": "doc_style_recommend_structure", "label": f"후보 {name}의 구조 요약과 기본 정보",
        "detail": detail, "count": 1 if total_chars else 0, "unit": "건", "chars": total_chars - notes_chars,
    }]
    if notes_chars:
        sends.append({"id": research_notes.FIELD, "label": research_notes.LABEL, "detail": "메모의 앞부분을 보내요.",
                      "count": 1, "unit": "건", "chars": notes_chars})
    return sends


def _posting_preview(approvals, url):
    """공고 확인은 AI·기업조사와 분리한다. 같은 호스트라도 다른 공고면 다시 묻는다."""
    import exp_fetch
    try:
        url = exp_fetch.check_url(url, resolve=None)
        parsed = urllib.parse.urlsplit(url)
        if parsed.username is not None or parsed.password is not None or not parsed.hostname:
            raise ValueError
        host = parsed.hostname
    except (ValueError, exp_fetch.exp.ExpError) as exc:
        raise ValueError("공개된 공고의 http 또는 https 주소를 확인해 주세요.") from exc
    browser = research_browser.status()["browser"]
    sid = hashlib.sha256(url.encode("utf-8")).hexdigest()
    scope = "posting_read"
    blocked = ["추가한 글과 첨부 이미지", "내 경험과 서류", "AI 전송"]
    sites = [{"name": "입력한 채용 공고", "host": host, "what_sent": "채용 공고 주소만 요청해요."}]
    if browser in ("Chrome", "Edge"):
        sites.append({"name": "브라우저 도구 준비", "host": "files.pythonhosted.org",
                      "what_sent": "처음에 필요한 도구만 받아요. 공고 주소와 개인 자료는 보내지 않아요."})
    signature = compute_digest(scope, sid, "browser", browser, ["posting_url"], blocked,
                               [s["host"] for s in sites])
    return {
        "scope": scope, "scope_id": sid, "title": "공고 읽기 · " + host,
        "approved": bool(approvals and approvals.is_approved(scope, sid, signature)), "digest": signature,
        "destination": {"agent_id": "browser", "agent_name": browser or "브라우저",
                        "installed": bool(browser), "uses_ai": False, "command": "", "how": "공개 공고 읽기"},
        "browser": browser, "external_sites": sites, "not_sent": blocked,
        "sends": [{"id": "posting_url", "label": "공고 주소", "detail": url,
                   "chars": len(url), "unit": "개", "count": 1}], "total_chars": len(url),
        "extra_calls": {"max_extra": 0, "summary": "이 단계에서는 AI를 호출하지 않아요.", "details": []},
        "can": "공고의 직무와 업무를 확인하고 내용을 보완할 수 있어요.",
        "once_note": "이 주소와 브라우저에 대한 승인은 스튜디오를 다시 시작하거나 설정에서 취소할 때까지 유지돼요.",
        "approve_payload": {"scope": scope, "scope_id": sid, "url": url, "digest": signature},
    }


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
    user_research_notes: str = "",
    *,
    ai_choice: dict = None,
) -> dict:
    """승인 창에 보일 모든 정보와 지문, 현재 승인 여부를 돌려준다."""
    if scope not in SCOPES:
        raise ValueError("승인 작업 종류가 올바르지 않아요.")
    if scope == "posting_read":
        return _posting_preview(approvals, url)

    settings = db.get_settings()
    has_dart_key = bool(str(settings.get("dart_api_key") or "").strip())
    dest = _agent_destination(db, agent_override=agent, scope=scope, ai_choice=ai_choice)
    browser = research_browser.status()["browser"] if scope in ("target", "new_target") else ""
    web_search = browser == "Aside" and (scope == "target" or bool(collect_intel))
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
    elif scope == "style_recommend":
        company = company if isinstance(company, str) else ""
        clean_scope_id = style_recommend_scope_id(clean_scope_id or company)
        title = "합격 스타일 추천"
        if company.strip():
            title += " · " + company.strip()
        total_chars = len(message)
        sends = style_recommend_sends(total_chars)
    elif scope == "target":
        if not clean_scope_id:
            raise ValueError("지원할 곳 번호가 필요해요.")
        title, sends, total_chars = _measure_target_sends(db, clean_scope_id, message=message, agent=dest["agent_id"])
    else:
        title, sends, total_chars = _measure_new_target_sends(
            db,
            url=url,
            company=company,
            role=role,
            posting_text=posting_text,
            web_search=web_search,
            user_research_notes=research_notes.validate(user_research_notes),
        )

    not_sent = list(NOT_SENT[scope])
    sites = _external_sites(scope, has_dart_key=has_dart_key, url=url, collect_intel=bool(collect_intel), web_search=web_search)
    send_kinds = [item["id"] for item in sends]
    if scope in ("target", "new_target"):
        send_kinds.append("selected_answer_for_new_draft")
    host_keys = [s["host_key"] for s in sites]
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
    research = bool(web_search and dest.get("installed"))
    ai_web_fallback = bool(
        scope in ("target", "new_target")
        and (scope == "target" or bool(collect_intel))
        and not web_search
        and dest.get("installed")
    )
    if research:
        send_kinds.append("public_followups_v1")
    elif ai_web_fallback:
        send_kinds.append("public_ai_web_research_v1")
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
        ai_choice=dest.get("ai_choice"),
    )
    approved = approvals.is_approved(scope, clean_scope_id, digest) if approvals is not None else False

    approve_payload = {
        "scope": scope,
        "scope_id": clean_scope_id,
        "digest": digest,
    }
    if ai_choice is not None:
        approve_payload["agent"] = dest["agent_id"]
        approve_payload["ai_choice"] = dict(dest["ai_choice"])
    elif agent and dest["agent_id"] != v3_ai_preflight.resolve_selected_agent(settings)[0]:
        approve_payload["agent"] = dest["agent_id"]
    if scope == "new_target":
        approve_payload["url"] = (url or "").strip()
        approve_payload["collect_intel"] = bool(collect_intel)
    elif scope == "style_recommend" and company.strip():
        approve_payload["company"] = company

    research_note = ""
    if research:
        research_note = (
            "공식 홈페이지에서 제품·고객 사례·채용 등 직무 관련 메뉴를 먼저 찾아 공개 원문을 총 5곳까지 읽어요. "
            "추가 조사에만 AI를 1회 불러요. 회사명·직무, 공고 앞 2,400자까지와 공개 검색 결과 제목·요약 10건까지로 "
            "더 찾을 주제를 고릅니다. 개인 기록과 로그인 정보는 이 요청에 넣지 않아요. 기본 검색 5회에 최대 2회 추가해요."
        )
    elif ai_web_fallback:
        research_note = (
            "Aside가 설치되어 있지 않아 연결한 AI의 웹 검색 도구로 공개 기업 자료를 대신 찾아요. "
            "회사명·직무와 공고 앞 2,400자만 보내며, 내 경험·이력·자소서·인증키·로컬 파일은 전혀 보내지 않아요(파일·명령 도구 끔)."
        )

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
        "research_note": research_note,
        "external_sites": [
            {"name": s["name"], "host": s["host"], "what_sent": s["what_sent"]}
            for s in sites
        ],
        "can": CAN_DESC,
        "once_note": ONCE_NOTE,
        "approve_payload": approve_payload,
    }
