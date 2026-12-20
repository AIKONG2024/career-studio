#!/usr/bin/env python3
"""2.4만 건 합격 자소서 통계·전문가 지적 + 검증된 120건 레퍼런스·실전 분석을
AI 에이전트가 바로 집행할 수 있는 역할별 비법서(Playbook)와 상황별 X→O 예시로 압축·라우팅한다.

v3 공용 함수: load_for_cover(기본 allow_write=False — 읽기 전용 엔진에서 파일 쓰기 없음).
앞 판(v2) 호환 함수: sync_references, list_references, resolve_reference_asset, list_playbooks, load_for_resume/portfolio/interview/recommend.

지키는 것:
- 남의 합격 자소서 원문 문장을 한 줄도 옮겨 적지 않는다(통계, 구조 골격, 익명 X→O 예시, 평가 기준만 담는다).
- 생성 결과와 동기화된 로컬 레퍼런스는 모두 분석/(gitignore 대상) 아래에만 둔다.
"""
import json
import os
import pathlib
import shutil
import sys

ROOT = pathlib.Path(__file__).resolve().parents[2]
STATS_PATH = ROOT / "분석" / "통계.json"
FRAMES_PATH = ROOT / "방법" / "양식" / "조립틀.json"
OUT_DIR = ROOT / "분석" / "비법서"
REF_DIR = ROOT / "분석" / "레퍼런스"

# 선택적 로컬 레퍼런스 원본 경로(환경 변수 JASO_PLAYBOOK_REF_DIR 로 직접 지정할 때만 동기화)
REF_SOURCE_ENV = "JASO_PLAYBOOK_REF_DIR"
GALLERY_FILENAME = "갤러리_이력서_포트폴리오_캡처.html"


def ref_source_dir(env=None):
    """환경 변수 JASO_PLAYBOOK_REF_DIR 에 지정된 레퍼런스 원본 폴더. 없으면 None."""
    env_map = os.environ if env is None else env
    raw = (env_map.get(REF_SOURCE_ENV) or "").strip()
    if not raw:
        return None
    p = pathlib.Path(os.path.expanduser(raw)).resolve()
    return p if p.is_dir() else None

CORE_FILES = [
    ("_01_자소서_공통_비법서.md", "자소서 공통 · 문체 · 소제목"),
    ("_02_자소서_상황별_예시.md", "자소서 상황별 X→O 예시"),
    ("_03_이력서_경력기술서_가이드.md", "이력서 · 경력기술서 가이드"),
    ("_04_포트폴리오_가이드.md", "포트폴리오 (AI · 제조 · 대회)"),
    ("_05_경험_인터뷰_가이드.md", "경험 인터뷰 질문 가이드"),
]

# 이전 판 파일명(재생성 시 정리)
LEGACY_FILES = ("_공통_평가자와_문맥.md", "_포트폴리오_이력서_가이드.md")


def _fmt_pct(v) -> str:
    if v is None:
        return "-"
    try:
        return "%.1f%%" % float(v)
    except (TypeError, ValueError):
        return "-"


def _fmt_num(v) -> str:
    if v is None:
        return "-"
    try:
        f = float(v)
        return "%d" % int(round(f)) if abs(f - round(f)) < 0.05 else "%.1f" % f
    except (TypeError, ValueError):
        return "-"


def _safe_name(name: str) -> str:
    return name.replace("/", "_").replace(" ", "_")


def _top_list(rows, key="word", val="per_100", limit=5) -> str:
    out = []
    for r in (rows or [])[:limit]:
        if isinstance(r, dict) and r.get(key):
            v = r.get(val)
            out.append("%s(%s)" % (r[key], _fmt_num(v)) if v is not None else str(r[key]))
    return ", ".join(out) if out else "-"


def _flow_summary(flow) -> list:
    lines = []
    labels = {1: "도입(1/5)", 2: "전개 앞(2/5)", 3: "핵심 본론(3/5)", 4: "성과·정리(4/5)", 5: "마무리(5/5)"}
    for part in flow or []:
        if not isinstance(part, dict):
            continue
        p = part.get("part")
        endings = part.get("ending_pct") or {}
        top_end = sorted(endings.items(), key=lambda x: -float(x[1] or 0))[:2]
        end_txt = ", ".join("%s %s" % (k, _fmt_pct(v)) for k, v in top_end)
        num_pct = _fmt_pct(part.get("number_sentence_pct"))
        lines.append("- %s: 주된 끝맺음(%s), 숫자 포함 문장 %s" % (labels.get(p, "구간 %s" % p), end_txt or "-", num_pct))
    return lines


# ---------------------------------------------------------------- 1. 자소서 공통 비법서

def build_common_playbook(stats: dict) -> str:
    groups = stats.get("groups") or {}
    whole = (groups.get("전체") or {}).get("전체") or {}
    model = (groups.get("모범 집합") or {}).get("모범 집합") or {}
    advice = stats.get("advice") or {}
    adv_types = advice.get("types") or {}

    critiques = []
    for name, info in adv_types.items():
        if not isinstance(info, dict) or name == "기타":
            continue
        good = info.get("좋은점") or info.get("good") or 0
        bad = info.get("아쉬운점") or info.get("bad") or 0
        total = good + bad
        if total > 0:
            critiques.append((bad / total * 100.0, bad, good, name))
    critiques.sort(key=lambda x: (-x[0], -x[1]))

    w_whole, p_whole = whole.get("writing") or {}, whole.get("polish") or {}
    w_model, p_model = model.get("writing") or {}, model.get("polish") or {}
    lines = [
        "# 자소서 공통 비법서 (평가자 기준 · 문체 · 소제목 · AI티 방지)",
        "",
        "## 1. 서류 평가자가 먼저 보는 4가지",
        "- 첫 문장(또는 소제목)이 곧 문항의 직접 답이어야 한다. 회사 찬양·속담·성장과정으로 시작하지 않는다.",
        "- **선택과 집중**: 문항 하나당 직무와 가장 맞닿은 대표 경험 **1개**를 중심에 둔다(경험 3개 이상 나열 금지).",
        "- 결과 숫자 크기보다 **내가 직접 정한 기준·판단 이유·구체 행동**을 본다. 전후 수치나 제3자 검증을 붙이되 측정 조건을 함께 적는다.",
        "- 즉시 감점 요인: 다른 회사 이름 혼입, 글자 수 미달/초과, 문항 간 동일 에피소드·문장 반복, 과장·근거 없는 수치.",
        "",
        "## 2. 합격 글 데이터 기준 (전체 %s건 / 제조·기술 모범 집합 %s건)" % (
            _fmt_num(whole.get("records")), _fmt_num(model.get("records"))),
        "- 적정 문장 길이: 중앙값 %s~%s자 (기술직은 60~80자 복문으로 `행동 2~3개 + 결과 1개`를 담되 95자 초과 만연체는 끊는다)." % (
            _fmt_num((p_whole.get("sent_len") or {}).get("p50")),
            _fmt_num((p_model.get("sent_len") or {}).get("p50"))),
        "- 숫자 밀도(TMI 절제): 500~650자 문항은 핵심 숫자 **1~3개** 안팎, 괄호·기관명·과제코드 나열을 줄이고 **주도(직접 제안)·이어짐(후속 확장)·남은 자산(팀이 계속 쓰는 도구)**을 강조한다.",
        "- 참고 비율: 숫자 포함 문장 전체 %s / 모범 %s · 소제목 전체 %s / 모범 %s." % (
            _fmt_pct(w_whole.get("number_sentence_pct")), _fmt_pct(w_model.get("number_sentence_pct")),
            _fmt_pct(w_whole.get("subtitle_pct")), _fmt_pct(w_model.get("subtitle_pct"))),
        "",
        "## 3. 실제 한국인 합격자 문체와 AI 카피 냄새 방지 규칙 (2023~2026 9,074건 기준)",
        "- **목표는 'AI 카피 문체'가 아니라 '실제 한국인 합격자가 직접 쓴 자연스러운 글'**: 사용자의 생생한 표현·현장 묘사·솔직한 시행착오(\"처음엔 헷갈렸다\", \"직접 확인해 보니\")를 추상 한자어로 세탁하지 않는다.",
        "- **평범한 한국어 적극 허용**: `~를 통해`(69.5%), `또한/특히/하지만/이후`(73.7%), `~을 바탕으로`(33.4%), `~할 수 있었습니다`(29.5%), `~게 되었습니다`(28.1%), `~배웠/체감했습니다`(34.2%), `~고 싶습니다`(20.9%), `기여하겠습니다`(14.5%), `~되겠습니다`(11.9%)는 실제 합격자 최빈 표현이므로 억지로 지우지 않는다.",
        "- **0%대 AI 카피 지문 즉시 차단**: 칼럼형 격언 첫 문장(`~하는 순간 ~됩니다`), `앞당기겠습니다`, `정착시키겠습니다`, `안착시키겠습니다`, `책임지겠습니다`, `지키겠습니다`, `선도하겠습니다`, `온전히`, `~라고 보았습니다`, `이/두 지점`, `먼저 막는`, `~의 무게`, `문제는 A가 아니라 B`, `단순히 ~이 아니라`, `핵심은 ~입니다`, 관념 한자어(`구조적·선제적·체화·마찰·패러다임·내재화·유기적·본질적`) 금지.",
        "- **형식·부호 정리**: `귀사` 대신 실제 회사명을 쓰고, 본문 가운뎃점(`·`)·파이프(`|`)·화살표(`→`)·마크다운 별표(`**`)는 한글 조사와 쉼표로 풀어 쓴다.",
        "- **단일 경험 집중과 숨구멍**: 700자 이하 문항에 프로젝트 2개를 3문장씩 A/B 대칭 압축하지 말고 핵심 경험 1개를 시행착오·판단·결과·배움 순으로 차분한 55~80자(중앙 63자) 설명체로 쓴다.",
        "",
        "## 4. 소제목과 자연스러운 마무리",
        "- **소제목(선택)**: 실제 2023~2026 합격작의 49.4%는 소제목이 없다. 소제목은 기본 생략하고, 넣을 때도 카피 문구 대신 15~22자의 담백한 사실 요약으로 쓴다.",
        "- **자연스러운 마무리**: 지원동기·입사 후 계획은 `~기여하고 싶습니다`, `~기여하겠습니다`, `~되겠습니다`, `~성장하겠습니다`로, 문제해결·협업·도전·실패 문항은 억지 입사 포부 없이 솔직한 배움·회고로 닫아도 자연스럽다.",
        "- **분수에 맞는 회사 연결**: 내 경험에 한 번도 나오지 않은 공고 전문용어(JD 버즈워드)를 마지막 문장에 억지로 접붙이지 않는다.",
        "",
        "## 5. 전문가 첨삭 최다 감점 요인",
    ]
    for pct, bad, good, name in critiques[:6]:
        lines.append("- **%s**: 아쉬운 점 %d건 (아쉬움 비율 %.1f%%)" % (name, bad, pct))
    if not critiques:
        lines += [
            "- **추상적 표현**: '최선을 다해', '소통으로 해결' 대신 실제 판단 기준과 구체 실행을 쓴다.",
            "- **차별성 부족**: 일반론 대신 본인만의 기술적 선택 이유와 트레이드오프를 쓴다.",
            "- **장황·중복**: 상황은 15~20%로 압축하고 행동과 판단에 45~50%를 배분한다.",
            "- **근거 부족**: 주장 바로 뒤에 측정 수치(기준 포함)나 현업·팀 피드백을 붙인다.",
        ]
    return "\n".join(lines) + "\n"


# ---------------------------------------------------------------- 2. 자소서 상황별 X→O 예시

COVER_SCENARIO_SECTIONS = {
    "short_500": """### [분량 특화] 500자 이하 단문 (2023~2026 실제: 소제목 없음 57.9%)
- **구조**: 소제목 생략 기본 → 경험·상황 바로 시작 → 처음 겪은 어려움과 직접 실행한 행동 3~4문장 → 달라진 결과와 배움 1~2문장 (총 6~8문장, 문장당 55~70자).
- **원칙**: 1개 경험만 깊게 쓰고 배경 TMI나 억지 회사 용어를 끼워 넣지 않는다.
- **익명 구조 예시 (X → O)**:
  - `X` "귀사는 글로벌 시장을 선도하는 기업으로 저도 열정적으로 배우며 기여하고 싶습니다. 여러 프로젝트에서 Python, SQL, PyTorch를 사용해 문제를 해결했습니다." *(회사 찬양 + 기술 나열)*
  - `O` "영상 판정 프로젝트를 운영할 때 조명 변화 때문에 오탐 알림이 반복되는 문제가 있었습니다. 처음에는 모델 성능이 부족하다고 생각했지만, 오류 화면을 시간대별로 다시 확인해 보니 낮과 밤의 밝기 기준이 하나로 묶여 있었습니다. 그래서 시간대별 기준표와 간단한 확인 단계를 새로 만들어 적용했고, 이후 주간 오탐 확인 시간이 절반 이하로 줄어들었습니다. 문제를 만났을 때 기술부터 바꾸기보다 현장 데이터 조건을 먼저 확인해야 한다는 점을 배운 경험이었습니다." *(1경험 집중 → 처음의 오해 → 직접 확인·실행 → 담백한 배움 종결)*""",

    "standard_700": """### [분량 특화] 600~850자 표준 심층형 (2023~2026 실제: 3~4문단 10문장, 중앙 63자)
- **구조**: 소제목 기본 생략 → 상황·계기 1~2문장 → 처음 겪은 오해·시행착오 2~3문장 → 직접 실행한 행동과 조율 3~4문장 → 결과와 솔직한 배움·연결 2문장.
- **원칙**: 700자에 프로젝트 2개를 3문장씩 A/B 대칭 압축하지 말고 **핵심 경험 1개**에 집중해 숨구멍을 남긴다.
- **익명 구조 예시 (X → O)**:
  - `X` (프로젝트 2개를 3문장씩 압축 + "이후 성능을 95%로 올렸고 이를 바탕으로 완전자율 공정을 앞당기겠습니다.") *(과밀 압축 + AI 카피 종결)*
  - `O` (배경·문제 2문장 → "처음에는 모델 추론 속도가 문제라고 생각했지만, 로그를 단계별로 확인해 보니 전처리 대기 구간에서 시간이 밀리고 있었습니다." → 실행·조율 3문장 → "일일 5,000건 기준 처리 시간을 20분에서 8분으로 줄일 수 있었고, 운영팀도 같은 절차를 이어서 사용하게 되었습니다." → 담백한 배움·기여 1~2문장)""",

    "long_1000": """### [분량 특화] 900자 이상 장문 (2023~2026 실제: 4~5문단 15문장, 중앙 66자)
- **구조**: 4~5개 문단 (한 문단 220~280자, 310자 초과 벽문단 금지). 소제목은 선택.
- **원칙**: 1개 경험을 시행착오·대안 비교·협업 조율까지 깊게 쓰거나, 2개 경험을 각각 400자 이상 호흡을 확보해 자연스럽게 연결한다.
- **익명 구조 예시 (X → O)**:
  - `X` 1,200자를 한 덩어리 문단으로 시간순 나열(입학 → 교육 → 프로젝트 3개 요약).
  - `O` 상황과 첫 시도 → 시행착오와 원인 확인 → 실행과 주변 조율 → 결과와 직무 연결의 4문단으로 호흡을 나누어 차분하게 서술.""",

    "career_transition": """### [경력 · 직무전환 특화] 이종 경력 연결
- **원칙**: 이전 직장을 깎아내리거나 도피하지 않고, **이전 일에서 직접 부딪히며 새 직무에 관심을 갖게 된 솔직한 계기**와 **공통된 일하는 습관(원인 추적, 운영 안정화, 현장 중심 해결)**을 자연스럽게 연결한다.
- **익명 구조 예시 (X → O)**:
  - `X` "기존 앱 개발만으로는 AI 시대에 한계를 느껴 교육을 들었고, 새로운 분야에 도전하고 싶어 지원했습니다." *(이전 경력 비하 + 단절)*
  - `O` "서비스 운영 업무를 맡아 반복 오류를 로그로 추적하고 수정하던 경험이, 이후 데이터 처리와 모델 운영을 공부하고 실습하는 데 큰 밑바탕이 되었습니다. 현장에서 오래 쓰이는 시스템은 처음 만드는 것만큼 예외 상황을 꾸준히 확인하고 관리하는 일이 중요하다고 느꼈습니다. 앱 운영에서 익힌 문제 추적 습관과 프로젝트에서 다룬 데이터 정리 경험을 바탕으로, 대한정밀의 현장 데이터 운영 업무에 기여하고 싶습니다." *(자연스러운 관심 확장 + 평범한 합격자 문체)*""",

    "ai_usage": """### [문항 특화] AI 활용 · 자동화 문항
- **구조**: 실제 업무·학업에서 겪은 구체적 목적 → 본인의 AI 활용 방식과 **직접 확인·검증한 과정** → 확인 가능한 결과·변화 → 배움과 직무 적용.
- **주의**: 억지로 과장된 숫자를 만들지 말고, 어디까지 도구에 맡기고 어디서 사람이 직접 오류를 걸러냈는지를 솔직하게 적는다.
- **익명 구조 예시 (X → O)**:
  - `X` "ChatGPT를 활용해 코드 작성 속도를 300% 높이고 보고서도 빠르게 작성했습니다." *(근거 없는 수치 + 누구나 쓰는 활용)*
  - `O` "반복 전처리 코드와 테스트 초안은 생성형 AI의 도움을 받아 빠르게 만들되, 현장 예외 조건과 경계값은 제가 직접 기준표를 만들어 하나씩 대조했습니다. 그 과정에서 빠지기 쉬운 결측 구간 3가지를 배포 전에 찾아낼 수 있었고, 팀원들도 같은 확인표를 함께 사용하게 되었습니다." """,
}


def build_cover_scenarios_playbook() -> str:
    lines = [
        "# 자소서 상황별 구조 · 익명 X→O 예시 가이드 (에이전트 동적 참고용)",
        "",
        "이 문서는 합격 사례와 실전 분석에서 추출한 **상황별 구조 골격과 익명 X→O 예시**입니다.",
        "에이전트는 편집 중인 문항의 글자 수·유형·공고 성격에 맞는 구간을 자동으로 골라 적용합니다.",
        "",
    ]
    for sec in COVER_SCENARIO_SECTIONS.values():
        lines.append(sec.strip())
        lines.append("")
    return "\n".join(lines).strip() + "\n"


# ---------------------------------------------------------------- 3. 이력서 · 경력기술서 가이드

def build_resume_playbook() -> str:
    return "\n".join([
        "# 이력서 · 경력기술서 작성 가이드 (에이전트 참고용)",
        "",
        "## 1. 지원 공고 맞춤 6단계 작성 흐름",
        "1. **공고 반복 역량 추출**: 공고의 담당업무·자격요건·우대사항에서 반복되는 핵심 키워드를 먼저 뽑아, 경력기술서 불릿 순서를 JD 키워드 순으로 정렬한다.",
        "2. **이종 경력 3축 재배치**: 앱/서비스 개발·데이터 처리·AI 모델 운영·교육/대회 이력을 단순 나열하지 말고 `서비스 안정화 · 데이터 파이프라인 · AI 모델 운영/제조 적용` 축으로 묶어 일관된 전문성을 보여 준다.",
        "3. **한 줄 헤드라인 + 3~5줄 요약**: 첫눈에 직무·도메인·일하는 방식이 드러나게 쓴다(예: `현장 운영 안정화에서 출발해 데이터·AI 파이프라인을 끝까지 운영하는 엔지니어`).",
        "4. **팀 몫과 내 몫 분리**: 팀 전체 결과와 내가 직접 설계·구현한 범위를 반드시 구분해 적는다(단체 수상·프로젝트는 본인 역할 괄호 표기).",
        "5. **덜 알려진 회사 1줄 소개**: 대기업 평가자가 모를 수 있는 이전 회사는 옆에 업종·주요 제품·규모/고객을 1줄로 짧게 붙여 맥락을 살린다.",
        "6. **선택과 삭제**: 직무 무관 활동은 과감히 덜어내고, 수상란과 활동란의 중복 기재를 피한다. 짧은 경력은 숨기거나 부풀리지 않고 사실대로 1줄 핵심 책임만 적는다.",
        "",
        "## 2. 제출 형식별 문체 분리 (매우 중요)",
        "- **PDF 첨부용 이력서·경력기술서**: ATS·실무자 스캔에 강한 **1단 텍스트 레이아웃** 기준. `문제 → 원인·판단 → 조치 → 결과(수치 + 측정 조건)` 흐름의 개조식 불릿(1 불릿 = 1 성과, 1~2줄 압축).",
        "- **채용 사이트 입력칸용 경력기술서**: 대기업 지원서 텍스트 칸은 `[회사 / 부서·직무 / 기간]` 아래 회사당 **3~5문장 문장형**(`~에서는`, `특히`, `그 결과`)이 자연스럽다. 가운뎃점(`·`)·파이프(`|`)·과제코드/발주처 나열(TMI 밀도 과다)을 피한다.",
        "",
        "## 3. 익명 X → O 불릿 · 요약 예시",
        "- **헤드라인**",
        "  - `X` \"끊임없이 배우고 성장하는 열정적인 AI 개발자입니다.\"",
        "  - `O` \"서비스 운영 안정화 경험을 바탕으로 데이터 수집부터 AI 모델 운영까지 끝까지 책임지는 엔지니어\"",
        "- **경력 불릿 (PDF용)**",
        "  - `X` \"Python과 OpenCV를 이용해 영상 인식 모델을 개발하고 성능을 개선함\"",
        "  - `O` \"조명 편차로 오탐이 잦던 CCTV 판정 파이프라인에 구간별 정상 기준표와 후처리 필터를 도입해(Python/OpenCV, 단독 설계·구현) 주간 오탐 확인 건수를 42% 감소 (2025.03~06 현장 4개 채널 기준)\"",
        "- **담당업무 1줄 요약 (지원서 칸용)**",
        "  - `X` \"AI 모델 개발 및 유지보수, 데이터 전처리, 리포트 작성 등\"",
        "  - `O` \"제조·현장 영상 AI 모델의 수집·전처리·추론 운영 파이프라인 설계 및 배치 자동화 담당\"",
        "",
        "## 4. 섹션별 체크",
        "- **기술 스택**: 공고 요구 스택을 맨 앞에 두고 레이어별(`AI/ML`, `Data/Pipeline`, `Backend/App`, `Infra/Ops`) 3~4그룹으로 정리. 써 본 적만 있는 도구는 나열하지 않는다.",
        "- **자격·어학**: 직무 연관 → 어학 → 기타 순, 정식 명칭과 취득일/유효 여부 확인.",
    ]) + "\n"


# ---------------------------------------------------------------- 4. 포트폴리오 가이드

PORTFOLIO_KIND_MODULES = {
    "ops": """### [프로젝트 유형 특화] 실무 운영 · 파이프라인형
- **핵심 스토리**: 설계 → 배포 → 운영 중 터진 문제 → 안정화·자동화(범위를 어디까지 책임졌는지 명시).
- **강조할 지표**: 처리 시간(리드타임), 오류/오탐률, 수작업 절감 시간, 장애 복구 속도, 운영 지속성(지금도 팀이 쓰는 도구).
- **보안/NDA**: 고객사명·내부 IP·원본 스크린샷·매출 원문은 일반화/마스킹하고, 아키텍처 블록과 상대 개선폭(%)으로 표현한다.""",

    "manufacturing_ai": """### [프로젝트 유형 특화] 제조 · 비전 · AI 모델링형
- **핵심 스토리**: 현장에서 틀렸을 때의 비용(미탐 vs 오탐 손해) → 데이터 불균형·환경 제약 → 단순 기준선(Baseline) → 모델/전처리 실험과 안 된 시도 → 현장 적용 한계와 다음 단계.
- **강조할 점**: 정확도 하나만 적지 말고, **왜 그 지표(F1, Recall, AUROC, 추론 속도 등)를 골랐는지**와 현장 의사결정 환산 효과를 적는다.""",

    "competition": """### [프로젝트 유형 특화] 경진대회 · 캐글/데이콘형
- **구성 규칙**: 대회가 여러 개면 **전체 요약 표 1장**(대회명 · 문제 유형 · 순위/점수 · 핵심 접근 1줄)으로 묶고, 대표 **1~2개만** `관찰 → 가설 → 검증·결정` 구조로 깊게 푼다.
- **신뢰도 포인트**: Public/Private 점수 차이, 데이터 누수 방지 CV 설계, 재현성 한계와 단일 모델 대비 앙상블 트레이드오프를 정직하게 적는다.""",

    "education": """### [프로젝트 유형 특화] 부트캠프 · 교육 · 팀 프로젝트형
- **구성 규칙**: `요약 표 → 전체 아키텍처 도식 → 시연/결과 화면` 순으로 정리하고, 프로젝트마다 `왜 만들었나 / 내 역할(팀 몫과 분리) / 기술적 강조점` 3칸을 고정한다.
- **주의**: 팀 전체 기능 목록을 나열하지 말고, **내가 직접 짠 모듈·데이터·실험 결과**에 슬라이드 면적의 70% 이상을 쓴다.""",
}


def build_portfolio_playbook() -> str:
    return "\n".join([
        "# 개발 · AI · 제조 포트폴리오 작성 가이드 (에이전트 참고용)",
        "",
        "## 1. AI · 데이터 · 제조 프로젝트 8단계 공통 골격",
        "대표 프로젝트(2~3장)를 짤 때 아래 8요소가 빠지지 않게 녹인다(슬라이드에는 결론만 압축하고, 긴 시행착오 과정은 발표 메모 `note`에 담아 면접용으로 분리).",
        "1. **문제와 틀렸을 때의 손해**: 누가 어떤 의사결정을 위해 쓰고, 오탐·미탐·지연 시 현장에 어떤 비용이 생기는가.",
        "2. **데이터와 제약**: 데이터 규모, 불균형·결측·조명/센서 제약, 보안/NDA 조건.",
        "3. **단순 기준선(Baseline)과 검증**: 처음 세운 단순 기준과 데이터 분할·교차검증(CV) 방식.",
        "4. **안 된 시도와 이유**: 처음 시도했다가 실패하거나 기대에 못 미친 접근과 그 원인(실무자가 가장 신뢰하는 구간).",
        "5. **업무 환산 결과 + 측정 조건**: 핵심 성과 지표 + **왜 그 지표를 골랐는지** + **기간·데이터·환경 측정 조건** (숫자가 없으면 지어내지 말고 산출물·변화로 기술).",
        "6. **한계와 다음 단계**: 현재 구조의 솔직한 한계(재현성·일반화·운영 제약)와 후속 개선 계획.",
        "7. **팀 몫 vs 내 몫 구분**: 팀원·오픈소스가 맡은 부분과 **내가 직접 설계·구현·결정한 범위**를 선명히 분리.",
        "8. **재현 · 시연**: 아키텍처 도식, 실제 결과 화면/그래프 캡처(업로드된 증빙 경로만 사용).",
        "",
        "## 2. 16:9 슬라이드 황금 구성 (총 10~14장 · 섹션 4~6개)",
        "- **1장 표지**: 직무 + 도메인 + 일하는 방식이 담긴 **한 줄 정체성** + 대표 태그 (의미 없는 장식·풀블리드 사진 히어로 금지).",
        "- **2장 프로필 & 핵심 역량**: 경력 요약 3줄(무엇을 운영·구축했나 / 어떤 지표가 얼마나 / 담당 범위) + 3개 역량 기둥 + 레이어별 스택.",
        "- **대표 프로젝트 3~4개 × 2~3장** (모든 프로젝트가 **같은 필드·같은 순서**를 반복):",
        "  - `project_overview`: 왜 만들었나(문제·손해) / 내 역할(내 몫 %) / 핵심 성과 카드 2~4개(큰 숫자 + 바로 아래 작은 측정 조건).",
        "  - `project_arch`: 파이프라인 아키텍처 + 기술적 트레이드오프(선택 / 비교 대안 / 선택 이유) + 안 된 시도와 원인.",
        "  - `project_results`: Before vs After 수치·증빙 이미지 + 트러블슈팅 카드 + 한계와 다음 단계 + 지원 직무 연결.",
        "- **마지막 장 마무리**: 지원 회사·직무에서 바로 기여할 영역 3줄 요약.",
        "",
        "## 3. 슬라이드 문장 압축 공식 (3분 스캔 통과 규칙)",
        "- **성과 카드 공식**: `큰 숫자(또는 Before→After)` + `2~4자 키워드` + `\"{방법}으로 {결과}\" 1줄` + `작은 글씨 측정 조건`.",
        "- **트러블슈팅 카드 공식**: `문제(증상 → 영향)` / `근본 원인` / `해결 조치` / `교훈·남은 자산`.",
        "- **깔끔함 5원칙**: 첫 화면 1줄 정체성 · 프로젝트 동일 필드 반복 · 큰 숫자 옆 작은 측정 조건 · 슬라이드당 불릿 3~5개(40~65자, 긴 문단 금지) · 강조색 1개 최소 장식.",
        "",
        "## 4. 익명 X → O 슬라이드 작성 예시",
        "- **슬라이드 헤드라인**",
        "  - `X` \"프로젝트 1: 비전 AI 모델 개발\"",
        "  - `O` \"조명 편차 환경의 오탐 42%를 줄인 실시간 CCTV 판정 파이프라인\"",
        "- **KPI 성과 카드**",
        "  - `X` `정확도 96%` *(기준·비교 대상 없음)*",
        "  - `O` `오탐률 14.2% → 8.2% (-42%)` / 측정 조건: `2025.03~06 현장 4채널 · 1.2만 프레임 기준`",
        "- **불릿**",
        "  - `X` \"다양한 모델을 실험해서 성능을 높였고 팀원들과 협업하여 대시보드까지 완성했습니다.\"",
        "  - `O` \"[내 몫] 데이터 정제·기준선 구축·추론 파이프라인 단독 구현(기여 70%) · 대시보드 프론트는 팀원 담당\"",
        "  - `O` \"[안 된 시도] 대형 모델 교체는 추론 지연(320ms)으로 기각 → 경량 모델 + 시간대별 임계값 보정으로 68ms 유지\"",
        "",
        "## 5. 프로젝트 유형별 핵심 포인트",
    ] + [sec.strip() + "\n" for sec in PORTFOLIO_KIND_MODULES.values()])


# ---------------------------------------------------------------- 5. 경험 인터뷰 질문 가이드

def build_interview_playbook() -> str:
    return "\n".join([
        "# 경험 · 프로젝트 인터뷰 코치 가이드 (에이전트 참고용)",
        "",
        "## 1. 인터뷰 코치의 목표",
        "사용자가 편하게 말한 기억에서 **자소서·이력서·16:9 포트폴리오를 한 번에 통과시키는 6가지 핵심 재료**를 자연스럽게 끌어낸다.",
        "한 번에 질문을 5개씩 쏟아내지 말고, 현재 카드에서 가장 비어 있는 **1~2개만 골라 부드럽게 꼬리 질문**한다.",
        "",
        "## 2. 합격작을 가르는 6가지 필수 채굴 항목 (빈 칸 우선순위로 질문)",
        "1. **성과 숫자의 측정 조건 (`metrics[].note`)**: 숫자가 나오면 반드시 \"그 수치는 어떤 데이터 규모·기간·테스트 환경에서 잰 건가요?\"를 확인한다. 숫자가 없으면 지어내지 말고 현업 피드백·업무 변화·남은 산출물을 묻는다.",
        "2. **팀 몫 vs 내 몫 (`my_share`)**: \"팀 전체 작업 중에서 직접 설계·구현·결정한 범위는 어디까지인가요?\"를 명확히 분리한다.",
        "3. **단순 기준선과 비교 대안 (`tradeoffs`)**: \"처음 가장 단순하게 풀었을 때(Baseline)와 비교하면 어땠고, 다른 대안 대신 이 방법을 고르신 결정적 이유는 무엇인가요?\"",
        "4. **안 된 시도와 원인 (`failed_attempts`)**: \"처음 시도했다가 잘 안 됐거나 예상과 달랐던 방법, 그때 찾은 근본 원인은 무엇이었나요?\"",
        "5. **한계와 다음 단계 (`limitations`)**: \"지금도 아쉬운 구조적 한계나, 시간이 더 있다면 다음 단계로 고치고 싶은 부분은 무엇인가요?\"",
        "6. **주도성과 남은 자산**: \"누가 시킨 것 말고 직접 문제를 발견해 제안한 지점이나, 끝난 뒤에도 팀/현장이 계속 쓰는 도구가 남았나요?\"",
        "",
        "## 3. 정리할 때의 압축 분리 원칙",
        "- `tagline`과 `highlights`는 **결론 1줄 압축**(`{방법}으로 {결과} + (측정 조건)`)으로 쓰고, 세부 시행착오 과정은 `failed_attempts`, `tradeoffs`, 에피소드의 `obstacle`/`why`에 나눠 담아 슬라이드와 자소서·면접 양쪽에서 바로 꺼내 쓰게 만든다.",
        "- 사소한 환경 설정·단순 PoC TMI나 임시방편처럼 읽히는 표현은 핵심 성과로 올리지 말고, 본질적 문제 해결과 재사용 가능한 기준 설계 중심으로 정리한다.",
        "- 사용자가 '모른다·기억 안 난다'고 한 숫자는 절대 추정해서 채우지 말고, `verified: false`로 남기거나 정성 결과로 표현한다.",
    ]) + "\n"


# ---------------------------------------------------------------- 6. 문항 유형별 비법서 + X→O 미니 예시

TYPE_XO_EXAMPLES = {
    "지원동기": (
        "X: \"귀사의 뛰어난 기술력과 비전에 감명받아 함께 성장하고 싶어 지원했습니다.\"\n"
        "O: \"[직무 정의 1문장] → [이전 경험에서 같은 유형 문제를 푼 근거] → [귀사의 구체 사업·과제와 연결] → [기여할 역할]\""
    ),
    "직무역량": (
        "X: \"Python, SQL, PyTorch 등 다양한 기술을 공부했고 여러 프로젝트 경험이 있습니다.\"\n"
        "O: \"'이 직무에 가장 필요한 역량은 ○○' 선언 → 대표 경험 1개(문제·판단·구현·측정 기준 포함 수치) → 직무 즉시 활용\""
    ),
    "직무 강점·기여": (
        "X: \"저의 강점은 성실함과 빠른 학습 능력으로 어떤 업무든 빠르게 적응하겠습니다.\"\n"
        "O: \"직무에 바로 쓰이는 구체 강점 1개(예: 현장 기준 설계·파이프라인 안정화) → 대표 검증 경험 1개(행동·측정 조건 포함 수치) → 지원 조직 기여 영역\""
    ),
    "주요 프로젝트": (
        "X: \"팀 프로젝트에서 AI 모델을 개발했고 정확도 95%를 달성하며 많은 것을 배웠습니다.\"\n"
        "O: \"현장 문제·손해 1문장 → 내 몫(담당 범위) 명시 → 단순 기준선 대비 대안 비교·안 된 시도 돌파 → 측정 조건 포함 결과 + 남은 자산\""
    ),
    "문제해결": (
        "X: \"오류가 발생해 열심히 디버깅한 결과 문제를 해결하고 성취감을 얻었습니다.\"\n"
        "O: \"증상과 현장 손해 1문장 → '저는 원인이 A가 아니라 B에 있다고 판단해' → 대안 비교·해결 조치 → 전후 수치(기준 포함) + 재발 방지 자산\""
    ),
    "협업·갈등": (
        "X: \"팀원과 의견 충돌이 있었지만 서로 배려하고 소통하여 원만히 해결했습니다.\"\n"
        "O: \"역할·목표 충돌 지점 명시 → 감정 대신 데이터·기준표로 설득한 본인 행동 → 합의 결과(제3자 피드백/지표) → 입사 후 협업 기준\""
    ),
    "도전·목표": (
        "X: \"높은 목표에 도전하며 포기하지 않고 끝까지 노력해 목표를 달성했습니다.\"\n"
        "O: \"기존 방식의 한계와 본인이 세운 구체 목표 → 실행 중 맞닥뜨린 제약과 기술적 돌파 판단 → 검증된 변화와 이후 기준 확장\""
    ),
    "실패·약점": (
        "X: \"어려운 목표에 실패했지만 교훈을 얻었습니다 / 단점은 지나치게 꼼꼼하다는 점입니다.\"\n"
        "O: \"구체 실패·한계 지점 솔직히 인정 → 근본 원인 분석과 수정된 기준/체크리스트 습관 → 이후 실제 개선으로 이어진 검증 사례\""
    ),
    "입사 후 계획": (
        "X: \"입사 후 성실히 배워 업계를 선도하는 최고의 전문가가 되겠습니다.\"\n"
        "O: \"단기(현장 기준·운영 파이프라인 파악 및 기존 경험 즉시 적용) → 중기(구체 영역 고도화·표준화) → 소제목 핵심어 회수 마무리\""
    ),
    "성장·가치관": (
        "X: \"어린 시절부터 성실함을 강조하신 부모님 밑에서 자라며 책임감을 길렀습니다.\"\n"
        "O: \"지금 일하는 기준(가치관) 1문장 선언 → 그 기준을 지키려 직접 실행한 최근 경험 1개(행동·결과) → 지원 회사·직무 방향과의 일치\""
    ),
    "산업 이슈": (
        "X: \"최근 AI와 디지털 전환이 산업 전반에서 매우 중요해지고 있다고 생각합니다.\"\n"
        "O: \"해당 산업·회사의 구체 현장 이슈 1개 특정 → 본인 관점과 기술적 판단 근거 → 관련 경험 연결 → 지원 직무에서 풀고 싶은 과제\""
    ),
}


def build_type_playbook(qtype: str, type_stat: dict, frame: dict, type_note: str) -> str:
    w = type_stat.get("writing") or {}
    c = type_stat.get("context") or {}
    p = type_stat.get("polish") or {}
    chars = w.get("chars") or {}
    sents = w.get("sentences_per_question") or {}
    paras = w.get("paragraphs") or {}
    heads = c.get("heads") or []
    conns = c.get("connectors") or []
    frames_end = type_stat.get("frames") or {}

    lines = [
        "# 문항 유형 비법서: %s" % qtype,
        "",
        "## 1. 이 문항의 핵심 목적과 작성 요령",
        "- 적용 틀: **%s** (%s)" % (frame.get("name", "경험형"), frame.get("label", "")),
    ]
    if type_note:
        lines.append("- 실전 핵심 요령: %s" % type_note)
    if frame.get("basis"):
        lines.append("- 구조 기준: %s" % frame["basis"])

    xo = TYPE_XO_EXAMPLES.get(qtype)
    if xo:
        lines += ["", "## 2. 익명 구조 X → O 비교"] + ["- " + ln for ln in xo.splitlines()]

    lines += ["", "## 3. 권장 전개 순서와 분량 배분"]
    for sl in frame.get("slots") or []:
        sh = sl.get("share") or [0, 0]
        lines.append("- **%s** (%s, 비중 %d~%d%%, %s): %s" % (
            sl.get("label", sl.get("key")),
            sl.get("strength", "권장"),
            sh[0], sh[1],
            sl.get("amount", ""),
            sl.get("do", ""),
        ))

    if type_stat:
        lines += [
            "",
            "## 4. 합격 자소서 데이터 패턴 (표본 %s건 / %s개 답변)" % (
                _fmt_num(type_stat.get("records")), _fmt_num(type_stat.get("questions"))),
            "- 글자 수 분포: 25%%=%s자 / 중앙값=%s자 / 75%%=%s자 (문단 중앙값 %s개, 문장 중앙값 %s개, 문장 길이 중앙값 %s자)" % (
                _fmt_num(chars.get("p25")), _fmt_num(chars.get("p50")), _fmt_num(chars.get("p75")),
                _fmt_num(paras.get("p50")), _fmt_num(sents.get("p50")), _fmt_num((p.get("sent_len") or {}).get("p50")),
            ),
            "- 소제목 비율: %s | 숫자 포함 문장 비율: %s | 첫머리 잇는 말 비율: %s | '저는' 비율: %s" % (
                _fmt_pct(w.get("subtitle_pct")),
                _fmt_pct(w.get("number_sentence_pct")),
                _fmt_pct(c.get("head_pct")),
                _fmt_pct(p.get("first_person_pct")),
            ),
        ]
        if isinstance(heads, list) and heads:
            lines.append("- 자주 쓰이는 문장 첫머리 전환어(100문장당): %s" % _top_list(heads, key="word", val="per_100", limit=6))
        elif isinstance(heads, dict) and heads:
            top_h = sorted(heads.items(), key=lambda x: -float(x[1] or 0))[:6]
            lines.append("- 자주 쓰이는 문장 첫머리 전환어: %s" % ", ".join("%s(%s)" % (k, _fmt_num(v)) for k, v in top_h))
        if isinstance(conns, list) and conns:
            lines.append("- 문장 안 연결 표현(100문장당): %s" % _top_list(conns, key="word", val="per_100", limit=6))
        elif isinstance(conns, dict) and conns:
            top_c = sorted(conns.items(), key=lambda x: -float(x[1] or 0))[:6]
            lines.append("- 문장 안 연결 표현: %s" % ", ".join("%s(%s)" % (k, _fmt_num(v)) for k, v in top_c))
        first_ends = ((frames_end.get("first") or {}).get("end2")) if isinstance(frames_end.get("first"), dict) else None
        last_ends = ((frames_end.get("last") or {}).get("end2")) if isinstance(frames_end.get("last"), dict) else None
        if first_ends:
            lines.append("- 첫 문장 흔한 끝맺음: %s" % _top_list(first_ends, key="word", val="per_100", limit=4))
        if last_ends:
            lines.append("- 마지막 문장 흔한 끝맺음: %s" % _top_list(last_ends, key="word", val="per_100", limit=4))
        flow_lines = _flow_summary(type_stat.get("flow"))
        if flow_lines:
            lines += ["", "## 5. 글의 앞에서 뒤로 가는 시제·수치 흐름"] + flow_lines

    return "\n".join(lines) + "\n"


# ---------------------------------------------------------------- 로컬 레퍼런스 동기화 (분석/레퍼런스/)

def sync_references(root=ROOT, source=None) -> dict:
    """지정된 로컬 레퍼런스 폴더(source 또는 JASO_PLAYBOOK_REF_DIR)를 분석/레퍼런스/ 로 동기화한다."""
    root = pathlib.Path(root)
    dst_dir = root / "분석" / "레퍼런스"
    src_dir = pathlib.Path(source) if source else ref_source_dir()
    copied = []
    if not src_dir or not src_dir.is_dir():
        return {"synced": False, "dir": str(dst_dir), "copied": [], "gallery": (dst_dir / GALLERY_FILENAME).is_file()}
    dst_dir.mkdir(parents=True, exist_ok=True)
    candidates = sorted(src_dir.glob("*.md"))
    gal = src_dir / GALLERY_FILENAME
    if gal.is_file():
        candidates.append(gal)
    for sp in candidates:
        dp = dst_dir / sp.name
        if not dp.is_file() or sp.stat().st_mtime > dp.stat().st_mtime or sp.stat().st_size != dp.stat().st_size:
            shutil.copy2(str(sp), str(dp))
            copied.append(sp.name)
    return {"synced": True, "dir": str(dst_dir), "copied": copied, "gallery": (dst_dir / GALLERY_FILENAME).is_file()}


def list_references(root=ROOT) -> dict:
    """스튜디오 UI에서 열람할 로컬 전용 레퍼런스 문서와 캡처 갤러리 정보를 돌려준다."""
    root = pathlib.Path(root)
    ref_dir = root / "분석" / "레퍼런스"
    src_dir = ref_source_dir()
    if not ref_dir.is_dir() and src_dir is not None:
        sync_references(root, source=src_dir)
    docs = []
    if ref_dir.is_dir():
        for p in sorted(ref_dir.glob("*.md")):
            txt = p.read_text(encoding="utf-8", errors="replace")
            title = txt.splitlines()[0].lstrip("# ").strip() if txt else p.stem
            docs.append({
                "name": p.stem,
                "file": p.name,
                "title": title,
                "chars": len(txt),
                "content": txt,
            })
    has_gallery = (ref_dir / GALLERY_FILENAME).is_file()
    return {
        "has_gallery": has_gallery,
        "gallery_url": ("/api/studio/references/gallery/" + GALLERY_FILENAME) if has_gallery else None,
        "docs": docs,
    }


def resolve_reference_asset(filename: str, root=ROOT) -> pathlib.Path:
    if not filename or "/" in filename or "\\" in filename or filename.startswith("."):
        raise ValueError("잘못된 레퍼런스 파일명입니다.")
    base = (pathlib.Path(root) / "분석" / "레퍼런스").resolve()
    target = (base / filename).resolve()
    target.relative_to(base)
    if not target.is_file():
        raise FileNotFoundError("레퍼런스 파일이 없습니다.")
    return target


# ---------------------------------------------------------------- 전체 생성 & 상황별 동적 로더

def build_all(root=ROOT) -> dict:
    root = pathlib.Path(root)
    stats_path = root / "분석" / "통계.json"
    frames_path = root / "방법" / "양식" / "조립틀.json"
    out_dir = root / "분석" / "비법서"
    out_dir.mkdir(parents=True, exist_ok=True)

    # 이전 판 파일 정리
    for old_name in LEGACY_FILES:
        old_p = out_dir / old_name
        if old_p.is_file():
            try:
                old_p.unlink()
            except OSError:
                pass

    stats = json.loads(stats_path.read_text(encoding="utf-8")) if stats_path.is_file() else {}
    frames_doc = json.loads(frames_path.read_text(encoding="utf-8")) if frames_path.is_file() else {}
    frames = frames_doc.get("frames") or []
    type_notes = {r["type"]: r["note"] for r in frames_doc.get("type_notes") or [] if isinstance(r, dict) and r.get("type")}

    frame_by_type = {}
    default_frame = frames[0] if frames else {"name": "경험형", "label": "", "slots": []}
    for fr in frames:
        for t in fr.get("types") or []:
            frame_by_type[t] = fr

    created = []
    core_builders = [
        ("_01_자소서_공통_비법서.md", build_common_playbook(stats)),
        ("_02_자소서_상황별_예시.md", build_cover_scenarios_playbook()),
        ("_03_이력서_경력기술서_가이드.md", build_resume_playbook()),
        ("_04_포트폴리오_가이드.md", build_portfolio_playbook()),
        ("_05_경험_인터뷰_가이드.md", build_interview_playbook()),
    ]
    for fname, body in core_builders:
        p = out_dir / fname
        p.write_text(body, encoding="utf-8")
        created.append(fname)

    type_groups = (stats.get("groups") or {}).get("문항 유형") or {}
    all_types = list(dict.fromkeys(list(type_groups.keys()) + list(frame_by_type.keys())))
    for qtype in all_types:
        fr = frame_by_type.get(qtype, default_frame)
        tstat = type_groups.get(qtype) or {}
        content = build_type_playbook(qtype, tstat, fr, type_notes.get(qtype, ""))
        p = out_dir / ("%s.md" % _safe_name(qtype))
        p.write_text(content, encoding="utf-8")
        created.append(p.name)

    ref_sync = sync_references(root)
    return {"dir": str(out_dir), "count": len(created), "files": created, "references": ref_sync}


def _ensure_built(root=ROOT) -> pathlib.Path:
    out_dir = pathlib.Path(root) / "분석" / "비법서"
    if not (out_dir / "_01_자소서_공통_비법서.md").is_file() or not (out_dir / "_05_경험_인터뷰_가이드.md").is_file():
        build_all(root)
    return out_dir


def _infer_project_kinds(selected_projects: list) -> list:
    kinds = []
    for item in selected_projects or []:
        pdoc = item.get("project") if isinstance(item, dict) else {}
        ext = item.get("portfolio_ext") if isinstance(item, dict) else {}
        explicit = (ext or {}).get("project_kind") or ""
        if explicit in PORTFOLIO_KIND_MODULES:
            if explicit not in kinds:
                kinds.append(explicit)
            continue
        blob = " ".join([
            str((pdoc or {}).get("title") or ""),
            str((pdoc or {}).get("org") or ""),
            str((pdoc or {}).get("role") or ""),
            " ".join((pdoc or {}).get("tools") or []),
            str((ext or {}).get("problem") or ""),
            str((ext or {}).get("architecture") or ""),
        ]).lower()
        inferred = None
        if any(k in blob for k in ("데이콘", "dacon", "kaggle", "캐글", "대회", "챌린지", "challenge", "수상", "해커톤")):
            inferred = "competition"
        elif any(k in blob for k in ("제조", "공정", "설비", "비전", "cctv", "불량", "이상탐지", "스마트팩토리", "센서", "yolo", "opencv", "예지")):
            inferred = "manufacturing_ai"
        elif any(k in blob for k in ("운영", "파이프라인", "서비스", "배포", "앱", "ios", "서버", "배치", "자동화")):
            inferred = "ops"
        elif any(k in blob for k in ("부트캠프", "교육", "hint", "아카데미", "수료", "팀 프로젝트")):
            inferred = "education"
        if inferred and inferred not in kinds:
            kinds.append(inferred)
    return kinds[:2] or ["ops", "manufacturing_ai"]


def _load_cover_in_memory(root, qtypes=None, limit=None, company: str = "", posting_title: str = "", question: str = "") -> str:
    """엔진 폴더에 아무것도 쓰지 않고 메모리에서 자소서 폴백 비법서를 조립한다(읽기 전용 · 설치본 · 묶음 안전)."""
    root = pathlib.Path(root)
    stats_path = root / "분석" / "통계.json"
    frames_path = root / "방법" / "양식" / "조립틀.json"
    try:
        stats = json.loads(stats_path.read_text(encoding="utf-8")) if stats_path.is_file() else {}
    except (OSError, ValueError):
        stats = {}
    try:
        frames_doc = json.loads(frames_path.read_text(encoding="utf-8")) if frames_path.is_file() else {}
    except (OSError, ValueError):
        frames_doc = {}
    frames = frames_doc.get("frames") or []
    type_notes = {r["type"]: r["note"] for r in frames_doc.get("type_notes") or [] if isinstance(r, dict) and r.get("type")}
    frame_by_type = {}
    default_frame = frames[0] if frames else {"name": "경험형", "label": "", "slots": []}
    for fr in frames:
        for t in fr.get("types") or []:
            frame_by_type[t] = fr
    type_groups = (stats.get("groups") or {}).get("문항 유형") or {}

    parts = [build_common_playbook(stats).strip()]
    try:
        lim = int(limit) if limit else 0
    except (TypeError, ValueError):
        lim = 0
    scenario_picks = []
    if lim and lim <= 550:
        scenario_picks.append(COVER_SCENARIO_SECTIONS["short_500"])
    elif lim and lim >= 900:
        scenario_picks.append(COVER_SCENARIO_SECTIONS["long_1000"])
    else:
        scenario_picks.append(COVER_SCENARIO_SECTIONS["standard_700"])
    ctx_blob = ("%s %s %s %s" % (company, posting_title, question, " ".join(qtypes or []))).lower()
    if any(k in ctx_blob for k in ("지원동기", "경력", "전환", "직무", "제조", "dx", "dt", "ax", "스마트팩토리", "포부", "적합")):
        scenario_picks.append(COVER_SCENARIO_SECTIONS["career_transition"])
    if any(k in ctx_blob for k in ("ai", "인공지능", "생성형", "자동화", "llm", "gpt", "클로드", "모델")):
        if any(k in (question or "").lower() for k in ("ai", "인공지능", "생성형", "자동화", "활용", "도구")):
            scenario_picks.append(COVER_SCENARIO_SECTIONS["ai_usage"])
    if scenario_picks:
        parts.append("## 이 문항 상황에 꼭 맞는 X→O 작성 예시\n\n" + "\n\n".join(scenario_picks))
    for qt in (qtypes or [])[:2]:
        fr = frame_by_type.get(qt, default_frame)
        tstat = type_groups.get(qt) or {}
        parts.append(build_type_playbook(qt, tstat, fr, type_notes.get(qt, "")).strip())
    return "\n\n---\n\n".join(p for p in parts if p)


def load_for_cover(qtypes=None, limit=None, company: str = "", posting_title: str = "", question: str = "", root=ROOT, allow_write: bool = False) -> str:
    """자소서 코파일럿용 동적 비법서 로더.
    공통 비법서 + 글자 수 구간 특화 + 경력·전환/AI활용 상황 특화 + 문항 유형별 비법서를 자동 조합한다.
    기본(allow_write=False)이거나 엔진 폴더가 읽기 전용이면 분석/비법서/ 를 엔진 폴더에 만들지 않고 메모리에서 조립한다.
    """
    out_dir = pathlib.Path(root) / "분석" / "비법서"
    if not (out_dir / "_01_자소서_공통_비법서.md").is_file() or not (out_dir / "_05_경험_인터뷰_가이드.md").is_file():
        if not allow_write:
            return _load_cover_in_memory(root, qtypes=qtypes, limit=limit, company=company, posting_title=posting_title, question=question)
        try:
            out_dir = _ensure_built(root)
        except OSError:
            return _load_cover_in_memory(root, qtypes=qtypes, limit=limit, company=company, posting_title=posting_title, question=question)
    parts = []
    common = out_dir / "_01_자소서_공통_비법서.md"
    if common.is_file():
        parts.append(common.read_text(encoding="utf-8").strip())

    # 1) 글자 수 구간별 자동 선택
    try:
        lim = int(limit) if limit else 0
    except (TypeError, ValueError):
        lim = 0
    scenario_picks = []
    if lim and lim <= 550:
        scenario_picks.append(COVER_SCENARIO_SECTIONS["short_500"])
    elif lim and lim >= 900:
        scenario_picks.append(COVER_SCENARIO_SECTIONS["long_1000"])
    else:
        scenario_picks.append(COVER_SCENARIO_SECTIONS["standard_700"])

    # 2) 상황 신호(경력·직무전환·지원동기 / AI 활용) 자동 감지
    ctx_blob = ("%s %s %s %s" % (company, posting_title, question, " ".join(qtypes or []))).lower()
    if any(k in ctx_blob for k in ("지원동기", "경력", "전환", "직무", "제조", "dx", "dt", "ax", "스마트팩토리", "포부", "적합")):
        scenario_picks.append(COVER_SCENARIO_SECTIONS["career_transition"])
    if any(k in ctx_blob for k in ("ai", "인공지능", "생성형", "자동화", "llm", "gpt", "클로드", "모델")):
        if any(k in (question or "").lower() for k in ("ai", "인공지능", "생성형", "자동화", "활용", "도구")):
            scenario_picks.append(COVER_SCENARIO_SECTIONS["ai_usage"])

    if scenario_picks:
        parts.append("## 이번 문항에 자동 선택된 상황별 구조 · X→O 예시\n\n" + "\n\n".join(s.strip() for s in scenario_picks))

    # 3) 문항 유형별 통계·구조 비법서
    for qt in (qtypes or [])[:2]:
        p = out_dir / ("%s.md" % _safe_name(str(qt)))
        if p.is_file():
            parts.append(p.read_text(encoding="utf-8").strip())
    return "\n\n---\n\n".join(parts)


def _read_or_fallback(out_dir: pathlib.Path, filename: str, fallback_fn, root=ROOT, allow_write: bool = False) -> str:
    """읽기 전용 환경에서도 분석/비법서/ 쓰기를 강제하지 않고 메모리 폴백으로 안전하게 읽는다(L-001)."""
    p = out_dir / filename
    if p.is_file():
        try:
            return p.read_text(encoding="utf-8").strip()
        except OSError:
            pass
    if allow_write:
        try:
            built_dir = _ensure_built(root)
            bp = built_dir / filename
            if bp.is_file():
                return bp.read_text(encoding="utf-8").strip()
        except OSError:
            pass
    return str(fallback_fn() or "").strip()


def load_for_resume(app_bundle=None, root=ROOT, allow_write: bool = False) -> str:
    """이력서·경력기술서 전용 가이드 로더."""
    out_dir = pathlib.Path(root) / "분석" / "비법서"
    base = _read_or_fallback(out_dir, "_03_이력서_경력기술서_가이드.md", build_resume_playbook, root=root, allow_write=allow_write)
    extra = []
    if isinstance(app_bundle, dict):
        blob = ("%s %s %s" % (
            app_bundle.get("company") or "",
            app_bundle.get("title") or "",
            (app_bundle.get("posting_text") or "")[:1200],
        )).lower()
        if any(k in blob for k in ("현대", "삼성", "lg", "sk", "포스코", "한화", "공채", "대기업")):
            extra.append("- **대기업 지원서 주의**: PDF용 불릿과 별도로, 채용 사이트 경력기술서 칸에 바로 붙여 넣을 수 있는 3~5문장 문장형 요약도 `custom_notes`로 함께 제안하면 실용적이다.")
    return (base + ("\n\n" + "\n".join(extra) if extra else "")).strip()


def load_for_portfolio(selected_projects=None, app_bundle=None, root=ROOT, allow_write: bool = False) -> str:
    """포트폴리오 디렉터 전용 동적 가이드 로더(선택된 프로젝트 성격에 맞는 특화 모듈 우선 강조)."""
    out_dir = pathlib.Path(root) / "분석" / "비법서"
    full = _read_or_fallback(out_dir, "_04_포트폴리오_가이드.md", build_portfolio_playbook, root=root, allow_write=allow_write)
    # 본문 1~4장 + 선택 프로젝트 성격에 맞는 5장 특화 모듈만 컴팩트 조합
    core_part = full.split("## 5. 프로젝트 유형별 핵심 포인트")[0].strip()
    kinds = _infer_project_kinds(selected_projects)
    picked = [PORTFOLIO_KIND_MODULES[k].strip() for k in kinds if k in PORTFOLIO_KIND_MODULES]
    if picked:
        return core_part + "\n\n## 5. 선택한 프로젝트에 자동 적용할 유형별 규칙\n\n" + "\n\n".join(picked)
    return core_part


def load_for_interview(project_bundle=None, root=ROOT, allow_write: bool = False) -> str:
    """경험·프로젝트 인터뷰 코치 전용 가이드 로더(현재 비어 있는 핵심 칸을 자동 진단해 첨부)."""
    out_dir = pathlib.Path(root) / "분석" / "비법서"
    base = _read_or_fallback(out_dir, "_05_경험_인터뷰_가이드.md", build_interview_playbook, root=root, allow_write=allow_write)
    gaps = []
    if isinstance(project_bundle, dict):
        ext = project_bundle.get("portfolio_ext") or {}
        if not (ext.get("my_share") or "").strip():
            gaps.append("팀 몫과 구분한 내 기여 범위(my_share)")
        metrics = ext.get("metrics") or []
        if not metrics:
            gaps.append("전후 성과 수치 또는 제3자 검증 결과(metrics)")
        elif any(not (m.get("note") or "").strip() for m in metrics):
            gaps.append("이미 적힌 성과의 측정 조건·데이터/기간 기준(metrics[].note)")
        if not (ext.get("tradeoffs") or []):
            gaps.append("단순 기준선(Baseline) 대비 비교 대안과 선택 이유(tradeoffs)")
        if not (ext.get("failed_attempts") or "").strip():
            gaps.append("처음 시도했다가 안 된 접근과 근본 원인(failed_attempts)")
        if not (ext.get("limitations") or "").strip():
            gaps.append("현재 구조의 한계와 다음 단계(limitations)")
    if gaps:
        base += "\n\n## 현재 이 프로젝트 카드에서 우선 채워야 할 빈 칸\n" + "\n".join("- " + g for g in gaps[:4])
    return base


def load_for_recommend(app_bundle=None, root=ROOT) -> str:
    """지원 전략·마스터 DB 매칭 어드바이저용 컴팩트 전략 가이드."""
    return "\n".join([
        "## 지원 전략 · 경험 매칭 실전 기준",
        "- **문항별 선택과 집중**: 문항마다 직무와 가장 맞닿은 대표 경험 **1개**를 중심에 배치하고, 같은 지원서 안에서 동일 에피소드가 여러 문항에 겹치지 않게 역할을 나눈다.",
        "- **이종 경력 전이 전략**: 앱·서비스 운영 → 데이터 파이프라인 → AI 모델 운영 → 제조 현장 적용을 '책임 범위 확장'의 하나의 서사로 엮어 `resume_angle`과 `cover_angle`을 잡는다.",
        "- **포트폴리오 프로젝트 선정**: 공고 요구 역량과 가장 직접 연결되는 핵심 3~4개만 고르고, 경진대회가 여럿이면 1개 묶음으로 압축해 대표 1~2개만 깊게 다루게 제안한다.",
        "- **갭 정직 표기**: 공고 요건 중 마스터 DB에 근거가 부족한 항목은 지어내지 말고 `gaps`에 명확히 적어 인터뷰로 보강하게 안내한다.",
    ])


def list_playbooks(root=ROOT, allow_write: bool = False) -> list:
    root = pathlib.Path(root)
    out_dir = root / "분석" / "비법서"
    core_labels = {pathlib.Path(fn).stem: lbl for fn, lbl in CORE_FILES}
    core_order = {pathlib.Path(fn).stem: idx for idx, (fn, _) in enumerate(CORE_FILES)}

    if allow_write and (not (out_dir / "_01_자소서_공통_비법서.md").is_file() or not (out_dir / "_05_경험_인터뷰_가이드.md").is_file()):
        try:
            _ensure_built(root)
        except OSError:
            pass

    items = []
    if out_dir.is_dir() and any(out_dir.glob("*.md")):
        for p in sorted(out_dir.glob("*.md")):
            txt = p.read_text(encoding="utf-8")
            title = txt.splitlines()[0].lstrip("# ").strip() if txt else p.stem
            is_core = p.stem in core_labels
            items.append({
                "name": p.stem,
                "label": core_labels.get(p.stem, p.stem),
                "category": "core" if is_core else "qtype",
                "order": core_order.get(p.stem, 100),
                "file": p.name,
                "title": title,
                "chars": len(txt),
                "content": txt,
            })
    else:
        # 읽기 전용이거나 아직 생성되지 않았을 때는 메모리에서 핵심 비법서 목록을 돌려준다(L-001)
        stats_path = root / "분석" / "통계.json"
        try:
            stats = json.loads(stats_path.read_text(encoding="utf-8")) if stats_path.is_file() else {}
        except (OSError, ValueError):
            stats = {}
        core_builders = [
            ("_01_자소서_공통_비법서.md", build_common_playbook(stats)),
            ("_02_자소서_상황별_예시.md", build_cover_scenarios_playbook()),
            ("_03_이력서_경력기술서_가이드.md", build_resume_playbook()),
            ("_04_포트폴리오_가이드.md", build_portfolio_playbook()),
            ("_05_경험_인터뷰_가이드.md", build_interview_playbook()),
        ]
        for fname, txt in core_builders:
            stem = pathlib.Path(fname).stem
            title = txt.splitlines()[0].lstrip("# ").strip() if txt else stem
            items.append({
                "name": stem,
                "label": core_labels.get(stem, stem),
                "category": "core",
                "order": core_order.get(stem, 100),
                "file": fname,
                "title": title,
                "chars": len(txt),
                "content": txt,
            })
    items.sort(key=lambda x: (x["order"], x["label"]))
    for it in items:
        it.pop("order", None)
    return items


if __name__ == "__main__":
    res = build_all(ROOT)
    print("비법서 생성 완료: %d개 (%s)" % (res["count"], res["dir"]))
    for name in res["files"]:
        print(" -", name)
    ref = res.get("references") or {}
    print("로컬 레퍼런스 동기화: %s (갤러리=%s, 복사=%d)" % (ref.get("synced"), ref.get("gallery"), len(ref.get("copied") or [])))
