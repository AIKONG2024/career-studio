#!/usr/bin/env python3
"""커리어 스튜디오 v3 합격 글 유형 분류 · 추천 · 뼈대 주입 · 초안 견줌 모듈.

설계 원칙:
1. 유형은 글 쓰는 AI 가 나오기 전(2022년까지) 이 Mac 의 합격 글(문체 선별 코퍼스) 여러 편에서 만들고
   (그런 글이 한 편도 없을 때만 있는 글 전부로 만든다), 사용자의 좋아요 · 싫어요는 그 가운데 추천 차례를 정하는 데 쓴다.
2. 유형마다 합격 글이 20편 이상 있어야 유형으로 인정한다(최대 5개).
3. 가르는 기준은 사람이 한 줄로 알아듣는 규칙 하나를 쓴다:
   - 기본: '무엇으로 여는가(경험·현장 / 생각·회사) × 문단 수(1~2 / 3~4 / 5문단 이상)'
   - 표본이 작은 문항 유형에서 2축으로 20편 이상 유형이 3개 미만이고 문단 수 1축이 더 많은 유형을 만들 때만
     '문단 수(1~2 / 3~4 / 5문단 이상)' 1축을 쓴다(이때도 20편 이상만 인정).
4. 남의 합격 글 문장과 표현은 어디에도 넣지 않는다(유형 목록, 캐시, 프롬프트, 견줌 결과 모두 0%).
5. 만든 유형 목록은 career_db/cache/style_types.json 에 캐싱하고,
   합격 글이나 내 좋아요 · 싫어요 표시가 바뀌면 자동으로 다시 만든다. 글마다 잰 숫자는 style_measures.json 에
   따로 남겨, 표시만 바뀐 때에는 글을 다시 재지 않는다.
"""
import argparse
import collections
import datetime
import hashlib
import json
import pathlib
import sys
import threading

HERE = pathlib.Path(__file__).resolve().parent
ROOT = HERE.parents[1]
for _p in (ROOT / "tools", ROOT / "tools" / "analyze", ROOT / "tools" / "studio", HERE):
    if str(_p) not in sys.path:
        sys.path.insert(0, str(_p))

import ai_guides  # noqa: E402
import compare as cmp_mod  # noqa: E402
import db as v3_db  # noqa: E402
import style_corpus  # noqa: E402

CACHE_VERSION = "0.2"
CACHE_FILENAME = "style_types.json"
MEASURES_FILENAME = "style_measures.json"
MIN_ESSAYS_PER_TYPE = 20
MAX_TYPES_PER_QTYPE = 5
MAX_RECOMMEND = 3

RULE_LABEL_2AXIS = "무엇으로 여는가 × 문단 나누기"
RULE_LABEL_1AXIS = "문단 나누기"

# 견줄 다섯 지표: (키, 이름, 단위, 소수점 자릿수, 문장 틀)
RANGE_METRICS = (
    ("paragraphs", "문단 수", "개", 0, "문단이 %s개예요. 이 유형은 %s예요."),
    ("sentences", "문장 수", "개", 0, "문장이 %s개예요. 이 유형은 %s예요."),
    ("sent_len_avg", "평균 문장 길이", "자", 1, "평균 문장 길이가 %s자예요. 이 유형은 %s예요."),
    ("conn_per_sent", "문장 안 잇는 말", "회/문장", 2, "문장 안 잇는 말이 문장당 %s회예요. 이 유형은 %s예요."),
    ("num_sent_pct", "숫자가 든 문장 비율", "%", 1, "숫자가 든 문장이 %s%%예요. 이 유형은 %s예요."),
)

STYLE_CHECK_NOTE = (
    "고른 유형의 합격 글 가운데 절반(25~75%)과 견준 값이에요. "
    "범위 밖이라고 잘못 쓴 글이 아니라, 고른 모양과 다른 곳을 참고로 알려 드려요."
)

# (open_group, para_group) -> (쉬운 이름, 한 줄 풀이, 기준 라벨)
_TYPE_LABELS = {
    ("view", "p5p"): (
        "생각·회사로 열고 잘게 끊는 형",
        "내 관점이나 회사 이야기로 열고 5문단 이상 짧은 호흡으로 나누어 써요.",
        "생각·회사로 열기 · 5문단 이상",
    ),
    ("view", "p34"): (
        "생각·회사로 여는 표준형",
        "내 관점이나 회사 이야기로 시작해 3~4문단으로 고르게 풀어 써요.",
        "생각·회사로 열기 · 3~4문단",
    ),
    ("view", "p12"): (
        "생각·회사로 묶어 쓰는 형",
        "내 생각이나 회사 이야기로 시작해 1~2문단에 묵직하게 담아내요.",
        "생각·회사로 열기 · 1~2문단",
    ),
    ("exp", "p5p"): (
        "경험으로 열고 잘게 끊는 형",
        "겪은 현장이나 경험으로 바로 열고 5문단 이상 시원하게 끊어 써요.",
        "경험·현장으로 열기 · 5문단 이상",
    ),
    ("exp", "p34"): (
        "경험으로 여는 표준형",
        "실제 경험 장면으로 문을 열고 3~4문단으로 차분하게 전개해요.",
        "경험·현장으로 열기 · 3~4문단",
    ),
    ("exp", "p12"): (
        "경험으로 묶어 쓰는 형",
        "겪은 경험으로 바로 시작해 1~2문단에 핵심만 압축해 써요.",
        "경험·현장으로 열기 · 1~2문단",
    ),
    ("any", "p5p"): (
        "잘게 끊는 짧은 호흡형",
        "문단을 5개 이상으로 나누어 한 문단마다 한 가지 생각씩 또렷하게 전해요.",
        "5문단 이상 나누기",
    ),
    ("any", "p34"): (
        "3~4문단 균형 전개형",
        "도입 · 과정 · 결과 · 정리 흐름으로 3~4문단을 고르게 나누어 써요.",
        "3~4문단 나누기",
    ),
    ("any", "p12"): (
        "1~2문단 압축 전개형",
        "문단 수를 1~2개로 줄여 이야기가 끊기지 않게 한 호흡으로 밀어 붙여요.",
        "1~2문단 묶기",
    ),
}

_BUILD_LOCK = threading.Lock()


def _classify_open_group(meta: dict) -> str:
    if (meta or {}).get("open_cat") == "경험·상황 직서":
        return "exp"
    return "view"


def _classify_para_group(para_count: int) -> str:
    if para_count <= 2:
        return "p12"
    if para_count <= 4:
        return "p34"
    return "p5p"


class _Measures:
    """합격 글마다 잰 숫자 다섯. 모두 다시 재면 수십 초가 걸려 파일로 남긴다(글은 남기지 않는다).

    좋아요 · 싫어요만 바뀌면 잰 숫자는 그대로 쓰고, 합격 글 파일이 바뀌면(sig) 버리고 다시 잰다.
    """

    KEYS = ("paragraphs", "sentences", "sent_len_avg", "conn_per_sent", "num_sent_pct")

    def __init__(self, path, sig: str):
        self.path, self.sig, self.rows, self.grew = path, sig, {}, False
        try:
            got = json.loads(path.read_text(encoding="utf-8")) if path is not None else {}
            if got.get("version") == CACHE_VERSION and got.get("corpus_sig") == sig:
                self.rows = {k: v for k, v in got["rows"].items() if len(v) == len(self.KEYS)}
        except (OSError, ValueError, KeyError, TypeError, AttributeError):
            self.rows = {}

    def of(self, item: dict) -> dict:
        ans = item.get("answer") or ""
        key = "%s|%d" % (item.get("item_key") or "", len(ans))
        row = self.rows.get(key)
        if row is None:
            m = cmp_mod.measure_essay(ans)
            p_cnt = int((item.get("meta") or {}).get("para_count") or 0)
            if p_cnt <= 0:
                p_cnt = style_corpus.split_paragraphs_and_sentences(ans)["para_count"]
            row = [p_cnt] + [m[k] for k in self.KEYS[1:]]
            if item.get("item_key"):
                self.rows[key], self.grew = row, True
        return dict(zip(self.KEYS, row))

    def save(self) -> None:
        if self.path is None or not self.grew:
            return
        _write_cache(self.path, json.dumps({"version": CACHE_VERSION, "corpus_sig": self.sig, "rows": self.rows},
                                           ensure_ascii=False, separators=(",", ":")))


def _write_cache(path: pathlib.Path, text: str) -> None:
    """캐시는 못 써도 그만이다(다음에 다시 만든다)."""
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        tmp = path.with_suffix(".json.tmp")
        tmp.write_text(text, encoding="utf-8")
        tmp.replace(path)
    except OSError:
        pass


def _measure_draft(text: str) -> dict:
    """초안 한 편을 유형 범위와 똑같은 잣대로 잰다."""
    t = (text or "").strip()
    m = cmp_mod.measure_essay(t)
    p_cnt = style_corpus.split_paragraphs_and_sentences(t)["para_count"] if t else 0
    return {
        "paragraphs": p_cnt,
        "sentences": m["sentences"],
        "sent_len_avg": m["sent_len_avg"],
        "conn_per_sent": m["conn_per_sent"],
        "num_sent_pct": m["num_sent_pct"],
    }


def _fmt_num(val, digits: int) -> str:
    if val is None:
        return "-"
    if digits <= 0:
        if abs(float(val) - round(float(val))) < 1e-6:
            return "%d" % int(round(float(val)))
        return "%.1f" % float(val)
    return ("%." + str(digits) + "f") % float(val)


def _fmt_range(p25, p75, digits: int, unit: str) -> str:
    a = _fmt_num(p25, digits)
    b = _fmt_num(p75, digits)
    if a == b:
        return "%s%s" % (a, unit)
    return "%s~%s%s" % (a, b, unit)


def _build_skeleton(qtype: str, open_group: str, para_group: str, dominant_ending: str) -> list:
    """문항 유형 · 여는 방식 · 문단 호흡에 맞춘 추상 문단별 뼈대(합격 글 원문 0%)."""
    is_aspiration_end = dominant_ending in (
        "기여하겠습니다/싶습니다",
        "~고 싶습니다",
        "~되겠습니다",
        "~성장하겠습니다",
        "기타 ~하겠습니다",
    )
    close_motive = (
        "입사 후 이 회사 현장에서 맡고 싶은 역할과 기여 방향을 담백하게 마무리"
        if is_aspiration_end
        else "내 경험과 회사 방향이 맞닿는 이유를 차분한 평서문으로 정리하며 마무리"
    )
    close_exp = (
        "직무와 연결해 달라는 문항일 때만 본인이 밝힌 일하는 기준으로 마무리"
        if is_aspiration_end
        else "실제로 한 일에서 마무리하고, 배운 점을 물을 때만 본인의 답을 덧붙이기"
    )

    if qtype == "지원동기":
        if para_group == "p12":
            if open_group == "exp":
                return [
                    "1문단: 직무에 끌리게 된 실제 경험과 거기서 잡은 문제의식으로 바로 열기",
                    "2문단: 그 경험이 지원 회사의 사업·과제와 맞닿는 이유를 정리하며 " + close_motive,
                ]
            return [
                "1문단: 지원 회사와 직무에 끌린 이유·내 기준을 먼저 밝히며 열기",
                "2문단: 이를 뒷받침하는 핵심 경험 1개(행동·결과)와 " + close_motive,
            ]
        if para_group == "p34":
            if open_group == "exp":
                return [
                    "1문단: 이 분야에 관심을 갖게 된 구체적인 경험 장면으로 열기",
                    "2문단: 그 경험에서 직접 고민하고 해결한 과정과 확인된 변화",
                    "3문단: 경험으로 쌓은 기준이 지원 회사의 방향·직무와 이어지는 이유",
                    "4문단: " + close_motive,
                ]
            return [
                "1문단: 이 일을 대하는 내 관점이나 지원 회사를 눈여겨본 계기로 열기",
                "2문단: 내 기준을 증명하는 핵심 경험 1개의 상황과 직접 실행한 행동",
                "3문단: 실행 결과와 지원 회사·직무의 과제에 맞닿는 접점 정리",
                "4문단: " + close_motive,
            ]
        # p5p (5문단 이상)
        if open_group == "exp":
            return [
                "1문단: 직무 관심의 출발점이 된 현장 경험으로 바로 열기",
                "2문단: 당시 부딪힌 문제나 생각을 바꾼 핵심 한 줄을 짧은 단독 문단으로 강조",
                "3문단: 내가 직접 시도하고 해결한 행동과 확인된 변화",
                "4문단: 이 경험이 지원 회사의 사업·직무 과제와 맞닿는 이유 연결",
                "5문단: " + close_motive,
            ]
        return [
            "1문단: 이 일에 대한 내 생각이나 지원 회사를 선택한 이유를 담백하게 열기",
            "2문단: 지원 회사의 방향·현장이 내 관심과 만나는 지점 짚기",
            "3문단: 이를 뒷받침하는 핵심 경험의 상황과 전환점을 짧은 문단으로 구분",
            "4문단: 직접 실행한 행동과 확인된 결과·수치 제시",
            "5문단: 경험에서 굳어진 기준을 바탕으로 " + close_motive,
        ]

    if qtype == "직무역량":
        if para_group == "p12":
            if open_group == "exp":
                return [
                    "1문단: 역량이 드러난 대표 경험의 상황과 핵심 문제로 바로 열기",
                    "2문단: 직접 실행한 방법, 확인된 결과, 그리고 " + close_exp,
                ]
            return [
                "1문단: 이 직무에서 중요하다고 보는 내 핵심 역량과 기준으로 열기",
                "2문단: 역량을 증명하는 대표 경험 1개(행동·결과)와 " + close_exp,
            ]
        if para_group == "p34":
            if open_group == "exp":
                return [
                    "1문단: 직무 역량을 발휘한 실제 프로젝트·현장 상황으로 열기",
                    "2문단: 문제 원인을 분석하고 직접 실행한 구체적인 방법",
                    "3문단: 확인된 결과(수치 또는 변화)와 거기서 익힌 실무 기준",
                    "4문단: " + close_exp,
                ]
            return [
                "1문단: 이 직무에 필요한 핵심 역량과 내가 세운 기준으로 열기",
                "2문단: 그 역량을 기른 대표 경험의 상황과 어려움 제시",
                "3문단: 직접 실행한 해결 과정과 확인된 변화·성과 정리",
                "4문단: " + close_exp,
            ]
        if open_group == "exp":
            return [
                "1문단: 역량을 보여 줄 실제 현장·프로젝트 장면으로 바로 열기",
                "2문단: 문제의 핵심이나 선택 기준을 짧은 단독 문단으로 짚기",
                "3문단: 내가 직접 설계·실행한 행동 정리",
                "4문단: 직접 관찰한 변화가 있다면 그 장면만 적기",
                "5문단: " + close_exp,
            ]
        return [
            "1문단: 지원 직무에서 중요한 역량에 대한 내 관점으로 열기",
            "2문단: 그 역량을 증명할 대표 경험의 배경 소개",
            "3문단: 고민 끝에 바꾼 접근이나 핵심 판단을 짧은 문단으로 강조",
            "4문단: 직접 실행한 과정과 확인된 결과·수치 정리",
            "5문단: " + close_exp,
        ]

    if qtype == "입사 후 계획":
        if para_group == "p12":
            return [
                "1문단: 지원 회사의 과제와 내가 기여하고 싶은 큰 방향으로 열기",
                "2문단: 단기 적응 계획, 내 경험 기반 기여, 중장기 목표를 한 흐름으로 마무리",
            ]
        if para_group == "p34":
            return [
                "1문단: 지원 직무에서 내가 해결·기여하고 싶은 과제로 열기",
                "2문단: 입사 초기 내 경험을 바탕으로 빠르게 적응하고 보탤 역할",
                "3문단: 중장기적으로 넓혀 갈 전문성과 현장 기여 방향",
                "4문단: 과장 없이 실행 의지를 담백하게 마무리",
            ]
        return [
            "1문단: 지원 직무에서 바라보는 핵심 과제로 담백하게 열기",
            "2문단: 그 과제를 풀기 위해 내가 먼저 집중할 한 가지를 짧은 문단으로 짚기",
            "3문단: 입사 초기 내 경험과 연결되는 실행 계획",
            "4문단: 본인이 밝힌 다음 계획이 있다면 맡고 싶은 일과 함께 쓰기",
            "5문단: 먼저 해 볼 일이나 판단 기준이 기록에 있다면 그 말로 마무리",
        ]

    if qtype == "산업 이슈":
        if para_group == "p12":
            return [
                "1문단: 주목하는 산업 변화와 내 핵심 관점으로 열기",
                "2문단: 변화가 회사·직무에 미치는 영향과 내 경험 기반 대응 방향 정리",
            ]
        if para_group == "p34":
            return [
                "1문단: 최근 산업에서 중요하게 보는 변화나 과제로 열기",
                "2문단: 그 변화가 지원 회사와 직무 현장에 미치는 영향 정리",
                "3문단: 내 경험과 연결해 볼 때 필요한 실무 대응 방향 제시",
                "4문단: 입사 후 기여하고 싶은 태도로 담백하게 마무리",
            ]
        return [
            "1문단: 주목하는 산업 이슈와 문제의식으로 열기",
            "2문단: 핵심 쟁점을 짧은 단독 문단으로 또렷하게 짚기",
            "3문단: 지원 회사와 직무 관점에서의 기회와 숙제 정리",
            "4문단: 내 경험에 비추어 보는 실무 대응 방안",
            "5문단: 직무 기여 방향을 차분하게 마무리",
        ]

    # 문제해결 · 도전·목표 · 협업·갈등 · 실패·약점 · 성장·가치관 등 경험 중심 문항
    open_line = (
        "실제로 겪은 상황과 마주한 과제로 바로 열기"
        if open_group == "exp"
        else "이 주제에 대한 내 생각·기준이나 경험을 돌아보는 한 줄로 열기"
    )
    if para_group == "p12":
        return [
            "1문단: " + open_line + " 후 핵심 난관 제시",
            "2문단: 직접 시도한 해결 행동, 확인된 결과, 그리고 " + close_exp,
        ]
    if para_group == "p34":
        return [
            "1문단: " + open_line,
            "2문단: 부딪힌 어려움·갈등과 원인을 파악한 과정",
            "3문단: 내가 직접 선택한 행동과 확인된 변화·결과",
            "4문단: " + close_exp,
        ]
    return [
        "1문단: " + open_line,
        "2문단: 처음 막혔던 지점이나 생각을 바꾼 순간을 짧은 단독 문단으로 강조",
        "3문단: 대안을 비교하고 직접 실행한 구체 행동",
        "4문단: 실행 뒤 달라진 결과와 주변 반응",
        "5문단: " + close_exp,
    ]


def _corpus_signature(corpus_items=None, db: v3_db.CareerDB = None) -> str:
    """합격 글 코퍼스 변동 감지용 서명."""
    if corpus_items is not None:
        first_k = corpus_items[0].get("item_key", "") if corpus_items else ""
        last_k = corpus_items[-1].get("item_key", "") if corpus_items else ""
        raw = "custom:%d:%s:%s" % (len(corpus_items), first_k, last_k)
        return hashlib.sha1(raw.encode("utf-8")).hexdigest()[:16]

    parts = []
    for p in style_corpus._resolve_corpus_paths(db):      # 내려받은 문체 예시도 같은 자리에서 찾는다
        try:
            st = p.stat()
            parts.append("%s:%d:%d" % (p.name, st.st_mtime_ns, st.st_size))
        except OSError:
            parts.append("%s:missing" % p.name)
    return hashlib.sha1("|".join(parts).encode("utf-8")).hexdigest()[:16]


def _rlhf_signature(reviews: dict) -> str:
    """사용자의 좋아요·싫어요 표시 변동 감지용 서명."""
    rows = sorted(
        (k, r.get("rating") or "", r.get("updated_at") or "")
        for k, r in (reviews or {}).items()
        if r.get("rating") in ("like", "dislike")
    )
    raw = json.dumps(rows, ensure_ascii=False, separators=(",", ":"))
    return hashlib.sha1(raw.encode("utf-8")).hexdigest()[:16]


def _summarize_group(qtype: str, open_group: str, para_group: str, rule_label: str, group_items: list, reviews: dict, measures) -> dict:
    """합격 글 묶음 하나에서 원문 없는 유형 요약(이름·풀이·뼈대·범위·편수·좋아요/싫어요)을 만든다."""
    measured_list = [measures.of(it) for it in group_items]
    ranges = {}
    for key, label, unit, digits, _ in RANGE_METRICS:
        vals = [m[key] for m in measured_list if m[key] is not None]
        if digits <= 0:
            p25 = int(round(cmp_mod.pct(vals, 25))) if vals else None
            p50 = int(round(cmp_mod.pct(vals, 50))) if vals else None
            p75 = int(round(cmp_mod.pct(vals, 75))) if vals else None
        else:
            p25 = cmp_mod._round(cmp_mod.pct(vals, 25), digits)
            p50 = cmp_mod._round(cmp_mod.pct(vals, 50), digits)
            p75 = cmp_mod._round(cmp_mod.pct(vals, 75), digits)
        ranges[key] = {
            "label": label,
            "unit": unit,
            "digits": digits,
            "p25": p25,
            "p50": p50,
            "p75": p75,
            "text": _fmt_range(p25, p75, digits, unit),
        }

    end_cnt = collections.Counter((it.get("meta") or {}).get("end_cat") or "평서 종결" for it in group_items)
    dom_end = end_cnt.most_common(1)[0][0] if end_cnt else "평서 종결"
    sub_pct = round(
        sum(1 for it in group_items if (it.get("meta") or {}).get("has_subtitle")) / max(1, len(group_items)) * 100.0,
        1,
    )
    like_cnt = sum(1 for it in group_items if (reviews.get(it["item_key"]) or {}).get("rating") == "like")
    dislike_cnt = sum(1 for it in group_items if (reviews.get(it["item_key"]) or {}).get("rating") == "dislike")

    name, summary, criterion_detail = _TYPE_LABELS[(open_group, para_group)]
    skeleton = _build_skeleton(qtype, open_group, para_group, dom_end)
    tid = "st_%s_%s_%s" % (qtype, open_group, para_group)
    return {
        "id": tid,
        "qtype": qtype,
        "open_group": open_group,
        "para_group": para_group,
        "rule_label": rule_label,
        "criterion": criterion_detail,
        "name": name,
        "summary": summary,
        "skeleton": skeleton,
        "ranges": ranges,
        "subtitle_pct": sub_pct,
        "essay_count": len(group_items),
        "like_count": like_cnt,
        "dislike_count": dislike_cnt,
    }


def _cached_catalog(cache_fp, c_sig: str, r_sig: str):
    try:
        cached = json.loads(cache_fp.read_text(encoding="utf-8"))
        meta = cached.get("meta") if isinstance(cached, dict) else None
        if (
            isinstance(meta, dict)
            and meta.get("version") == CACHE_VERSION
            and meta.get("corpus_sig") == c_sig
            and meta.get("rlhf_sig") == r_sig
            and isinstance(cached.get("by_qtype"), dict)
        ):
            return cached
    except (OSError, ValueError):
        pass
    return None


def build_style_catalog(db: v3_db.CareerDB, corpus_items: list = None, force_rebuild: bool = False) -> dict:
    """문항 유형별 글의 유형 카탈로그를 만들거나 캐시에서 읽는다.

    합격 글이 없는 자리에서는 빈 카탈로그(by_qtype={})를 돌려준다.
    """
    reviews = style_corpus.get_all_corpus_reviews(db) if db is not None else {}
    c_sig = _corpus_signature(corpus_items, db)
    r_sig = _rlhf_signature(reviews)
    cache_fp = (db.cache_dir / CACHE_FILENAME) if db is not None else None
    use_cache = cache_fp is not None and not force_rebuild
    got = _cached_catalog(cache_fp, c_sig, r_sig) if use_cache else None
    if got is not None:
        return got
    with _BUILD_LOCK:      # 문항을 잇따라 열면 같은 일을 여럿이 하지 않게 한 번만 만든다
        got = _cached_catalog(cache_fp, c_sig, r_sig) if use_cache else None
        return got if got is not None else _make_catalog(db, corpus_items, reviews, c_sig, r_sig, cache_fp)


def _make_catalog(db, corpus_items, reviews: dict, c_sig: str, r_sig: str, cache_fp) -> dict:
    items = list(corpus_items) if corpus_items is not None else list(style_corpus._load_corpus_index(db))
    human = [it for it in items if style_corpus.before_ai(it.get("pass_year"))]
    items = human or items
    if not items:
        empty = {
            "meta": {
                "version": CACHE_VERSION,
                "corpus_sig": c_sig,
                "rlhf_sig": r_sig,
                "corpus_count": 0,
                "corpus_available": False,
                "min_essays": MIN_ESSAYS_PER_TYPE,
                "made_at": datetime.datetime.now().astimezone().isoformat(timespec="seconds"),
            },
            "qtype_totals": {},
            "by_qtype": {},
            "by_id": {},
        }
        return empty

    measures = _Measures(db.cache_dir / MEASURES_FILENAME if db is not None else None, c_sig)
    by_qt_raw = collections.defaultdict(list)
    for it in items:
        for qt in it.get("qtypes") or []:
            if qt and qt != "기타":
                by_qt_raw[qt].append(it)

    by_qtype = {}
    qtype_totals = {}
    by_id = {}

    for qt, sub in sorted(by_qt_raw.items()):
        total_likes = sum(1 for it in sub if (reviews.get(it["item_key"]) or {}).get("rating") == "like")
        total_dislikes = sum(1 for it in sub if (reviews.get(it["item_key"]) or {}).get("rating") == "dislike")
        qtype_totals[qt] = {
            "essays": len(sub),
            "likes": total_likes,
            "dislikes": total_dislikes,
        }

        # 1) 기본 2축 분류: 무엇으로 여는가(경험 / 생각·회사) × 문단 수(1~2 / 3~4 / 5+)
        grp2 = collections.defaultdict(list)
        for it in sub:
            m = it.get("meta") or {}
            p_cnt = int(m.get("para_count") or 0)
            if p_cnt <= 0:
                p_cnt = style_corpus.split_paragraphs_and_sentences(it.get("answer") or "")["para_count"]
            og = _classify_open_group(m)
            pg = _classify_para_group(p_cnt)
            grp2[(og, pg)].append(it)

        valid2 = sorted(
            [(k, v) for k, v in grp2.items() if len(v) >= MIN_ESSAYS_PER_TYPE],
            key=lambda kv: (-len(kv[1]), kv[0]),
        )

        # 2) 소수 문항 유형에서 2축이 3개 미만이고 문단 수 1축이 더 많은 유형(각 20편 이상)을 만들 때만 1축 보완
        chosen = [(og, pg, RULE_LABEL_2AXIS, v) for (og, pg), v in valid2[:MAX_TYPES_PER_QTYPE]]
        if len(valid2) < 3:
            grp1 = collections.defaultdict(list)
            for it in sub:
                m = it.get("meta") or {}
                p_cnt = int(m.get("para_count") or 0)
                if p_cnt <= 0:
                    p_cnt = style_corpus.split_paragraphs_and_sentences(it.get("answer") or "")["para_count"]
                grp1[_classify_para_group(p_cnt)].append(it)
            valid1 = sorted(
                [(pg, v) for pg, v in grp1.items() if len(v) >= MIN_ESSAYS_PER_TYPE],
                key=lambda kv: (-len(kv[1]), kv[0]),
            )
            if len(valid1) > len(valid2):
                chosen = [("any", pg, RULE_LABEL_1AXIS, v) for pg, v in valid1[:MAX_TYPES_PER_QTYPE]]

        built = [_summarize_group(qt, og, pg, rlbl, v, reviews, measures) for og, pg, rlbl, v in chosen]
        by_qtype[qt] = built
        for entry in built:
            by_id[entry["id"]] = entry

    catalog = {
        "meta": {
            "version": CACHE_VERSION,
            "corpus_sig": c_sig,
            "rlhf_sig": r_sig,
            "corpus_count": len(items),
            "corpus_available": True,
            "until_year": style_corpus.LAST_YEAR_BEFORE_AI if human else None,
            "min_essays": MIN_ESSAYS_PER_TYPE,
            "made_at": datetime.datetime.now().astimezone().isoformat(timespec="seconds"),
        },
        "qtype_totals": qtype_totals,
        "by_qtype": by_qtype,
        "by_id": by_id,
    }

    measures.save()
    if cache_fp is not None:
        _write_cache(cache_fp, json.dumps(catalog, ensure_ascii=False, indent=2))

    return catalog


def _reason_for_type(entry: dict, qtype_likes: int) -> str:
    qt = entry["qtype"]
    lc = entry["like_count"]
    dc = entry["dislike_count"]
    ec = entry["essay_count"]
    if lc > 0 and qtype_likes > 0:
        return "좋아요를 붙인 %s %d편 가운데 %d편이 이 모양이에요." % (qt, qtype_likes, lc)
    if dc > 0:
        return "%s 합격 글 %d편에 나오는 모양이지만, 싫어요 %d편이 있어 뒤로 두었어요." % (qt, ec, dc)
    if qtype_likes == 0:
        return "%s 문항에 내 표시가 아직 없어, 합격 글(%d편)에서 흔한 차례로 추천해요." % (qt, ec)
    return "%s 합격 글 %d편에 나오는 흔한 모양이에요." % (qt, ec)


def recommend_for_question(
    db: v3_db.CareerDB,
    question_title: str,
    corpus_items: list = None,
    limit: int = MAX_RECOMMEND,
) -> dict:
    """문항 제목에서 문항 유형을 읽어 추천 유형을 최대 3개 돌려준다."""
    catalog = build_style_catalog(db, corpus_items=corpus_items)
    corpus_available = bool((catalog.get("meta") or {}).get("corpus_available"))
    title = (question_title or "").strip()
    if not corpus_available:
        return {
            "qtype": "",
            "detected_qtypes": [],
            "corpus_available": False,
            "total_qtype_likes": 0,
            "total_qtype_essays": 0,
            "note": "이 자리에 합격 글 자료가 없어 유형을 추천할 수 없어요.",
            "items": [],
        }
    if ai_guides.is_blank_cover_title(title):
        return {
            "qtype": "",
            "detected_qtypes": [],
            "corpus_available": True,
            "total_qtype_likes": 0,
            "total_qtype_essays": 0,
            "note": "문항을 먼저 적으면 맞는 글의 유형을 추천해 드려요.",
            "items": [],
        }

    detected = ai_guides.detect_question_types(title)
    chosen_qt = ""
    candidates = []
    for qt in detected:
        cands = catalog["by_qtype"].get(qt) or []
        if cands:
            chosen_qt = qt
            candidates = list(cands)
            break

    if not candidates:
        return {
            "qtype": detected[0] if detected else "",
            "detected_qtypes": detected,
            "corpus_available": True,
            "total_qtype_likes": 0,
            "total_qtype_essays": 0,
            "note": "이 문항과 딱 맞는 유형(합격 글 20편 이상)이 아직 없어요. 고르지 않고 지금 방식대로 써도 괜찮아요.",
            "items": [],
        }

    totals = (catalog.get("qtype_totals") or {}).get(chosen_qt) or {}
    qtype_likes = int(totals.get("likes") or 0)
    qtype_essays = int(totals.get("essays") or 0)

    # 추천 정렬: 좋아요가 있는 유형 앞 → 좋아요 많은 순 → 싫어요 적은 순 → 합격 글 흔한 순
    ranked = sorted(
        candidates,
        key=lambda t: (
            0 if t["like_count"] > 0 else 1,
            -t["like_count"],
            t["dislike_count"],
            -t["essay_count"],
            t["id"],
        ),
    )[: max(1, int(limit or MAX_RECOMMEND))]

    out_items = []
    for t in ranked:
        item = dict(t)
        item["reason"] = _reason_for_type(t, qtype_likes)
        out_items.append(item)

    return {
        "qtype": chosen_qt,
        "detected_qtypes": detected,
        "corpus_available": True,
        "total_qtype_likes": qtype_likes,
        "total_qtype_essays": qtype_essays,
        "note": "",
        "items": out_items,
    }


def get_style_type(db: v3_db.CareerDB, style_type_id: str, corpus_items: list = None):
    sid = (style_type_id or "").strip()
    if not sid:
        return None
    catalog = build_style_catalog(db, corpus_items=corpus_items)
    return (catalog.get("by_id") or {}).get(sid)


def build_blueprint(db: v3_db.CareerDB, style_type_id: str, corpus_items: list = None):
    """고른 유형의 뼈대와 범위를 cover_prompt 가 받는 blueprint 모양으로 바꾼다(원문 문장 0%)."""
    st = get_style_type(db, style_type_id, corpus_items=corpus_items)
    if not st:
        return None
    rng = st["ranges"]
    lines = [
        "[고른 글의 유형: %s (%s · %s 합격 글 %d편 기준)]"
        % (st["name"], st["criterion"], st["qtype"], st["essay_count"]),
        "- 한 줄 특징: %s" % st["summary"],
        "- 문단별 뼈대(실제 기록이 있고 문항에서 묻는 부분만 활용):",
    ]
    for step in st["skeleton"]:
        lines.append("  · %s" % step)
    lines.extend([
        "- 참고용 분포(합격 글 가운데 절반 25~75%, 맞춰 쓸 필요 없음):",
        "  · 문단 수: %s / 문장 수: %s / 평균 문장 길이: %s"
        % (rng["paragraphs"]["text"], rng["sentences"]["text"], rng["sent_len_avg"]["text"]),
        "  · 문장 안 잇는 말: %s / 숫자가 든 문장 비율: %s"
        % (rng["conn_per_sent"]["text"], rng["num_sent_pct"]["text"]),
        "- 기록에 없는 결과, 이유, 계획, 다짐은 문단째 생략한다. 숫자와 문장 수는 참고만 한다. 문항에 대한 답과 글의 흐름이 먼저다.",
    ])
    return {
        "id": st["id"],
        "from_style_type": True,
        "name": st["name"],
        "short": st["name"],
        "desc": st["summary"],
        "instructions": "\n".join(lines),
    }


def compare_draft_to_type(db: v3_db.CareerDB, text: str, style_type_id: str, corpus_items: list = None):
    """생성된 자소서 초안을 고른 유형의 25~75% 범위와 견줘 벗어난 항목만 쉬운 말로 돌려준다."""
    st = get_style_type(db, style_type_id, corpus_items=corpus_items)
    if not st or not (text or "").strip():
        return None
    measured = _measure_draft(text)
    deviations = []
    compared = 0
    in_range = 0

    for key, label, unit, digits, msg_tpl in RANGE_METRICS:
        ref = (st.get("ranges") or {}).get(key)
        val = measured.get(key)
        if not ref or val is None or ref.get("p25") is None or ref.get("p75") is None:
            continue
        compared += 1
        p25, p75 = float(ref["p25"]), float(ref["p75"])
        fval = float(val)
        if fval < p25:
            direction = "below"
        elif fval > p75:
            direction = "above"
        else:
            in_range += 1
            continue
        val_str = _fmt_num(val, digits)
        rng_str = ref.get("text") or _fmt_range(ref["p25"], ref["p75"], digits, unit)
        deviations.append({
            "key": key,
            "label": label,
            "value": cmp_mod._round(val, digits),
            "p25": ref["p25"],
            "p75": ref["p75"],
            "unit": unit,
            "direction": direction,
            "message": msg_tpl % (val_str, rng_str),
        })

    return {
        "style_type_id": st["id"],
        "style_type_name": st["name"],
        "qtype": st["qtype"],
        "in_range_count": in_range,
        "total_metrics": compared,
        "deviations": deviations,
        "note": STYLE_CHECK_NOTE,
    }


def main(argv=None) -> int:
    """저장된 초안이나 텍스트 파일을 고른 유형(또는 가장 가까운 유형)과 견주는 CLI."""
    ap = argparse.ArgumentParser(description="커리어 스튜디오 v3 글의 유형 확인 · 초안 견줌")
    ap.add_argument("--root", default=None, help="작업 폴더(기본: 이 저장소)")
    ap.add_argument("--qtype", default="지원동기", help="문항 유형(예: 지원동기, 직무역량)")
    ap.add_argument("--type-id", default="", help="견줄 유형 ID (비우면 해당 문항 유형 추천 목록 출력)")
    ap.add_argument("--file", default="", help="견줄 글 텍스트 파일 경로")
    ap.add_argument("--json", action="store_true", help="JSON 출력")
    args = ap.parse_args(argv)

    db = v3_db.CareerDB(args.root)
    if args.file and args.type_id:
        txt = pathlib.Path(args.file).read_text(encoding="utf-8")
        res = compare_draft_to_type(db, txt, args.type_id)
        if args.json:
            print(json.dumps(res, ensure_ascii=False, indent=2))
        elif res:
            print("[%s] %d/%d 지표가 범위 안" % (res["style_type_name"], res["in_range_count"], res["total_metrics"]))
            for d in res["deviations"]:
                print(" - %s" % d["message"])
            if not res["deviations"]:
                print(" - 모든 지표가 고른 유형의 가운데 절반(25~75%) 안에 들어와 있어요.")
        else:
            print("해당 유형을 찾지 못했어요.")
            return 1
        return 0

    rec = recommend_for_question(db, args.qtype)
    if args.json:
        print(json.dumps(rec, ensure_ascii=False, indent=2))
    else:
        print("[%s] 추천 %d개 (내 좋아요 %d편 / 합격 글 %d편)" % (
            rec["qtype"] or args.qtype, len(rec["items"]), rec["total_qtype_likes"], rec["total_qtype_essays"]
        ))
        for i, it in enumerate(rec["items"], 1):
            print("%d. %s (%s) — 합격 글 %d편 · 좋아요 %d · 싫어요 %d" % (
                i, it["name"], it["id"], it["essay_count"], it["like_count"], it["dislike_count"]
            ))
            print("   까닭: %s" % it["reason"])
    return 0


if __name__ == "__main__":
    sys.exit(main())
