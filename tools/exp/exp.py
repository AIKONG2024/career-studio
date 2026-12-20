#!/usr/bin/env python3
"""경험 도구: 내 경험 DB(경험/)와 조립본(작성/)을 읽고, 검사하고, 쓰고, 읽는 문서를 만든다.

원본은 json 이다.
  경험/P01.json              프로젝트 하나에 파일 하나. 그 안에 에피소드, 에피소드마다 내 말 · 기록 · 숫자와 근거 · 조각
  경험/나.json · 생각.json     이력의 뼈대, 내 생각
  작성/<회사>_<공고>/Q1.json   조립본(문항 하나에 파일 하나)
  작성/<회사>_<공고>/공고.json  그 지원서의 공고(회사, 마감, 원문)와 AI 분석(판단표, AI 의견). 결정 Q83 A
  대상/<회사>/회사.json         회사 한 장(갈래마다 사실, 출처, 날짜, 확인). 여러 공고가 같이 쓴다. 결정 Q79 A
같은 이름의 .md 는 이 도구가 만드는 읽는 문서다. 글 쓰는 프로그램의 서버(tools/writer/server.py)도 에이전트도
여기의 load 와 save 로 읽고 쓴다. 프로그램이 쓰는 글과 에이전트가 읽는 글이 같은 파일이다.

칸의 이름, 꼭·권장·선택, 번호의 무늬, 고를 수 있는 값은 양식(방법/양식/경험.json · 조립본.json · 조립틀.json)에서 읽고,
문항 유형의 값은 사전(방법/사전/문항유형.json)에서 읽는다. 코드에는 문서의 짜임(어느 묶음이 어디에 들어가는가)만 있다.

쓰는 법 (작업 폴더에서):
  python3 tools/exp/exp.py check                   경험/ 과 작성/ 의 모든 json 이 양식대로인지, 읽는 문서가 원본 그대로인지 본다
  python3 tools/exp/exp.py render                  읽는 문서(.md)를 다시 만든다
  python3 tools/exp/exp.py form                    양식 문서(방법/양식/경험카드.md, 문항파일.md)를 양식에서 다시 만든다
  python3 tools/exp/exp.py list                    프로젝트와 에피소드, 채움 정도, 조립본
  python3 tools/exp/exp.py show P01-E1             에피소드 하나를 읽기 좋게 화면에(프로젝트 P01, 조립본 <폴더>/Q1 도 된다)
  python3 tools/exp/exp.py gaps                    문항 유형마다 답할 수 있는 에피소드, 에피소드마다 모자란 꼭 칸, 답하지 않은 물음
  python3 tools/exp/exp.py new "<이름>"             새 프로젝트
  python3 tools/exp/exp.py episode P01 "<이름>"     새 에피소드
  python3 tools/exp/exp.py tidy                    손으로 쓴 파일을 양식에 맞춘다(빠진 칸 채우기, 번호 붙이기, 읽는 문서 만들기)
  python3 tools/exp/exp.py --root <폴더> sample     지어낸 보기 자료로 연습용 작업 폴더를 만든다(화면 개발과 시험용)
  어느 명령이든 --root <폴더> 를 앞에 붙이면 다른 작업 폴더를 본다.

파이썬에서:
  import sys; sys.path.insert(0, "tools/exp"); import exp
  doc, h = exp.load("P01")           # 문서와, 불러올 때의 hash
  ...고친다...
  exp.save(doc, h)                   # 그 사이에 파일이 바뀌었으면 쓰지 않고 알린다(ExpError, code 는 changed)

지키는 것:
  - 저장은 save 하나로만 한다: 양식 검사 → 번호 붙이기 → 날짜 채우기 → 조각의 숫자 찾기 → 앞 내용을 .기록/ 에 남기기 →
    임시 파일에 쓰고 이름 바꾸기 → 읽는 문서 다시 만들기.
  - 내 말(메모)은 언제든 고치고 지울 수 있다(결정 Q72). 고치기 전 내용은 .기록/ 에 남고(고친 기록), 에피소드는 그때로 되돌릴 수 있다(결정 Q71).
    내 말이나 답이 든 에피소드와 프로젝트는 그냥 지우지 않고 휴지통/ 으로 보낸다(결정 Q70. 비우기 전에는 되살린다).
    끝 상태(확정)로 바꾸려면 양식의 문턱을 채워야 한다. 조립본에서 쓰고 있는 조각과 에피소드는 지울 수 없다. 한 번 붙은 번호는 바뀌지 않는다(휴지통에 든 번호도).
  - 화면에는 사용자의 글을 길게 찍지 않는다(show 만 예외다).
  - 파이썬 표준 라이브러리만 쓴다(3.9 이상).
"""
import argparse
import contextlib
import copy
import datetime
import hashlib
import json
import os
import pathlib
import re
import sys
import tempfile
import threading
import unicodedata

HERE = pathlib.Path(__file__).resolve().parent
HOME = HERE.parents[1]
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))
if str(HERE.parent) not in sys.path:
    sys.path.insert(0, str(HERE.parent))
import exp_gauge  # noqa: E402
import exp_render  # noqa: E402
import osutil  # noqa: E402
import vault  # noqa: E402  내 자료(금고)의 자리를 찾는 한 곳(tools/vault.py)

PASS, WARN, FAIL = "PASS", "WARN", "FAIL"
FORM_DIR = "방법/양식"
FORM_FILES = {"exp": "경험.json", "draft": "조립본.json", "frames": "조립틀.json"}
FORM_DOCS = {"exp": "경험카드.md", "draft": "문항파일.md"}
TYPES_FROM = "방법/사전/문항유형.json"          # 양식의 values_from 에 적히는 자리
FORM_NAMES = dict(FORM_FILES, types="문항유형.json")
STATS_FILE = "분석/통계.json"
EXP_DIR, DRAFT_DIR, HISTORY_DIR = "경험", "작성", ".기록"
EVIDENCE_DIR = "증빙"            # 금고의 증빙 파일 자리(결정 Q66: 금고로 복사해 넣는다). 프로젝트마다 증빙/<P01>/
INBOX_DIR = "넣는 곳"            # 이력서, 포트폴리오, 지난 자소서를 그냥 넣는 자리(약속 1-2)
INBOX_LEDGER = ".읽은 것.json"   # 넣는 곳에서 AI가 이미 읽은 파일의 장부(내용 지문 → 언제, 누가, 무엇을 만들었나)
MAX_EVIDENCE = 50 * 1024 * 1024  # 증빙 파일 하나의 가장 큰 크기
EVIDENCE_PUBLIC = "안 됨"        # 넣을 때 '보여 줘도 되나'의 처음 값. 사용자가 바꾼다(잘못 내보내지 않게)
HISTORY_KEEP = 300         # 파일마다 남기는 앞 내용의 가장 많은 수
HISTORY_RECENT = 30 * 60   # 최근 30분 안의 앞 내용은
HISTORY_RECENT_MAX = 60    # 60개까지 다 남긴다(방금 지운 것을 되살리게). 그보다 오래된 것은 thin_history 가 솎는다
HISTORY_DAYS = 2           # 이틀까지는 한 시간에 하나, 그 뒤는 하루에 하나를 남긴다
HIST_RE = re.compile(r"^(\d{8}-\d{6})(?:_(\d{2}))?$")      # 앞 내용 파일 이름의 때(.기록/)
TRASH_DIR = "휴지통"        # 휴지통으로 보낸 에피소드와 프로젝트(결정 Q70). 금고 바로 아래
TRASH_RE = re.compile(r"^\d{8}-\d{6}_[A-Za-z0-9-]{1,40}(?:_\d{2})?$")
MAX_SHOWN = 5              # 한 가지 문제에서 보여 주는 보기의 수
KINDS = ("id", "line", "text", "state", "month", "date", "list", "tags", "choice", "flag", "number", "rows", "memos", "free")

# 문서의 짜임(어느 묶음이 어디에 들어가는가). 묶음 안의 칸은 모두 양식에서 읽는다
PROJECT_PARTS = ("summary", "artifacts", "sources", "episodes")
EPISODE_PARTS = ("seed", "memos", "record", "numbers", "asks", "followups", "pieces", "answers", "answers_from", "ai_made", "arrange", "arranged")
EPISODE_ROWS = {"seed": "seed", "memos": "memo", "numbers": "number", "asks": "ask", "followups": "followup"}    # 문서의 키 → 양식의 묶음
EPISODE_ONES = ("answers", "arrange", "arranged")     # 줄 목록이 아니라 묶음 하나인 것(문서의 키와 양식의 묶음 이름이 같다)
EPISODE_TOOL = ("answers_from", "ai_made")           # 경험 도구만 쓰는 묶음(그냥 저장으로는 바뀌지 않는다. 결정 Q41 A, Q42 C)
DRAFT_ROWS = {"versions": "version_row", "checks": "check_row", "followups": "followup_row"}
SUBTITLE_ROLE = "H"        # 조립 틀에서 소제목 칸의 role
# 도구가 이름으로 찾아 쓰는 칸. 양식에서 이 칸이 빠지면 양식 검사가 알린다
USED_KEYS = {
    "project.fields": ("id", "title", "state"),
    "episode.fields": ("id", "title", "state", "types"),
    "episode.memo.fields": ("at", "text"),
    "episode.number.fields": ("id", "value", "checked", "public"),
    "episode.ask.fields": ("q", "a", "at", "done"),
    "episode.arrange.fields": ("state", "asked", "made", "by", "decided"),
    "episode.answers_from.fields": ("text", "from", "at", "by"),
    "piece.fields": ("id", "slot", "text", "state", "numbers", "ai_draft", "updated"),
    "view.fields": ("id", "title", "state"),
    "me.fields": ("checked",),
    "fields": ("form", "id", "state", "company", "posting", "q_no", "question", "limit", "limit_unit", "count_rule", "types", "frame",
               "episodes", "slots", "versions", "checks", "followups", "updated"),
    "slot.fields": ("key", "label", "source", "piece", "piece_updated", "text", "edited", "ai_draft", "para"),
    "posting.fields": ("company", "title", "deadline", "text", "analysis", "updated"),
    "posting.analysis.fields": ("by", "at", "requirements", "opinion"),
    "posting.requirement.fields": ("kind", "text", "mine", "episodes", "state"),
    "posting.opinion.fields": ("text", "basis", "confidence", "changes"),
    "company.fields": ("name", "facts", "updated"),
    "company.fact.fields": ("part", "fact", "source", "date", "checked", "by"),
}
CONTEXT_KINDS = ("company", "have", "weak", "gap")   # 쓰는 칸 옆에 보이는 것의 갈래(조립본.json 의 posting.context)
VERSION_KEYS = ("at", "note", "text", "chars")
# 고르는 칸에서 값이 비어 왔을 때의 기본값은 양식에 적힌 첫 값이다. 아래 칸만은 "아직 모른다"는 끝 값이다
LAST_IS_DEFAULT = ("checked", "count_rule")
NOW_WORD = "지금"            # 달을 적는 칸에서 "아직 하고 있다"는 뜻으로 받는 말

UNKNOWN_RE = re.compile(r"^\[?\s*확인 필요\s*\]?$")          # 확인하지 못한 사실에 붙이는 표시(약속 4장)
MONTH_RE = re.compile(r"^\d{4}-(?:0[1-9]|1[0-2])$")
STAMP_RE = re.compile(r"^\d{4}-\d{2}-\d{2}(?: \d{2}:\d{2}(?::\d{2})?)?$")
CONTROL_RE = re.compile(r"[\x00-\x1f\x7f]")
WORD_RE = re.compile(r"[0-9A-Za-z가-힣]+")                   # 문항과 역량 낱말을 견줄 때의 낱말(자소서 완성 방의 맞는 경험)

_THREADS = threading.RLock()
_HELD = threading.local()


class ExpError(Exception):
    """읽거나 쓰지 못했다. code 는 짧은 영어 이름, status 는 서버가 돌려줄 상태 코드, extra 는 응답에 함께 싣는 것."""
    STATUS = {"not_found": 404, "changed": 409, "piece_in_use": 409, "episode_in_use": 409, "exists": 409, "bad_form": 500, "bad_file": 500,
              "clash": 409, "project_gone": 409, "has_words": 409, "fetch_failed": 502}

    def __init__(self, code, message, **extra):
        super().__init__(message)
        self.code, self.message, self.extra = code, message, extra
        self.status = self.STATUS.get(code, 400)


def nfc(s):
    return unicodedata.normalize("NFC", s) if isinstance(s, str) else s


def short(v) -> str:
    s = json.dumps(v, ensure_ascii=False)
    return s if len(s) <= 30 else s[:27] + "…"


def blank(v) -> bool:
    """칸이 비었는가. 빈 글, 빈 목록, 그리고 '확인 필요' 표시만 적힌 칸은 빈 것으로 본다."""
    if v is None:
        return True
    if isinstance(v, str):
        s = v.strip()
        return not s or bool(UNKNOWN_RE.match(s))
    if isinstance(v, (list, dict)):
        return not v
    return False


def public_numbers(forms, ep) -> list:
    """AI에 보낼 수 있는 일화의 숫자 줄(빈 값과 '쓰지 않음'을 뺀다). 거르는 기준의 하나뿐인 자리다."""
    hidden = forms.number_publics[-1]
    return [n for n in ep.get("numbers") or [] if not blank(n.get("value")) and n.get("public") != hidden]


def file_hash(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def dumps(doc) -> str:
    return json.dumps(doc, ensure_ascii=False, indent=1) + "\n"


def body(doc) -> dict:
    """문서에서 도구가 찍는 판과 날짜를 뺀 것(내용이 바뀌었는지 견줄 때 쓴다)."""
    return {k: v for k, v in doc.items() if k not in ("form", "updated")}


def tail_number(id_, prefix):
    """번호가 prefix 로 시작하고 나머지가 숫자면 그 숫자, 아니면 None."""
    if isinstance(id_, str) and id_.startswith(prefix) and id_[len(prefix):].isdigit():
        return int(id_[len(prefix):])
    return None


def _read_json(path):
    with open(path, encoding="utf-8") as f:
        return json.load(f)


# ---------------------------------------------------------------- 양식

def _choices(field, section, form):
    """고르는 칸에서 고를 수 있는 값(양식에 적힌 차례). 찾지 못하면 None.

    찾는 차례: 칸의 choices → choices_from 이 가리키는 목록(같은 묶음, 없으면 양식 맨 위) → 같은 묶음의 "<key>s"
    (예: slot → slots, len → lens). 목록의 항목이 묶음이면 그 key 를 값으로 본다. 상태 칸은 양식 맨 위의 states 다.
    """
    if not isinstance(form, dict):
        return None
    if field.get("kind") == "state":
        got = form.get("states")
    elif isinstance(field.get("choices"), list):
        got = field["choices"]
    else:
        name = field.get("choices_from") or (str(field.get("key")) + "s")
        got = section.get(name) if isinstance(section, dict) and isinstance(section.get(name), list) else form.get(name)
    if not isinstance(got, list) or not got:
        return None
    out = [x.get("key") if isinstance(x, dict) else x for x in got]
    return out if all(isinstance(x, str) and x for x in out) else None


def form_problems(exp, draft, frames, types) -> list:
    """양식 세 가지와 문항 유형 사전의 틀린 곳. [(파일 이름, 까닭)]. 비어 있으면 쓸 수 있는 양식이다."""
    out = []

    def bad(name, msg):
        out.append((FORM_NAMES.get(name, name), msg))

    def strs(v, least=1):
        return isinstance(v, list) and len(v) >= least and all(isinstance(x, str) and x for x in v)

    def pattern(name, d, key, where):
        try:
            re.compile(d[key])
        except (re.error, KeyError, TypeError):
            bad(name, "%s: %s 가 없거나 정규식이 틀렸다" % (where, key))

    def part(name, d, key, where):
        v = d.get(key) if isinstance(d, dict) else None
        if not isinstance(v, dict):
            bad(name, "%s: %s 묶음이 없다" % (where, key))
            return None
        return v

    def text(name, d, key, where):
        if not isinstance(d.get(key), str) or not d[key]:
            bad(name, "%s: %s 가 없다" % (where, key))

    type_names = []
    if not isinstance(types, dict) or not isinstance(types.get("types"), list) or not types["types"]:
        bad("types", "types 목록이 없다")
    else:
        for t in types["types"]:
            if not isinstance(t, dict) or not isinstance(t.get("name"), str) or not t["name"]:
                bad("types", "types 에 name 이 없는 항목이 있다")
                continue
            type_names.append(t["name"])
            try:
                re.compile("|".join(t.get("patterns") or []))
            except (re.error, TypeError):
                bad("types", "%s: patterns 의 정규식이 틀렸다" % t["name"])
        if types.get("default") not in type_names:
            bad("types", "default 가 types 에 없다")

    needs, uses = [], []
    if isinstance(exp, dict):
        needs = [n.get("name") for n in exp.get("needs") or [] if isinstance(n, dict)]
        uses = [u.get("key") for u in exp.get("uses") or [] if isinstance(u, dict)]

    def fields(name, items, where, section, form):
        if not isinstance(items, list) or not items:
            bad(name, "%s: 칸 목록이 없다" % where)
            return
        seen = set()
        for i, f in enumerate(items):
            if not isinstance(f, dict) or not isinstance(f.get("key"), str) or not f["key"]:
                bad(name, "%s[%d]: key 가 없다" % (where, i))
                continue
            errs = []
            if f["key"] in seen:
                errs.append("key 가 겹친다")
            seen.add(f["key"])
            if not isinstance(f.get("label"), str) or not f["label"]:
                errs.append("label 이 없다")
            if f.get("kind") not in KINDS:
                errs.append("kind 는 %s 가운데 하나여야 한다" % ", ".join(KINDS))
            if f.get("need") not in needs:
                errs.append("need 는 %s 가운데 하나여야 한다" % " · ".join(str(n) for n in needs))
            if any(u not in uses for u in f.get("use") or []):
                errs.append("use 에 uses 에 없는 값이 있다")
            if f.get("kind") == "tags" and f.get("values_from") != TYPES_FROM:
                errs.append("values_from 은 %s 만 쓸 수 있다" % TYPES_FROM)
            if f.get("kind") in ("choice", "state") and _choices(f, section, form) is None:
                errs.append("고를 값의 목록을 찾지 못했다(choices, choices_from, 또는 같은 묶음의 '<key>s')")
            if f.get("kind") == "rows" and where == "view.fields" and not strs(f.get("row")):
                errs.append("row(한 줄에 적는 칸 이름들)가 없다")
            for e in errs:
                bad(name, "%s.%s: %s" % (where, f["key"], e))
        lack = [k for k in USED_KEYS.get(where, ()) if k not in seen]
        if lack:
            bad(name, "%s: 도구가 쓰는 칸이 없다: %s" % (where, ", ".join(lack)))

    piece_keys, sources = [], []
    if not isinstance(exp, dict):
        bad("exp", "묶음({…})이 아니다")
    else:
        text("exp", exp, "version", "맨 위")
        if not strs(exp.get("states"), 2):
            bad("exp", "states 는 값이 둘 이상인 목록이어야 한다(첫 값이 처음 상태, 끝 값이 확정)")
        if not strs(needs, 2):
            bad("exp", "needs 에 이름이 둘 이상 있어야 한다(첫째가 꼭, 둘째가 권장)")
        if not strs(uses):
            bad("exp", "uses 에 key 가 있어야 한다")
        p, e, pc, me, v = [part("exp", exp, k, "맨 위") for k in ("project", "episode", "piece", "me", "view")]
        if p:
            pattern("exp", p, "id_pattern", "project")
            fields("exp", p.get("fields"), "project.fields", p, exp)
            fields("exp", p.get("summary"), "project.summary", p, exp)
            for k in ("artifact", "source"):
                sub = part("exp", p, k, "project")
                if sub:
                    fields("exp", sub.get("fields"), "project.%s.fields" % k, sub, exp)
                    if k == "artifact":
                        text("exp", sub, "id_prefix", "project.artifact")
        if e:
            pattern("exp", e, "id_pattern", "episode")
            fields("exp", e.get("fields"), "episode.fields", e, exp)
            fields("exp", e.get("record"), "episode.record", e, exp)
            for k in ("seed", "memo", "number", "ask", "followup") + EPISODE_ONES:
                sub = part("exp", e, k, "episode")
                if not sub:
                    continue
                fields("exp", sub.get("fields"), "episode.%s.fields" % k, sub, exp)
                if k == "number":
                    text("exp", sub, "id_prefix", "episode.number")
                    if not strs(sub.get("checks"), 2) or not strs(sub.get("publics"), 2):
                        bad("exp", "episode.number: checks 와 publics 는 값이 둘 이상이어야 한다(checks 의 첫 값이 확인된 것, publics 의 끝 값이 쓰지 않는 것)")
                else:
                    text("exp", sub, "label", "episode." + k)
                if k == "arrange" and (not strs(sub.get("states"), 5)):
                    bad("exp", "episode.arrange.states 는 없음 · 요청함 · 초안 옴 · 받음 · 버림의 차례로 값이 다섯이어야 한다")
            # 예전 글에서 옮긴 답의 표시(answers_from)와 AI가 붙임(ai_made). 도구만 쓴다
            af = part("exp", e, "answers_from", "episode")
            if af:
                fields("exp", af.get("fields"), "episode.answers_from.fields", af, exp)
                for k in ("label", "edited", "cut_after"):
                    text("exp", af, k, "episode.answers_from")
                if isinstance(af.get("min_chars"), bool) or not isinstance(af.get("min_chars"), int) or af["min_chars"] < 1:
                    bad("exp", "episode.answers_from.min_chars 는 1 이상의 정수여야 한다(옮겨 넣는 글 조각의 가장 짧은 글자 수)")
            am = part("exp", e, "ai_made", "episode")
            if am:
                text("exp", am, "label", "episode.ai_made")
                ai_keys = [f.get("key") for f in e.get("fields") or [] if isinstance(f, dict) and f.get("who") == "AI"]
                if not strs(am.get("keys")) or any(k not in ai_keys for k in am["keys"]):
                    bad("exp", "episode.ai_made.keys 는 에피소드의 칸 가운데 AI가 채우는 칸(who: AI)의 이름 목록이어야 한다")
            # 받으면 옮겨 가는 자리(to)는 에피소드의 칸이나 기록의 칸이어야 한다
            targets = set(f.get("key") for f in (e.get("fields") or []) + (e.get("record") or []) if isinstance(f, dict))
            for k in ("answers", "arranged"):
                for f in (e.get(k) or {}).get("fields") or []:
                    if isinstance(f, dict) and "to" in f and (not strs(f.get("to")) or any(t not in targets for t in f["to"])):
                        bad("exp", "episode.%s.fields.%s: to 는 에피소드나 기록의 칸 이름 목록이어야 한다" % (k, f.get("key")))
        if pc:
            pattern("exp", pc, "id_pattern", "piece")
            text("exp", pc, "label", "piece")
            slots = pc.get("slots")
            if not isinstance(slots, list) or not slots or any(not isinstance(s, dict) or not isinstance(s.get("key"), str)
                                                               or not isinstance(s.get("label"), str) for s in slots):
                bad("exp", "piece.slots: key 와 label 이 있는 칸 목록이어야 한다")
            else:
                piece_keys = [s["key"] for s in slots]
            if not strs(pc.get("lens")) or not strs(pc.get("states"), 2):
                bad("exp", "piece: lens 와 states 가 있어야 한다(states 의 끝 값이 확정)")
            fields("exp", pc.get("fields"), "piece.fields", pc, exp)
            for f in ((e or {}).get("arranged") or {}).get("fields") or []:
                if isinstance(f, dict) and "piece" in f and f["piece"] not in piece_keys:
                    bad("exp", "episode.arranged.fields.%s: piece 는 조각의 칸(%s) 가운데 하나여야 한다" % (f.get("key"), " · ".join(piece_keys)))
        for name, sub in (("me", me), ("view", v)):
            if not sub:
                continue
            text("exp", sub, "label", name)
            if not isinstance(sub.get("file"), str) or not re.fullmatch(re.escape(EXP_DIR) + r"/[^/\\.][^/\\]*\.json", sub["file"]):
                bad("exp", "%s.file 은 %s/<이름>.json 이어야 한다" % (name, EXP_DIR))
            fields("exp", sub.get("fields"), name + ".fields", sub, exp)
        if me:
            keys = [f.get("key") for f in me.get("fields") or [] if isinstance(f, dict)]
            lists = me.get("lists")
            if not isinstance(lists, list) or not lists:
                bad("exp", "me.lists 가 없다")
            else:
                for lst in lists:
                    if not isinstance(lst, dict) or not isinstance(lst.get("key"), str) or not isinstance(lst.get("label"), str) \
                            or not strs(lst.get("fields")) or any(k not in keys for k in lst["fields"]):
                        bad("exp", "me.lists: 묶음마다 key, label 과, me.fields 에 있는 칸 이름의 목록(fields)이 있어야 한다")
        if v:
            pattern("exp", v, "id_pattern", "view")

    if not isinstance(draft, dict):
        bad("draft", "묶음({…})이 아니다")
    else:
        text("draft", draft, "version", "맨 위")
        if not strs(draft.get("states"), 2):
            bad("draft", "states 는 값이 둘 이상인 목록이어야 한다")
        pattern("draft", draft, "folder_pattern", "맨 위")
        pattern("draft", draft, "file_pattern", "맨 위")
        if not strs(draft.get("count_rules"), 3):
            bad("draft", "count_rules 는 공백 포함 · 공백 제외 · 미확인의 차례로 값이 셋이어야 한다")
        if not strs(draft.get("limit_units"), 2):
            bad("draft", "limit_units 는 자 · byte 의 차례로 값이 둘이어야 한다")
        if not strs(draft.get("results")):
            bad("draft", "results 가 없다")
        fields("draft", draft.get("fields"), "fields", draft, draft)
        slot = part("draft", draft, "slot", "맨 위")
        if slot:
            if not strs(slot.get("sources"), 2):
                bad("draft", "slot.sources 는 새로 쓴 글 · 써 둔 조각의 차례로 값이 둘이어야 한다")
            else:
                sources = slot["sources"]
            fields("draft", slot.get("fields"), "slot.fields", slot, draft)
        for k in DRAFT_ROWS.values():
            if not strs(draft.get(k)):
                bad("draft", "%s(한 줄에 적는 칸 이름들)가 없다" % k)
        if strs(draft.get("version_row")) and any(k not in draft["version_row"] for k in VERSION_KEYS):
            bad("draft", "version_row 에 %s 가 있어야 한다" % ", ".join(VERSION_KEYS))
        # 공고와 회사 한 장(양식 0.5부터. 없는 양식이면 이 기능을 쓰지 않는다)
        ps = draft.get("posting")
        if ps is not None:
            if not isinstance(ps, dict):
                bad("draft", "posting 은 묶음이어야 한다")
            else:
                text("draft", ps, "label", "posting")
                pf = ps.get("file")
                if not isinstance(pf, str) or not re.fullmatch(r"[^/\\.][^/\\]*\.json", pf):
                    bad("draft", "posting.file 은 <이름>.json 이어야 한다")
                else:
                    try:
                        if re.fullmatch(draft.get("file_pattern") or "(?!)", pf[:-len(".json")]):
                            bad("draft", "posting.file 의 이름이 문항 파일의 무늬(file_pattern)와 겹친다")
                    except (re.error, TypeError):
                        pass
                fields("draft", ps.get("fields"), "posting.fields", ps, draft)
                an = part("draft", ps, "analysis", "posting")
                if an:
                    text("draft", an, "label", "posting.analysis")
                    fields("draft", an.get("fields"), "posting.analysis.fields", an, draft)
                    rq = part("draft", an, "requirement", "posting.analysis")
                    if rq:
                        if not strs(rq.get("kinds")) or not strs(rq.get("states"), 3):
                            bad("draft", "posting.analysis.requirement: kinds 와 states(있음 · 약함 · 빈칸의 차례)가 있어야 한다")
                        fields("draft", rq.get("fields"), "posting.requirement.fields", rq, draft)
                    op = part("draft", an, "opinion", "posting.analysis")
                    if op:
                        text("draft", op, "label", "posting.analysis.opinion")
                        if not strs(op.get("confidences"), 2):
                            bad("draft", "posting.analysis.opinion.confidences 는 값이 둘 이상이어야 한다")
                        fields("draft", op.get("fields"), "posting.opinion.fields", op, draft)
                cx = part("draft", ps, "context", "posting")
                if cx:
                    if isinstance(cx.get("max"), bool) or not isinstance(cx.get("max"), int) or cx["max"] < 1:
                        bad("draft", "posting.context.max 는 1 이상의 정수여야 한다")
                    br = cx.get("by_role")
                    if not isinstance(br, dict) or any(not strs(v) or any(x not in CONTEXT_KINDS for x in v) for v in br.values()):
                        bad("draft", "posting.context.by_role 은 {칸의 role: [%s 가운데]} 이어야 한다" % " · ".join(CONTEXT_KINDS))
                    kinds = ((an or {}).get("requirement") or {}).get("kinds") or []
                    if "need_episodes" in cx and (not isinstance(cx["need_episodes"], list) or any(x not in CONTEXT_KINDS for x in cx["need_episodes"])):
                        bad("draft", "posting.context.need_episodes 는 [%s 가운데] 이어야 한다" % " · ".join(CONTEXT_KINDS))
                    for k in ("gap_kinds", "kind_order"):
                        if k in cx and (not strs(cx[k]) or any(x not in kinds for x in cx[k])):
                            bad("draft", "posting.context.%s 는 요건의 갈래(kinds) 가운데 값의 목록이어야 한다" % k)
        cs = draft.get("company")
        if cs is not None:
            if not isinstance(cs, dict):
                bad("draft", "company 는 묶음이어야 한다")
            else:
                text("draft", cs, "label", "company")
                if not isinstance(cs.get("dir"), str) or not re.fullmatch(r"[^/\\.][^/\\]*", cs["dir"]) or cs["dir"] in (EXP_DIR, DRAFT_DIR):
                    bad("draft", "company.dir 은 경험/ · 작성/ 이 아닌 폴더 이름 하나여야 한다")
                if not isinstance(cs.get("file"), str) or not re.fullmatch(r"[^/\\.][^/\\]*\.json", cs["file"]):
                    bad("draft", "company.file 은 <이름>.json 이어야 한다")
                pattern("draft", cs, "name_pattern", "company")
                if not strs(cs.get("parts")) or not strs(cs.get("checks"), 2):
                    bad("draft", "company: parts 와 checks(받음 · 확인 필요의 차례)가 있어야 한다")
                fields("draft", cs.get("fields"), "company.fields", cs, draft)
                ft = part("draft", cs, "fact", "company")
                if ft:
                    fields("draft", ft.get("fields"), "company.fact.fields", cs, draft)


    if not isinstance(frames, dict) or not isinstance(frames.get("frames"), list) or not frames["frames"]:
        bad("frames", "frames 목록이 없다")
    else:
        text("frames", frames, "version", "맨 위")
        names, covered = set(), {}
        for i, f in enumerate(frames["frames"]):
            if not isinstance(f, dict) or not isinstance(f.get("name"), str) or not f["name"] or "@" in f["name"]:
                bad("frames", "frames[%d]: name 이 없거나 @ 가 들어 있다" % i)
                continue
            if f["name"] in names:
                bad("frames", "틀 이름이 겹친다: %s" % f["name"])
            names.add(f["name"])
            for t in f.get("types") or []:
                if type_names and t not in type_names:
                    bad("frames", "%s: 사전에 없는 문항 유형이다: %s" % (f["name"], short(t)))
                if t in covered:
                    bad("frames", "문항 유형 %s 이 두 틀(%s, %s)에 있다" % (short(t), covered[t], f["name"]))
                covered.setdefault(t, f["name"])
            slots = f.get("slots")
            if not isinstance(slots, list) or not slots:
                bad("frames", "%s: slots 가 없다" % f["name"])
                continue
            keys = set()
            for s in slots:
                if not isinstance(s, dict) or not isinstance(s.get("key"), str) or not s["key"] or not isinstance(s.get("label"), str):
                    bad("frames", "%s: key 와 label 이 없는 칸이 있다" % f["name"])
                    continue
                if s["key"] in keys:
                    bad("frames", "%s: 칸의 key 가 겹친다: %s" % (f["name"], s["key"]))
                keys.add(s["key"])
                if sources and s.get("source") not in sources:
                    bad("frames", "%s.%s: source 는 %s 가운데 하나여야 한다" % (f["name"], s["key"], " · ".join(sources)))
                if sources and s.get("source") == sources[1] and piece_keys and s.get("piece") not in piece_keys:
                    bad("frames", "%s.%s: piece 는 조각의 칸(%s) 가운데 하나여야 한다" % (f["name"], s["key"], " · ".join(piece_keys)))
        for t in type_names:
            if t not in covered:
                bad("frames", "문항 유형 %s 에 맞는 틀이 없다" % t)
    return out


def flat_text(text):
    """글의 빈칸(줄 바꿈 포함)을 빈칸 하나로 줄인 글과, 줄이 바뀐 바로 뒤의 자리들. (글, {자리})"""
    out, breaks, space, newline = [], set(), False, False
    for ch in nfc(text or ""):
        if ch.isspace():
            space = True
            newline = newline or ch in "\n\r\u2028\u2029"
            continue
        if space and out:
            out.append(" ")
        if newline and out:
            breaks.add(len(out))
        space = newline = False
        out.append(ch)
    return "".join(out), breaks


def cut_ok(flat, breaks, i, j, cuts) -> bool:
    """flat[i:j] 가 문장이나 마디의 경계에서 잘렸는가. 앞은 글의 처음, 줄의 처음, 또는 cuts 의 글자 바로 뒤여야 하고,
    뒤는 글의 끝, 줄의 끝, cuts 의 글자로 끝나거나 cuts 의 글자 바로 앞이어야 한다(사이의 빈칸은 본다)."""
    if i > 0 and i not in breaks:
        before = flat[:i].rstrip()
        if before and before[-1] not in cuts:
            return False
    if j < len(flat):
        after = flat[j:].lstrip()
        line_end = j in breaks or (flat[j] == " " and (j + 1) in breaks)
        if not (flat[j - 1] in cuts or line_end or (after and after[0] in cuts)):
            return False
    return True


class Notes(list):
    """문서를 양식에 맞춰 보며 찾은 것. (갈래, 자리, 까닭). 갈래는 bad(양식과 다르다) · loose(도구가 맞출 수 있다: 빠진 칸, 차례)."""

    def bad(self, where, msg):
        self.append(("bad", where, msg))

    def loose(self, where, msg="칸이 없다"):
        self.append(("loose", where, msg))

    def of(self, kind) -> list:
        return ["%s: %s" % (w, m) if w else m for k, w, m in self if k == kind]


class Forms:
    """양식 세 가지와 문항 유형 사전. 틀린 곳이 없는 것만 받는다(form_problems)."""

    def __init__(self, exp, draft, frames, types):
        self.exp, self.draft, self.frames, self.types = exp, draft, frames, types
        self.version, self.draft_version, self.frames_version = exp["version"], draft["version"], frames["version"]
        self.needs = [n["name"] for n in exp["needs"]]
        self.must, self.should = self.needs[0], self.needs[1]
        self.states = list(exp["states"])
        self.type_names = [t["name"] for t in types["types"]]
        self.type_default = types["default"]
        self.type_rules = [(t["name"], re.compile("|".join(t["patterns"]))) for t in types["types"] if t.get("patterns")]
        p, e, pc, v = exp["project"], exp["episode"], exp["piece"], exp["view"]
        self.project_re, self.episode_re = re.compile(p["id_pattern"]), re.compile(e["id_pattern"])
        self.piece_re, self.view_re = re.compile(pc["id_pattern"]), re.compile(v["id_pattern"])
        self.folder_re, self.file_re = re.compile(draft["folder_pattern"]), re.compile(draft["file_pattern"])
        self.number_prefix, self.artifact_prefix = e["number"]["id_prefix"], p["artifact"]["id_prefix"]
        self.piece_slots = [s["key"] for s in pc["slots"]]
        self.piece_states = list(pc["states"])               # 끝 값이 확정
        self.arrange_states = list(e["arrange"]["states"])   # 없음 · 요청함 · 초안 옴 · 받음 · 버림의 차례
        self.answer_keys = [f["key"] for f in e["answers"]["fields"]]
        self.from_min, self.from_cuts = e["answers_from"]["min_chars"], e["answers_from"]["cut_after"]
        self.ai_keys = list(e["ai_made"]["keys"])
        self.checks = list(e["number"]["checks"])            # 첫 값이 확인된 것
        self.number_publics = list(e["number"]["publics"])   # 끝 값이 쓰지 않는 것
        self.src_new, self.src_piece = draft["slot"]["sources"][0], draft["slot"]["sources"][1]
        self.count_rules = list(draft["count_rules"])        # 공백 포함 · 공백 제외 · 미확인의 차례
        self.limit_units = list(draft["limit_units"])        # 자 · byte 의 차례
        self.me_file, self.views_file = exp["me"]["file"], v["file"]
        ps, cs = draft.get("posting"), draft.get("company")       # 양식 0.5부터(없으면 공고와 회사 한 장을 쓰지 않는다)
        self.posting = ps if isinstance(ps, dict) else None
        self.company = cs if isinstance(cs, dict) else None
        self.posting_stem = self.posting["file"][:-len(".json")] if self.posting else None
        self.req_states = list(self.posting["analysis"]["requirement"]["states"]) if self.posting else []   # 있음 · 약함 · 빈칸
        self.company_re = re.compile(self.company["name_pattern"]) if self.company else None
        self.company_dir = self.company["dir"] if self.company else None
        self.fact_checks = list(self.company["checks"]) if self.company else []     # 첫 값이 받음, 끝 값이 확인 필요

    # ----- 값 하나

    def _default(self, f, choices):
        if "default" in f:
            return f["default"]
        if not choices:
            return None
        return choices[-1] if f["key"] in LAST_IS_DEFAULT else choices[0]

    def _stamp(self, v, at, N):
        if v is None or v == "":
            return None
        if not isinstance(v, str) or not STAMP_RE.match(v):
            N.bad(at, "날짜는 YYYY-MM-DD 로 적는다(때는 YYYY-MM-DD HH:MM)")
        return v

    def _value(self, f, v, at, N, section, form):
        kind = f["kind"]
        if kind == "free":
            return v
        if kind in ("line", "text"):
            if v is None:
                return ""
            if not isinstance(v, str):
                N.bad(at, "글이어야 한다")
            return v
        if kind == "month":
            if v is None:
                return ""
            if not isinstance(v, str):
                N.bad(at, "글이어야 한다")
            elif v.strip() and not (MONTH_RE.match(v) or v == NOW_WORD or UNKNOWN_RE.match(v.strip())):
                N.bad(at, "달은 YYYY-MM 으로 적는다(하고 있으면 '%s', 모르면 비워 둔다)" % NOW_WORD)
            return v
        if kind == "date":
            return self._stamp(v, at, N)
        if kind in ("list", "tags"):
            if v is None:
                return []
            if not isinstance(v, list) or any(not isinstance(x, str) for x in v):
                N.bad(at, "글의 목록([…])이어야 한다")
                return []
            if kind == "tags":
                for x in v:
                    if x not in self.type_names:
                        N.bad(at, "사전(%s)에 없는 값이다: %s" % (TYPES_FROM, short(x)))
            return list(v)
        if kind in ("choice", "state"):
            choices = _choices(f, section, form) or []
            if v is None:
                return self._default(f, choices) if (kind == "state" or f.get("need") == self.must) else None
            if not isinstance(v, str) or v not in choices:
                N.bad(at, "%s 가운데 하나여야 한다(지금: %s)" % (" · ".join(choices), short(v)))
            return v
        if kind == "flag":
            if v is None:
                return False
            if not isinstance(v, bool):
                N.bad(at, "true 나 false 여야 한다")
            return v
        if kind == "number":
            if v is None:
                return None
            if isinstance(v, bool) or not isinstance(v, int) or v < 0:
                N.bad(at, "0 이상의 정수여야 한다")
            return v
        if kind == "id":
            if v is None or v == "":
                return None
            if not isinstance(v, str):
                N.bad(at, "번호는 글이어야 한다")
            return v
        if v is None:                     # rows, memos: 줄의 모양은 부르는 쪽에서 본다
            return []
        if not isinstance(v, list):
            N.bad(at, "목록([…])이어야 한다")
            return []
        return v

    def _fields(self, fields, obj, where, N, section, form, also=()):
        """obj 를 칸 목록대로 맞춘다: 양식의 차례로 놓고, 빠진 칸은 빈 값으로 채운다. 양식에 없는 칸은 알린다."""
        given = isinstance(obj, dict)
        if not given:
            N.bad(where, "묶음({…})이어야 한다")
            obj = {}
        out = {}
        for f in fields:
            k = f["key"]
            at = "%s.%s" % (where, k) if where else k
            if given and k not in obj:
                N.loose(at)
            out[k] = self._value(f, obj.get(k), at, N, section, form)
        for k in obj:
            if k not in out and k not in also:
                N.bad("%s.%s" % (where, k) if where else str(k), "양식에 없는 칸이다")
        return out

    def _rows(self, fields, rows, where, N, section, form):
        if rows is None:
            return []
        if not isinstance(rows, list):
            N.bad(where, "목록([…])이어야 한다")
            return []
        return [self._fields(fields, r, "%s[%d]" % (where, i), N, section, form) for i, r in enumerate(rows, 1)]

    def _row_fields(self, f) -> list:
        """rows 칸(내 생각의 근거)의 한 줄에 적는 칸들. 양식에는 이름만 있어서 checked 는 숫자의 확인과 같은 값으로 본다."""
        return [{"key": k, "kind": "choice", "choices": self.checks, "need": self.must} if k == "checked"
                else {"key": k, "kind": "text", "need": self.needs[-1]} for k in f.get("row") or []]

    # ----- 문서 하나를 양식에 맞추기

    def fit_project(self, doc, N):
        p = self.exp["project"]
        if not isinstance(doc, dict):
            N.bad("", "문서가 묶음({…})이 아니다")
            return None
        for k in ("form",) + PROJECT_PARTS + ("updated",):
            if k not in doc:
                N.loose(k)
        out = {"form": doc.get("form") if isinstance(doc.get("form"), str) else None}
        out.update(self._fields(p["fields"], doc, "", N, p, self.exp, also=("form", "updated") + PROJECT_PARTS))
        out["summary"] = self._fields(p["summary"], doc.get("summary") or {}, "summary", N, p, self.exp)
        out["artifacts"] = self._rows(p["artifact"]["fields"], doc.get("artifacts"), "artifacts", N, p["artifact"], self.exp)
        out["sources"] = self._rows(p["source"]["fields"], doc.get("sources"), "sources", N, p["source"], self.exp)
        eps = doc.get("episodes")
        if eps is not None and not isinstance(eps, list):
            N.bad("episodes", "목록([…])이어야 한다")
            eps = []
        out["episodes"] = [self.fit_episode(e, i, N) for i, e in enumerate(eps or [], 1)]
        out["updated"] = self._stamp(doc.get("updated"), "updated", N)
        return out

    def fit_episode(self, e, i, N):
        ep = self.exp["episode"]
        where = e["id"] if isinstance(e, dict) and isinstance(e.get("id"), str) and e["id"] else "episodes[%d]" % i
        if isinstance(e, dict):
            for k in EPISODE_PARTS:
                if k not in e:
                    N.loose("%s.%s" % (where, k))
        out = self._fields(ep["fields"], e, where, N, ep, self.exp, also=EPISODE_PARTS)
        e = e if isinstance(e, dict) else {}
        for key in EPISODE_PARTS:
            at = "%s.%s" % (where, key)
            if key == "record":
                out[key] = self._fields(ep["record"], e.get(key) or {}, at, N, ep, self.exp)
            elif key in EPISODE_ONES:
                out[key] = self._fields(ep[key]["fields"], e.get(key) or {}, at, N, ep[key], self.exp)
            elif key == "pieces":
                out[key] = self._rows(self.exp["piece"]["fields"], e.get(key), at, N, self.exp["piece"], self.exp)
            elif key == "answers_from":
                out[key] = self._fit_from(e.get(key), at, N)
            elif key == "ai_made":
                out[key] = self._fit_ai(e.get(key), at, N)
            else:
                sub = ep[EPISODE_ROWS[key]]
                out[key] = self._rows(sub["fields"], e.get(key), at, N, sub, self.exp)
        return out

    def _fit_from(self, v, where, N) -> dict:
        """예전 글에서 옮긴 답의 표시. {물음 key: {text, from, at, by}} 를 물음의 차례로 맞춘다."""
        if v is None:
            return {}
        if not isinstance(v, dict):
            N.bad(where, "묶음({…})이어야 한다")
            return {}
        sub = self.exp["episode"]["answers_from"]
        out = dict((k, self._fields(sub["fields"], v[k], "%s.%s" % (where, k), N, sub, self.exp)) for k in self.answer_keys if k in v)
        for k in v:
            if k not in self.answer_keys:
                N.bad("%s.%s" % (where, k), "물음에 없는 key 다")
        return out

    def _fit_ai(self, v, where, N) -> dict:
        """AI가 붙인 값의 그때 모습. {에피소드의 칸 key: 값} 을 양식의 차례로 맞춘다."""
        if v is None:
            return {}
        if not isinstance(v, dict):
            N.bad(where, "묶음({…})이어야 한다")
            return {}
        ep = self.exp["episode"]
        by = dict((f["key"], f) for f in ep["fields"])
        out = dict((k, self._value(by[k], v[k], "%s.%s" % (where, k), N, ep, self.exp)) for k in self.ai_keys if k in v)
        for k in v:
            if k not in self.ai_keys:
                N.bad("%s.%s" % (where, k), "AI가 붙임으로 적을 수 없는 칸이다")
        return out

    def fit_me(self, doc, N):
        me = self.exp["me"]
        if not isinstance(doc, dict):
            N.bad("", "문서가 묶음({…})이 아니다")
            return None
        by = {f["key"]: f for f in me["fields"]}
        keys = [lst["key"] for lst in me["lists"]]
        for k in ["form"] + keys + ["updated"]:
            if k not in doc:
                N.loose(k)
        for k in doc:
            if k not in keys and k not in ("form", "updated"):
                N.bad(str(k), "양식에 없는 칸이다")
        out = {"form": doc.get("form") if isinstance(doc.get("form"), str) else None}
        for lst in me["lists"]:
            out[lst["key"]] = self._rows([by[k] for k in lst["fields"]], doc.get(lst["key"]), lst["key"], N, me, self.exp)
        out["updated"] = self._stamp(doc.get("updated"), "updated", N)
        return out

    def fit_views(self, doc, N):
        v, memo = self.exp["view"], self.exp["episode"]["memo"]
        if not isinstance(doc, dict):
            N.bad("", "문서가 묶음({…})이 아니다")
            return None
        for k in ("form", "views", "updated"):
            if k not in doc:
                N.loose(k)
        for k in doc:
            if k not in ("form", "views", "updated"):
                N.bad(str(k), "양식에 없는 칸이다")
        rows = doc.get("views")
        if rows is not None and not isinstance(rows, list):
            N.bad("views", "목록([…])이어야 한다")
            rows = []
        views = []
        for i, row in enumerate(rows or [], 1):
            at = row["id"] if isinstance(row, dict) and isinstance(row.get("id"), str) and row["id"] else "views[%d]" % i
            one = self._fields(v["fields"], row, at, N, v, self.exp)
            for f in v["fields"]:
                if f["kind"] == "memos":
                    one[f["key"]] = self._rows(memo["fields"], one[f["key"]], "%s.%s" % (at, f["key"]), N, memo, self.exp)
                elif f["kind"] == "rows":
                    one[f["key"]] = self._rows(self._row_fields(f), one[f["key"]], "%s.%s" % (at, f["key"]), N, v, self.exp)
            views.append(one)
        return {"form": doc.get("form") if isinstance(doc.get("form"), str) else None, "views": views,
                "updated": self._stamp(doc.get("updated"), "updated", N)}

    def fit_draft(self, doc, N):
        d = self.draft
        if not isinstance(doc, dict):
            N.bad("", "문서가 묶음({…})이 아니다")
            return None
        out = self._fields(d["fields"], doc, "", N, d, d)
        out["slots"] = self._rows(d["slot"]["fields"], out["slots"], "slots", N, d["slot"], d)
        for key, row in DRAFT_ROWS.items():
            out[key] = self._rows([{"key": k, "kind": "free"} for k in d[row]], out[key], key, N, d, d)
        for s in out["slots"]:
            s["piece"] = s["piece"] or None           # 조각이 없는 칸은 빈 글이 아니라 null 로 둔다
        return self.shape_draft(out, N)

    def fit_posting(self, doc, N):
        P = self.posting
        if P is None:
            N.bad("", "이 양식에는 공고(posting) 묶음이 없다")
            return None
        if not isinstance(doc, dict):
            N.bad("", "문서가 묶음({…})이 아니다")
            return None
        if "form" not in doc:
            N.loose("form")
        out = {"form": doc.get("form") if isinstance(doc.get("form"), str) else None}
        out.update(self._fields(P["fields"], doc, "", N, P, self.draft, also=("form",)))
        out["analysis"] = self._fit_analysis(out.get("analysis"), N)
        return out

    def _fit_analysis(self, a, N):
        if a is None or a == "" or a == {}:
            return None
        A = self.posting["analysis"]
        R, O = A["requirement"], A["opinion"]
        out = self._fields(A["fields"], a, "analysis", N, A, self.draft)
        out["requirements"] = self._rows(R["fields"], out.get("requirements"), "analysis.requirements", N, R, self.draft)
        op = out.get("opinion")
        out["opinion"] = None if op is None or op == "" or op == {} else self._fields(O["fields"], op, "analysis.opinion", N, O, self.draft)
        return out

    def fit_company(self, doc, N):
        C = self.company
        if C is None:
            N.bad("", "이 양식에는 회사 한 장(company) 묶음이 없다")
            return None
        if not isinstance(doc, dict):
            N.bad("", "문서가 묶음({…})이 아니다")
            return None
        if "form" not in doc:
            N.loose("form")
        out = {"form": doc.get("form") if isinstance(doc.get("form"), str) else None}
        out.update(self._fields(C["fields"], doc, "", N, C, self.draft, also=("form",)))
        out["facts"] = self._rows(C["fact"]["fields"], out.get("facts"), "facts", N, C, self.draft)
        return out

    def shape_draft(self, doc, N):
        """조립본의 칸을 조립 틀에 맞춘다: 틀의 차례로 놓고, 빠진 칸은 빈 칸으로 채우고, 칸 이름을 틀에서 옮긴다."""
        frame = self.frame_of(doc["frame"])
        if frame is None:
            N.bad("frame", "조립 틀에 없는 이름이다: %s" % short(doc["frame"]))
            return doc
        by, order = {}, [fs["key"] for fs in frame["slots"]]
        for s in doc["slots"]:
            if s["key"] not in order:
                N.bad("slots", "조립 틀(%s)에 없는 칸이다: %s" % (frame["name"], short(s["key"])))
            elif s["key"] in by:
                N.bad("slots", "같은 칸이 두 번 있다: %s" % s["key"])
            else:
                by[s["key"]] = s
        if [s["key"] for s in doc["slots"] if s["key"] in by] != [k for k in order if k in by]:
            N.loose("slots", "칸의 차례가 조립 틀과 다르다")
        slots = []
        for fs in frame["slots"]:
            s = by.get(fs["key"])
            if s is None:
                N.loose("slots.%s" % fs["key"])
                s = self.empty_slot(fs)
            elif s["label"] != fs["label"]:
                N.loose("slots.%s.label" % fs["key"], "칸 이름이 조립 틀과 다르다")
                s["label"] = fs["label"]
            slots.append(s)
        doc["slots"] = slots
        for s in slots:
            at = "slots.%s" % s["key"]
            if s["source"] == self.src_piece:
                if not s["piece"]:
                    N.bad(at, "써 둔 조각에서 온 칸인데 조각 번호가 없다")
                elif not self.piece_re.fullmatch(s["piece"]):
                    N.bad(at, "조각 번호의 모양이 틀렸다: %s" % short(s["piece"]))
            elif s["piece"] or s["piece_updated"]:
                N.loose(at, "새로 쓴 글인데 조각 번호가 남아 있다")
                s["piece"], s["piece_updated"] = None, None
        return doc

    # ----- 조립 틀과 문항 유형

    def frame_of(self, tag):
        """조립본의 frame("경험형@0.1")이 가리키는 틀. 없으면 None."""
        name = tag.split("@")[0] if isinstance(tag, str) else None
        return next((f for f in self.frames["frames"] if f["name"] == name), None)

    def frame_for(self, types):
        """문항 유형의 첫 값에 맞는 틀. 없으면 기본 유형의 틀, 그것도 없으면 첫 틀."""
        for t in list(types[:1]) + [self.type_default]:
            for f in self.frames["frames"]:
                if t in (f.get("types") or []):
                    return f
        return self.frames["frames"][0]

    def frame_tag(self, frame) -> str:
        return "%s@%s" % (frame["name"], self.frames_version)

    def empty_slot(self, fs, para=False) -> dict:
        d = self.draft
        row = self._fields(d["slot"]["fields"], {}, "", Notes(), d["slot"], d)
        row.update(key=fs["key"], label=fs["label"], source=self.src_new, piece=None, piece_updated=None, para=para)
        return row

    def classify(self, question) -> list:
        """문항 글에 문항 유형을 단다(사전의 낱말 규칙. 계측기가 합격 글에 다는 것과 같은 규칙이다)."""
        if not question:
            return [self.type_default]
        return [name for name, rx in self.type_rules if rx.search(question)] or [self.type_default]

    def split_questions(self, text) -> list:
        """붙여 넣은 여러 문항을 나누고 글자 수 · 단위 · 세는 법 · 추천 유형을 붙인다."""
        return split_questions(text, self)

    def blank_doc(self, kind) -> dict:
        if kind == "me":
            return dict([("form", self.version)] + [(lst["key"], []) for lst in self.exp["me"]["lists"]] + [("updated", None)])
        if kind in ("posting", "company"):
            sec = self.posting if kind == "posting" else self.company
            out = {"form": self.draft_version}
            out.update(self._fields(sec["fields"], {}, "", Notes(), sec, self.draft))
            if kind == "posting":
                out["analysis"] = None
            return out
        return {"form": self.version, "views": [], "updated": None}

    def make_id(self, regex, stem, n):
        """무늬에 맞는 번호를 만든다(P01 처럼 자릿수를 채워야 하는 것과 E1 처럼 그대로 적는 것을 무늬로 가린다)."""
        for width in (1, 2, 3):
            got = "%s%0*d" % (stem, width, n)
            if regex is None or regex.fullmatch(got):
                return got
        raise ExpError("bad", "번호를 더 붙일 수 없다(%s 다음 번호가 무늬에 맞지 않는다)" % stem)


# 문항 여러 개 붙여 넣기(지원서 한 장): 붙여 넣은 글을 문항으로 나누는 규칙은 이 한 곳에 둔다.
# ① 번호로 시작하는 줄(1. / 1) / (1) / [1] / Q1. / 문항 1. / 1번. / ①)이 있으면 번호 줄마다 문항을 나눈다.
# ② 번호 줄이 없으면 빈 줄로 나누고, 글자 수 표시만 따로 떨어진 줄은 앞 문항에 붙인다.
# ③ 각 문항에서 '(500자)', '500자 이내', '공백 제외 700자', '1,000byte' 같은 글자 수 · 단위 · 세는 법을 찾는다.
Q_NUM_RE = re.compile(
    r"^[ \t]*(?:"
    r"(?:문항\s*|Q\s*)\d{1,2}\s*[.):\-]?\s*"
    r"|\d{1,2}\s*번\s*[.):\-]?\s*"
    r"|[(\[]\s*\d{1,2}\s*[)\]]\s*"
    r"|\d{1,2}\s*[.)](?:\s+|(?=[^\d\s])|$)"
    r"|[①-⑳]\s*"
    r")",
    re.IGNORECASE,
)
Q_LIMIT_RE = re.compile(
    r"(?:(?:최소\s*)?(?:\d{1,2},\d{3}|\d{2,5})\s*(?:글자|자|bytes?|바이트)?\s*[~\-–—]\s*)?"
    r"(?:최대\s*)?"
    r"(?P<num>\d{1,2},\d{3}|\d{2,5})\s*(?P<unit>글자|자|bytes?|바이트)"
    r"(?:\s*(?:이내|이하|미만|제한|까지|안팎|내외|기준))?",
    re.IGNORECASE,
)
Q_RULE_NO_SPACE_RE = re.compile(r"(?:공백|띄어쓰기)\s*(?:제외|미포함|빼고)")
Q_RULE_WITH_SPACE_RE = re.compile(r"(?:공백|띄어쓰기)\s*(?:포함|넣고)")
Q_ONLY_LIMIT_RE = re.compile(
    r"^[ \t]*[(\[</\-·•※]*\s*(?:(?:공백|띄어쓰기)\s*(?:포함|제외|미포함|넣고|빼고)\s*[,/·:\-]?\s*)?"
    r"(?:(?:최소\s*)?(?:\d{1,2},\d{3}|\d{2,5})\s*(?:글자|자|bytes?|바이트)?\s*[~\-–—]\s*)?"
    r"(?:최대\s*)?(?:\d{1,2},\d{3}|\d{2,5})\s*(?:글자|자|bytes?|바이트)"
    r"(?:\s*(?:이내|이하|미만|제한|까지|안팎|내외|기준))?"
    r"(?:\s*[,/·:\-]?\s*(?:공백|띄어쓰기)\s*(?:포함|제외|미포함|넣고|빼고))?"
    r"\s*[)\]>]*[ \t]*$",
    re.IGNORECASE,
)


def _extract_limit(text: str, units, rules):
    """문항 글 하나에서 글자 수 제한 · 단위 · 세는 법을 뽑는다."""
    limit, unit = None, None
    matches = list(Q_LIMIT_RE.finditer(text))
    for m in reversed(matches):
        try:
            n = int(m.group("num").replace(",", ""))
        except ValueError:
            continue
        if 50 <= n < 100000:
            limit = n
            raw_u = m.group("unit").lower()
            unit = units[1] if (raw_u.startswith("byte") or raw_u == "바이트") and len(units) > 1 else units[0]
            break
    if Q_RULE_NO_SPACE_RE.search(text) and len(rules) > 1:
        rule = rules[1]
    elif Q_RULE_WITH_SPACE_RE.search(text):
        rule = rules[0]
    else:
        rule = rules[-1]
    return limit, unit, rule


def split_questions(text, forms=None) -> list:
    """여러 문항을 한꺼번에 붙여 넣은 글을 문항마다 나눈다.

    돌려주는 것: [{"question", "limit", "limit_unit", "count_rule", "types"}]
    """
    if not isinstance(text, str):
        return []
    raw = nfc(text).replace("\r\n", "\n").replace("\r", "\n").strip()
    if not raw:
        return []
    units = list(forms.limit_units) if forms is not None else ["자", "byte"]
    rules = list(forms.count_rules) if forms is not None else ["공백 포함", "공백 제외", "미확인"]
    lines = raw.split("\n")
    blocks = []
    if any(Q_NUM_RE.match(ln) for ln in lines if ln.strip()):
        cur = None
        for ln in lines:
            if not ln.strip():
                continue
            if Q_NUM_RE.match(ln):
                if cur:
                    blocks.append(cur)
                rest = Q_NUM_RE.sub("", ln, count=1).strip()
                cur = [rest] if rest else []
            else:
                if cur is None:
                    cur = []
                cur.append(ln.strip())
        if cur:
            blocks.append(cur)
    else:
        parts = [p.strip() for p in re.split(r"\n[ \t]*\n+", raw) if p.strip()]
        if len(parts) == 1:
            non_empty = [ln.strip() for ln in parts[0].split("\n") if ln.strip()]
            with_limit = [ln for ln in non_empty if Q_LIMIT_RE.search(ln) and not Q_ONLY_LIMIT_RE.match(ln)]
            if len(non_empty) >= 2 and len(with_limit) >= 2:
                for ln in non_empty:
                    if Q_ONLY_LIMIT_RE.match(ln) and blocks:
                        blocks[-1].append(ln)
                    else:
                        blocks.append([ln])
            else:
                blocks.append(non_empty)
        else:
            for p in parts:
                plines = [ln.strip() for ln in p.split("\n") if ln.strip()]
                if len(plines) == 1 and Q_ONLY_LIMIT_RE.match(plines[0]) and blocks:
                    blocks[-1].append(plines[0])
                elif plines:
                    blocks.append(plines)
    out = []
    for b in blocks:
        qtext = "\n".join(b).strip()
        if not qtext:
            continue
        limit, unit, rule = _extract_limit(qtext, units, rules)
        types = forms.classify(qtext) if forms is not None else []
        out.append({"question": qtext, "limit": limit, "limit_unit": unit if limit else None, "count_rule": rule, "types": types})
    return out


def read_forms(paths) -> Forms:
    data = {}
    for name, path in paths.items():
        try:
            data[name] = _read_json(path)
        except OSError as e:
            raise ExpError("bad_form", "양식 파일을 읽지 못했다: %s (%s)" % (path.name, e.strerror or e))
        except ValueError as e:
            raise ExpError("bad_form", "양식 파일이 JSON 이 아니다: %s (%s)" % (path.name, e))
    bad = form_problems(data["exp"], data["draft"], data["frames"], data["types"])
    if bad:
        raise ExpError("bad_form", "양식이 틀렸다: " + "; ".join("%s %s" % b for b in bad[:MAX_SHOWN]), problems=["%s %s" % b for b in bad])
    return Forms(data["exp"], data["draft"], data["frames"], data["types"])


# ---------------------------------------------------------------- 작업 폴더

class Ref:
    """문서 하나의 자리. kind 는 project · me · views · draft · posting · company,
    key 는 번호(P01, me, views, <폴더>/Q1, <폴더>/공고, 대상/<회사>), file 은 작업 폴더에서 본 자리."""
    __slots__ = ("kind", "key", "path", "file")

    def __init__(self, kind, key, path, file):
        self.kind, self.key, self.path, self.file = kind, key, path, file

    @property
    def md(self):
        return self.path.with_suffix(".md")

    @property
    def md_file(self):
        return self.file[:-len(".json")] + ".md"


class Snapshot:
    """경험과 조립본을 한 번에 읽은 것(양식에 맞춘 모양). 읽지 못한 파일은 errors 에 적고 건너뛴다."""

    def __init__(self):
        self.projects, self.drafts, self.errors = {}, {}, {}
        self.postings, self.companies = {}, {}          # 폴더 → 공고, 회사 이름 → 회사 한 장
        self.mtimes = {}                                # (종류, 번호) → 파일을 고친 때(유닉스 초)
        self.me = self.views = None
        self.episodes, self.pieces = {}, {}             # 에피소드 번호 → 에피소드, 조각 번호 → (에피소드, 조각)
        self.used_pieces, self.used_episodes = {}, {}   # 번호 → 쓰인 조립본들

    def index(self, forms):
        self.episodes, self.pieces, self.used_pieces, self.used_episodes = {}, {}, {}, {}
        for doc in self.projects.values():
            for ep in doc["episodes"]:
                if ep["id"]:
                    self.episodes[ep["id"]] = ep
                for pc in ep["pieces"]:
                    if pc["id"]:
                        self.pieces[pc["id"]] = (ep, pc)
        for key, doc in self.drafts.items():
            eps = list(doc["episodes"])
            for s in doc["slots"]:
                if s["source"] == forms.src_piece and s["piece"]:
                    self.used_pieces.setdefault(s["piece"], [])
                    if key not in self.used_pieces[s["piece"]]:
                        self.used_pieces[s["piece"]].append(key)
                    hit = self.pieces.get(s["piece"])
                    if hit and hit[0]["id"] not in eps:
                        eps.append(hit[0]["id"])
            for eid in eps:
                self.used_episodes.setdefault(eid, [])
                if key not in self.used_episodes[eid]:
                    self.used_episodes[eid].append(key)
        return self


def stamp_time(name):
    """앞 내용 파일 이름(20261125-114200 또는 20261125-114200_02)의 때. 모양이 다르면 None."""
    m = HIST_RE.match(name[:-5] if name.endswith(".json") else name)
    if not m:
        return None
    try:
        return datetime.datetime.strptime(m.group(1), "%Y%m%d-%H%M%S")
    except ValueError:
        return None


def thin_history(names, now) -> list:
    """남길 앞 내용 파일 이름(오래된 것부터). 최근 30분은 60개까지 다 남기고, 그보다 오래된 것은 이틀까지 한 시간에 하나,
    그 뒤는 하루에 하나(그 때 안에서 가장 늦은 것)를 남긴다. 모두 HISTORY_KEEP 개까지. 모양을 모르는 이름은 건드리지 않는다."""
    rows, odd = [], []
    for n in names:
        t = stamp_time(n)
        (odd.append(n) if t is None else rows.append((t, n)))
    rows.sort()
    keep, recent, buckets = [], 0, set()
    for t, n in reversed(rows):
        age = (now - t).total_seconds()
        if age <= HISTORY_RECENT and recent < HISTORY_RECENT_MAX:
            recent += 1
            keep.append(n)
            continue
        b = t.strftime("%Y%m%d%H") if age <= HISTORY_DAYS * 86400 else t.strftime("%Y%m%d")
        if b not in buckets:
            buckets.add(b)
            keep.append(n)
    return sorted(keep[:HISTORY_KEEP]) + odd


class Workspace:
    """작업 폴더 하나. 양식과 사전은 작업 폴더에 있으면 그것을, 없으면 이 도구가 든 폴더(엔진)의 것을 쓴다.

    작업 폴더가 금고(tools/vault.py 의 표시가 있는 폴더)이면 분석 통계와 패턴 카드도 금고에 없을 때 엔진의 것을 쓴다.
    모범 글의 분석은 아직 엔진 폴더에 있기 때문이다(약속 1-2). 연습 폴더는 금고가 아니므로 예전처럼 제 것만 본다.
    """

    def __init__(self, root=None, home=HOME, clock=None):
        self.home = pathlib.Path(home)
        self.root = pathlib.Path(root) if root else self.home
        self.clock = clock or datetime.datetime.now
        self._forms = self._forms_key = None
        self._stats = self._stats_key = None
        self._cards = self._cards_key = None
        self._inbox_sha = {}

    @property
    def is_vault(self) -> bool:
        return vault.is_vault(self.root)

    def _analysis_base(self, rel) -> pathlib.Path:
        """분석 파일(rel)을 읽을 폴더. 작업 폴더에 있으면 그곳, 금고인데 없으면 엔진."""
        if (self.root / rel).exists() or not self.is_vault:
            return self.root
        return self.home

    # ----- 때

    def today(self) -> str:
        return self.clock().strftime("%Y-%m-%d")

    def now_stamp(self) -> str:
        return self.clock().strftime("%Y-%m-%d %H:%M")

    # ----- 양식과 통계

    def form_paths(self) -> dict:
        base = self.root if (self.root / FORM_DIR / FORM_FILES["exp"]).exists() else self.home
        out = {name: base / FORM_DIR / file for name, file in FORM_FILES.items()}
        types = self.root / TYPES_FROM
        out["types"] = types if types.exists() else self.home / TYPES_FROM
        return out

    def own_forms(self) -> bool:
        """이 작업 폴더에 양식이 있는가(없으면 도구가 든 폴더의 양식을 빌려 쓴다)."""
        return any((self.root / FORM_DIR / file).exists() for file in FORM_FILES.values())

    @property
    def forms(self) -> Forms:
        paths = self.form_paths()
        key = tuple((str(p), p.stat().st_mtime_ns if p.exists() else None) for p in paths.values())
        if self._forms is None or key != self._forms_key:
            self._forms, self._forms_key = read_forms(paths), key
        return self._forms

    def stats(self):
        """분석 통계(분석/통계.json). 없거나 읽히지 않으면 None."""
        path = self._analysis_base(STATS_FILE) / STATS_FILE
        try:
            key = path.stat().st_mtime_ns
        except OSError:
            self._stats = self._stats_key = None
            return None
        if key != self._stats_key:
            try:
                self._stats = _read_json(path)
            except (OSError, ValueError):
                self._stats = None
            self._stats_key = key
        return self._stats if isinstance(self._stats, dict) else None

    def cards(self):
        """패턴 카드와 그 조리법: (분석/패턴카드.jsonl 의 카드 목록, 방법/양식/패턴카드.json). 하나라도 없거나 읽히지 않으면 None.

        조리법은 작업 폴더에 있으면 그것을, 없으면 이 도구가 든 폴더의 것을 쓴다(양식과 같다). 파일이 바뀌면 다시 읽는다.
        """
        K = exp_gauge.cards_module()
        base = self.root if (self.root / K.FORM).exists() else self.home
        data = self._analysis_base(K.OUT)
        try:
            out, form = (data / K.OUT).stat(), (base / K.FORM).stat()
            key = (out.st_mtime_ns, out.st_size, str(data), str(base), form.st_mtime_ns, form.st_size)
        except OSError:
            self._cards = self._cards_key = None
            return None
        if key != self._cards_key:
            try:
                self._cards = (K.load(data), K.load_form(base))
            except K.CardError:
                self._cards = None
            self._cards_key = key
        return self._cards

    # ----- 자리

    def ref(self, key) -> Ref:
        """번호나 이름으로 문서의 자리를 찾는다. 양식의 무늬에 맞지 않거나 경험/ 과 작성/ 밖을 가리키면 멈춘다."""
        F = self.forms
        key = nfc(key)
        if not isinstance(key, str) or not key or CONTROL_RE.search(key):
            raise ExpError("bad_id", "번호나 이름이 틀렸다")
        if key in ("me", pathlib.PurePosixPath(F.me_file).stem):
            kind, key, file = "me", "me", F.me_file
        elif key in ("views", pathlib.PurePosixPath(F.views_file).stem):
            kind, key, file = "views", "views", F.views_file
        elif F.project_re.fullmatch(key):
            kind, file = "project", "%s/%s.json" % (EXP_DIR, key)
        elif F.company is not None and key.startswith(F.company_dir + "/"):
            name = key[len(F.company_dir) + 1:]
            if not F.company_re.fullmatch(name) or name != name.strip():
                raise ExpError("bad_id", "회사 이름이 틀렸다. / 와 \\ 를 쓸 수 없고 . 으로 시작할 수 없다")
            kind, file = "company", "%s/%s/%s" % (F.company_dir, name, F.company["file"])
        elif F.posting is not None and "/" in key and key.rpartition("/")[2] == F.posting_stem:
            folder = key.rpartition("/")[0]
            if not F.folder_re.fullmatch(folder) or folder != folder.strip():
                raise ExpError("bad_id", "지원서 폴더의 이름이 틀렸다. <회사>_<공고>/%s 처럼 적는다" % F.posting_stem)
            kind, file = "posting", "%s/%s/%s" % (DRAFT_DIR, folder, F.posting["file"])
        elif "/" in key:
            folder, _, name = key.rpartition("/")
            if not F.folder_re.fullmatch(folder) or not F.file_re.fullmatch(name) or folder != folder.strip():
                raise ExpError("bad_id", "조립본의 이름이 틀렸다. <회사>_<공고>/Q1 처럼 적는다")
            kind, file = "draft", "%s/%s/%s.json" % (DRAFT_DIR, folder, name)
        else:
            raise ExpError("bad_id", "그런 번호는 없다. 프로젝트는 P01, 조립본은 <회사>_<공고>/Q1 처럼 적는다")
        path = self.root.joinpath(*file.split("/"))
        base = (self.root / {"draft": DRAFT_DIR, "posting": DRAFT_DIR, "company": F.company_dir}.get(kind, EXP_DIR)).resolve()
        try:
            path.resolve().relative_to(base)
        except (ValueError, OSError):
            raise ExpError("bad_id", "작업 폴더의 %s/ 밖을 가리킨다" % base.name)
        return Ref(kind, key, path, file)

    def project_ids(self) -> list:
        d = self.root / EXP_DIR
        if not d.is_dir():
            return []
        return sorted(p.stem for p in d.glob("*.json") if p.is_file() and self.forms.project_re.fullmatch(p.stem))

    def draft_keys(self) -> list:
        """조립본의 번호들("<폴더>/Q1"). 폴더 이름, 문항 번호의 차례다."""
        d, F, out = self.root / DRAFT_DIR, self.forms, []
        if d.is_dir():
            for sub in d.iterdir():
                name = nfc(sub.name)
                if not sub.is_dir() or not F.folder_re.fullmatch(name):
                    continue
                out += [(name, f.stem) for f in sub.glob("*.json") if f.is_file() and F.file_re.fullmatch(f.stem)]
        out.sort(key=lambda k: (k[0], int(re.sub(r"\D", "", k[1]) or 0), k[1]))
        return ["%s/%s" % k for k in out]

    def posting_keys(self) -> list:
        """공고가 있는 지원서 폴더의 공고 번호들("<폴더>/공고")."""
        F = self.forms
        d = self.root / DRAFT_DIR
        if F.posting is None or not d.is_dir():
            return []
        out = [nfc(sub.name) for sub in d.iterdir() if sub.is_dir() and F.folder_re.fullmatch(nfc(sub.name)) and (sub / F.posting["file"]).is_file()]
        return ["%s/%s" % (f, F.posting_stem) for f in sorted(out)]

    def company_keys(self) -> list:
        """회사 한 장이 있는 회사의 번호들("대상/<회사>")."""
        F = self.forms
        if F.company is None or not (self.root / F.company_dir).is_dir():
            return []
        out = [nfc(sub.name) for sub in (self.root / F.company_dir).iterdir()
               if sub.is_dir() and F.company_re.fullmatch(nfc(sub.name)) and (sub / F.company["file"]).is_file()]
        return ["%s/%s" % (F.company_dir, n) for n in sorted(out)]

    # ----- 잠금 (서버의 여러 요청과, 같은 때에 도는 에이전트가 같은 파일을 함께 쓰지 않게)

    @contextlib.contextmanager
    def lock(self):
        depth = getattr(_HELD, "depth", 0)
        if depth:                                   # 이미 잡고 있다
            yield
            return
        with _THREADS:
            name = "jaso-exp-%s.lock" % hashlib.sha1(str(self.root.resolve()).encode("utf-8")).hexdigest()[:16]
            lock_path = os.path.join(tempfile.gettempdir(), name)
            with osutil.file_lock(lock_path):
                _HELD.depth = 1
                try:
                    yield
                finally:
                    _HELD.depth = 0

    # ----- 읽기

    def _current(self, ref):
        """지금 파일. (문서, hash, 바이트). 파일이 없으면 (None, None, None)."""
        try:
            data = ref.path.read_bytes()
        except FileNotFoundError:
            return None, None, None
        except OSError as e:
            raise ExpError("bad_file", "%s 을 읽지 못했다: %s" % (ref.file, e.strerror or e))
        try:
            return json.loads(data.decode("utf-8")), file_hash(data), data
        except (ValueError, UnicodeDecodeError) as e:
            raise ExpError("bad_file", "%s 이 깨졌다(JSON 이 아니다): %s" % (ref.file, e), file=ref.file)

    def _fit(self, kind, raw, N):
        F = self.forms
        return {"project": F.fit_project, "me": F.fit_me, "views": F.fit_views, "draft": F.fit_draft,
                "posting": F.fit_posting, "company": F.fit_company}[kind](raw, N)

    def load_raw(self, key):
        """파일에 적힌 그대로의 문서와 hash(양식에 맞추지 않는다. 양식과 달라 load 가 안 되는 파일을 고칠 때 쓴다)."""
        ref = key if isinstance(key, Ref) else self.ref(key)
        raw, h, _ = self._current(ref)
        if raw is None:
            raise ExpError("not_found", "그런 문서가 없다: %s" % ref.file)
        return raw, h

    def load(self, key):
        """문서와 hash 를 돌려준다. 문서는 양식에 맞춘 모양이다(빠진 칸은 빈 값). 양식과 다른 파일이면 멈춘다."""
        ref = key if isinstance(key, Ref) else self.ref(key)
        raw, h, _ = self._current(ref)
        if raw is None:
            if ref.kind in ("me", "views", "posting", "company"):
                return self.forms.blank_doc(ref.kind), None
            raise ExpError("not_found", "그런 문서가 없다: %s" % ref.file)
        N = Notes()
        doc = self._fit(ref.kind, raw, N)
        bad = N.of("bad")
        if doc is not None and ref.kind in ("project", "draft") and doc["id"] not in (None, ref.key):
            bad.append("문서의 번호(%s)가 파일 이름과 다르다" % short(doc["id"]))
        if bad:
            more = " 밖에 %d곳" % (len(bad) - MAX_SHOWN) if len(bad) > MAX_SHOWN else ""
            raise ExpError("bad_file", "%s 이 양식과 다르다: %s%s. python3 tools/jaso.py exp check 로 본다"
                           % (ref.file, "; ".join(bad[:MAX_SHOWN]), more), problems=bad, file=ref.file)
        return doc, h

    def snapshot(self) -> Snapshot:
        snap = Snapshot()
        for kind, keys in (("project", self.project_ids()), ("draft", self.draft_keys()), ("me", ["me"]), ("views", ["views"]),
                           ("posting", self.posting_keys()), ("company", self.company_keys())):
            for key in keys:
                ref = self.ref(key)
                if kind in ("me", "views") and not ref.path.exists():
                    continue
                try:
                    doc, _ = self.load(ref)
                except ExpError as e:
                    snap.errors[ref.file] = e.message
                    continue
                if kind == "project":
                    snap.projects[key] = doc
                    try:
                        snap.mtimes[("project", key)] = ref.path.stat().st_mtime
                    except OSError:
                        pass
                elif kind == "draft":
                    snap.drafts[key] = doc
                    try:
                        snap.mtimes[("draft", key)] = ref.path.stat().st_mtime
                    except OSError:
                        pass
                elif kind == "posting":
                    snap.postings[key.rpartition("/")[0]] = doc
                elif kind == "company":
                    snap.companies[key.partition("/")[2]] = doc
                else:
                    setattr(snap, kind, doc)
        return snap.index(self.forms)

    # ----- 채움 정도와 모자란 것

    @staticmethod
    def _empty(f, value) -> bool:
        """칸이 비었는가. 고르는 칸과 예·아니오 칸은 늘 값이 있으므로 빈 것으로 치지 않는다."""
        return f.get("kind") not in ("choice", "state", "flag") and blank(value)

    @staticmethod
    def _counted(f) -> bool:
        """채움 정도에 세는 칸인가. 번호와 상태, 고르는 칸, 예·아니오 칸은 늘 값이 있어서 채울 칸으로 세지 않는다."""
        return f.get("kind") not in ("id", "state", "choice", "flag")

    def _fill(self, groups) -> dict:
        """꼭 칸과 권장 칸이 얼마나 찼는가. {"must": [찬 수, 전체], "should": [찬 수, 전체]}

        사용자가 채우는 칸만 센다(_counted). 그래서 전체에서 찬 수를 뺀 값이 비어 있는 칸의 수(…_missing)와 같다.
        """
        F = self.forms
        out = {"must": [0, 0], "should": [0, 0]}
        for fields, obj in groups:
            for f in fields:
                name = "must" if f.get("need") == F.must else "should" if f.get("need") == F.should else None
                if name and self._counted(f):
                    out[name][1] += 1
                    out[name][0] += not self._empty(f, obj.get(f["key"]))
        return out

    def project_fill(self, doc) -> dict:
        p = self.forms.exp["project"]
        return self._fill([(p["fields"], doc), (p["summary"], doc["summary"])])

    def episode_fill(self, ep) -> dict:
        """에피소드의 채움 정도. 숫자 줄도 센다: 줄마다 꼭 칸들과 '확인'(확인됐거나 쓰지 않기로 했으면 찬 것).

        세는 법이 episode_missing 과 같아서, 꼭 칸의 전체에서 찬 수를 뺀 값이 모자란 것의 수다
        (화면의 왼쪽 목록과 상태 줄이 같은 수를 말한다).
        """
        F, e = self.forms, self.forms.exp["episode"]
        out = self._fill([(e["fields"], ep), (e["record"], ep["record"])] + [(e["number"]["fields"], row) for row in ep["numbers"]])
        for row in ep["numbers"]:
            out["must"][1] += 1
            out["must"][0] += row.get("checked") == F.checks[0] or row.get("public") == F.number_publics[-1]
        return out

    def project_missing(self, doc) -> list:
        F = self.forms
        return [f["key"] for f in F.exp["project"]["fields"] if f.get("need") == F.must and self._empty(f, doc.get(f["key"]))]

    def episode_missing(self, ep) -> list:
        """에피소드의 모자란 것: 비어 있는 꼭 칸의 key, 그리고 숫자 줄마다 비어 있는 꼭 칸("N1.basis")과 확인이 안 된 것("N1.checked").

        이것이 비어 있어야 끝 상태(확정)로 바꿀 수 있다. 쓰지 않기로 한 숫자(써도 되나의 끝 값)는 확인이 안 돼 있어도 된다.
        """
        F, e = self.forms, self.forms.exp["episode"]
        out = [f["key"] for f in e["fields"] if f.get("need") == F.must and self._empty(f, ep.get(f["key"]))]
        out += [f["key"] for f in e["record"] if f.get("need") == F.must and self._empty(f, ep["record"].get(f["key"]))]
        for i, row in enumerate(ep["numbers"], 1):
            rid = row.get("id") or "%s%d" % (F.number_prefix, i)
            out += ["%s.%s" % (rid, f["key"]) for f in e["number"]["fields"] if f.get("need") == F.must and self._empty(f, row.get(f["key"]))]
            if row.get("checked") != F.checks[0] and row.get("public") != F.number_publics[-1]:
                out.append("%s.checked" % rid)
        return out

    def cover(self, snap) -> list:
        """문항 유형마다 그 유형으로 답할 수 있는 에피소드의 수(전체, 확정, 조각이 있는 것)와 합격 글의 답변 수."""
        F, stats = self.forms, self.stats()
        groups = ((stats or {}).get("groups") or {}).get(exp_gauge.SET_TYPES) or {}
        out = []
        for t in F.type_names:
            eps = [ep for ep in snap.episodes.values() if t in ep["types"]]
            out.append({"type": t, "episodes": len(eps), "fixed": sum(1 for ep in eps if ep["state"] == F.states[-1]),
                        "with_pieces": sum(1 for ep in eps if any(not blank(pc["text"]) for pc in ep["pieces"])),
                        "corpus_answers": (groups.get(t) or {}).get("questions") if stats else None})
        return out

    # ----- 조립본: 완성 글, 오래된 칸, 숫자

    def final_text(self, doc) -> str:
        """칸의 글을 차례대로 이은 완성 글(양식의 join 규칙).

        빈 칸은 건너뛴다. 소제목 칸의 글은 한 줄로 따로 두고(그 다음 글은 줄을 바꿔 시작한다), para 가 참인 칸은
        줄을 바꿔 새 문단으로 시작하며, 나머지는 빈칸 하나로 잇는다. 칸의 글 앞뒤의 빈칸과 줄바꿈은 떼고 잇는다.
        """
        frame = self.forms.frame_of(doc.get("frame")) or {}
        subtitle = set(fs["key"] for fs in frame.get("slots") or [] if fs.get("role") == SUBTITLE_ROLE)
        out, after_subtitle = "", False
        for s in doc["slots"]:
            t = exp_gauge.clean(s["text"]).strip()
            if not t:
                continue
            out = t if not out else out + ("\n" if after_subtitle or s["para"] else " ") + t
            after_subtitle = s["key"] in subtitle
        return out

    def used_count(self, doc, text) -> int:
        """제한과 견줄 글자 수: 단위가 byte 면 바이트, 세는 법이 공백 제외면 빈칸을 빼고 센다."""
        F = self.forms
        return exp_gauge.used_count(text, by_bytes=doc.get("limit_unit") == F.limit_units[1], no_space=doc.get("count_rule") == F.count_rules[1])

    def final_of(self, doc) -> dict:
        text = self.final_text(doc)
        c = exp_gauge.char_counts(text)
        return {"text": text, "chars": {k: c[k] for k in ("with_space", "no_space", "bytes")}}

    def stale_slots(self, doc, snap) -> list:
        """오래된 칸: 써 둔 조각을 넣은 뒤에 그 조각이 고쳐졌고, 칸을 손으로 고치지 않았다.

        넣을 때 적어 둔 조각의 고친 날이 조각의 지금 고친 날보다 앞이면 오래된 것이다. 같은 날 고친 조각도 잡으려고,
        손으로 고치지 않은 칸의 글이 조각의 지금 글과 다르면 그것도 오래된 것으로 본다.
        """
        out = []
        for s in doc["slots"]:
            hit = snap.pieces.get(s["piece"]) if s["source"] == self.forms.src_piece and not s["edited"] else None
            if not hit:
                continue
            piece = hit[1]
            if (s["piece_updated"] or "")[:10] < (piece["updated"] or "")[:10] or s["text"].strip() != piece["text"].strip():
                out.append(s["key"])
        return out

    def draft_episodes(self, doc, snap) -> list:
        """조립본이 쓰는 에피소드의 번호: 고른 에피소드와, 칸에 넣은 조각이 든 에피소드."""
        out = [e for e in doc["episodes"]]
        for s in doc["slots"]:
            hit = snap.pieces.get(s["piece"]) if s["source"] == self.forms.src_piece else None
            if hit and hit[0]["id"] not in out:
                out.append(hit[0]["id"])
        return out

    def number_check(self, doc, snap, text=None) -> dict:
        """완성 글의 숫자를 고른 에피소드의 숫자와 근거에 견준다.

        known 은 기록에 있는 숫자 글들, unknown 은 글에 나왔는데 기록에 없는 숫자, unchecked 는 기록에는 있지만 확인이 안 된 숫자,
        barred 는 쓰지 않기로 한 숫자다.
        """
        F = self.forms
        text = self.final_text(doc) if text is None else text
        rows = [(eid, row) for eid in self.draft_episodes(doc, snap) if eid in snap.episodes for row in snap.episodes[eid]["numbers"]]
        known = [row["value"] for _, row in rows if not blank(row["value"])]
        _, unknown = exp_gauge.number_report(text, known)
        found = exp_gauge.find_numbers(text)
        unchecked, barred = [], []
        for eid, row in rows:
            ks = exp_gauge.known_numbers([row["value"]])
            if not ks or not any(exp_gauge.same_number(n, k) for n in found for k in ks):
                continue
            name = "%s (%s %s)" % (" ".join(row["value"].split()), eid, row["id"])
            if row["public"] == F.number_publics[-1]:
                barred.append(name)
            elif row["checked"] != F.checks[0]:
                unchecked.append(name)
        return {"known": known, "unknown": unknown, "unchecked": unchecked, "barred": barred}

    def empty_slots(self, doc) -> list:
        """비어 있는 칸의 key(조립 틀에서 쓰지 않아도 된다고 한 칸은 뺀다)."""
        frame = self.forms.frame_of(doc.get("frame")) or {}
        optional = set(fs["key"] for fs in frame.get("slots") or [] if fs.get("optional"))
        return [s["key"] for s in doc["slots"] if not s["text"].strip() and s["key"] not in optional]

    def draft_missing(self, doc, snap, text=None) -> list:
        """조립본을 끝 상태(확정)로 바꾸기에 모자란 것(양식의 confirm 에 적힌 문턱). 화면에 그대로 보일 짧은 말로 돌려준다.

        기록에 없는 숫자는 막지 않는다. 회사 사실처럼 경험 밖에서 온 숫자일 수 있어서다(점검에서 따로 알린다).
        """
        F = self.forms
        text = self.final_text(doc) if text is None else text
        labels = dict((s["key"], s["label"]) for s in doc["slots"])
        out = []
        empty = self.empty_slots(doc)
        if empty:
            out.append("비어 있는 칸(%s)" % ", ".join(labels.get(k) or k for k in empty))
        if doc.get("limit"):
            if doc.get("count_rule") == F.count_rules[-1]:
                out.append("글자 수를 세는 법 %s" % F.count_rules[-1])
            else:
                used = self.used_count(doc, text)
                if used > doc["limit"]:
                    out.append("글자 수 %d / %d%s" % (used, doc["limit"], doc.get("limit_unit") or ""))
        nums = self.number_check(doc, snap, text)
        if nums["unchecked"]:
            out.append("확인이 필요한 숫자 %s" % ", ".join(nums["unchecked"]))
        if nums["barred"]:
            out.append("쓰지 않기로 한 숫자 %s" % ", ".join(nums["barred"]))
        return out

    def overlap(self, key, doc, snap) -> dict:
        """같은 공고(같은 폴더)의 다른 문항과 겹치는 에피소드. {에피소드 번호: [다른 문항]}"""
        folder = key.rpartition("/")[0]
        mine, out = self.draft_episodes(doc, snap), {}
        for other, od in snap.drafts.items():
            if other == key or other.rpartition("/")[0] != folder:
                continue
            for eid in self.draft_episodes(od, snap):
                if eid in mine:
                    out.setdefault(eid, []).append(other.rpartition("/")[2])
        return out

    def draft_info(self, key, doc, snap) -> dict:
        """조립본 하나에 딸린 것(읽는 문서와 응답이 함께 쓴다)."""
        final = self.final_of(doc)
        c = exp_gauge.char_counts(final["text"])
        return {"final": {"text": final["text"], "chars": c}, "stale": self.stale_slots(doc, snap), "frame": self.forms.frame_of(doc["frame"]),
                "pieces": {pid: hit[1] for pid, hit in snap.pieces.items()}, "episodes": snap.episodes,
                "numbers": self.number_check(doc, snap, final["text"]), "overlap": self.overlap(key, doc, snap),
                "used": self.used_count(doc, final["text"]), "empty": self.empty_slots(doc)}

    # ----- 보여 주기 (서버의 응답 모양)

    def exp_list(self, snap=None) -> dict:
        """경험 목록과 채움 정도."""
        F = self.forms
        snap = snap or self.snapshot()
        projects = []
        for pid, doc in snap.projects.items():
            eps = []
            for ep in doc["episodes"]:
                count = dict((k, 0) for k in F.piece_slots)
                for pc in ep["pieces"]:
                    count[pc["slot"]] = count.get(pc["slot"], 0) + 1
                eps.append({"id": ep["id"], "title": ep["title"], "state": ep["state"], "one_line": ep.get("one_line", ""), "types": ep["types"],
                            "skills": list(ep.get("skills") or []), "chars": sum(len(pc["text"].strip()) for pc in ep["pieces"] if pc["id"]),
                            "fill": self.episode_fill(ep), "memos": sum(1 for m in ep["memos"] if not blank(m["text"])),
                            "pieces": count, "pieces_fixed": sum(1 for pc in ep["pieces"] if pc["state"] == F.piece_states[-1]),
                            "numbers": len(ep["numbers"]), "numbers_unchecked": sum(1 for n in ep["numbers"] if n["checked"] != F.checks[0]),
                            "asks_open": sum(1 for a in ep["asks"] if not a["done"]), "used": snap.used_episodes.get(ep["id"], []),
                            "answered": sum(1 for v in ep["answers"].values() if not blank(v)), "arrange": ep["arrange"]["state"],
                            "empty": sum(1 for k in F.answer_keys if blank(ep["answers"].get(k))),
                            "from_old": sum(1 for k, v in ep["answers_from"].items() if not blank(ep["answers"].get(k)) and ep["answers"].get(k) == v["text"]),
                            "cleared": sum(1 for k in ep["answers_from"] if blank(ep["answers"].get(k))),
                            "old_text": bool(self._old_sources(ep))})
            projects.append({"id": pid, "title": doc["title"], "state": doc["state"], "org": doc.get("org", ""),
                             "period_from": doc.get("period_from", ""), "period_to": doc.get("period_to", ""),
                             "fill": self.project_fill(doc), "mtime": snap.mtimes.get(("project", pid)), "episodes": eps})
        me_rows = [r for lst in F.exp["me"]["lists"] for r in (snap.me or {}).get(lst["key"]) or []]
        out = {"projects": projects,
               "me": {"exists": snap.me is not None, "rows": len(me_rows), "unchecked": sum(1 for r in me_rows if r.get("checked") != F.checks[0])},
               "views": {"exists": snap.views is not None, "count": len((snap.views or {}).get("views") or [])},
               "cover": self.cover(snap), "trash": len(self._trash_files()), "inbox": self.inbox_counts()}
        if snap.errors:
            out["errors"] = snap.errors
        return out

    def project_info(self, doc, snap) -> dict:
        """프로젝트 하나에 딸린 것: 채움 정도, 모자란 것, 조각과 에피소드가 쓰인 조립본."""
        fill, missing, used = {doc["id"]: self.project_fill(doc)}, {doc["id"]: self.project_missing(doc)}, {}
        for ep in doc["episodes"]:
            if ep["id"]:
                fill[ep["id"]], missing[ep["id"]] = self.episode_fill(ep), self.episode_missing(ep)
            for pc in ep["pieces"]:
                if pc["id"]:
                    used[pc["id"]] = snap.used_pieces.get(pc["id"], [])
        return {"fill": fill, "missing": missing, "used": used, "used_pieces": used, "used_episodes": snap.used_episodes}

    # ----- 공고와 회사 한 장 (결정 Q79 A, Q80 B, Q81 C, Q82 A, Q83 A)

    def dday(self, deadline):
        """마감까지 남은 날(오늘 마감이면 0, 지났으면 음수). 마감이 없거나 모양이 틀리면 None."""
        if not isinstance(deadline, str) or len(deadline) < 10:
            return None
        try:
            day = datetime.date.fromisoformat(deadline[:10])
        except ValueError:
            return None
        return (day - self.clock().date()).days

    def posting_info(self, doc) -> dict:
        F = self.forms
        counts = dict((s, 0) for s in F.req_states)
        a = doc.get("analysis") or {}
        for r in a.get("requirements") or []:
            if r.get("state") in counts:
                counts[r["state"]] += 1
        return {"dday": self.dday(doc.get("deadline")), "counts": counts, "analyzed": bool(a.get("requirements")),
                "has_text": bool((doc.get("text") or "").strip())}

    def posting_view(self, key, snap=None) -> dict:
        """공고 하나. 아직 없으면 빈 공고(hash 는 None)이고, 그 폴더의 조립본에서 회사와 공고 이름을 채운다."""
        ref = self.ref(key)
        if ref.kind != "posting":
            raise ExpError("bad_id", "공고의 번호가 아니다: %s" % key)
        doc, h = self.load(ref)
        folder = ref.key.rpartition("/")[0]
        drafts = [k for k in self.draft_keys() if k.rpartition("/")[0] == folder]
        if h is None and drafts:
            first, _ = self.load(drafts[0])
            doc["company"], doc["title"] = first["company"], first["posting"]
        return {"doc": doc, "hash": h, "file": ref.file, "folder": folder, "drafts": drafts, "info": self.posting_info(doc)}

    def company_view(self, key) -> dict:
        ref = self.ref(key)
        if ref.kind != "company":
            raise ExpError("bad_id", "회사 한 장의 번호가 아니다: %s" % key)
        doc, h = self.load(ref)
        if h is None:
            doc["name"] = ref.key.partition("/")[2]
        counts = dict((c, 0) for c in self.forms.fact_checks)
        for f in doc["facts"]:
            if f.get("checked") in counts:
                counts[f["checked"]] += 1
        return {"doc": doc, "hash": h, "file": ref.file, "info": {"counts": counts}}

    def postings_list(self, snap=None) -> list:
        """공고가 있는 지원서들. 마감이 가까운 차례(마감이 없는 것은 뒤). 공고의 글은 싣지 않는다."""
        snap = snap or self.snapshot()
        out = []
        for folder, doc in snap.postings.items():
            info = self.posting_info(doc)
            keys = [k for k in snap.drafts if k.rpartition("/")[0] == folder]
            out.append({"folder": folder, "company": doc["company"], "title": doc["title"], "deadline": doc["deadline"],
                        "dday": info["dday"], "analyzed": info["analyzed"], "has_text": info["has_text"], "counts": info["counts"],
                        "drafts": keys, "empty_slots": sum(len(self.empty_slots(snap.drafts[k])) for k in keys),
                        "company_card": doc["company"] in snap.companies})
        out.sort(key=lambda p: (p["dday"] is None, p["dday"] if p["dday"] is not None else 0, p["folder"]))
        return out

    def _save_posting(self, doc, base_hash, ref) -> dict:
        F = self.forms
        old_raw, old_hash, old_bytes = self._current(ref)
        self._same_base(ref, base_hash, old_raw, old_hash)
        N = Notes()
        new = F.fit_posting(copy.deepcopy(doc), N)
        more = []
        if new is not None:
            for k in ("company", "title"):
                v = new.get(k)
                if not isinstance(v, str) or not v.strip() or CONTROL_RE.search(v):
                    more.append("%s: 비었거나 쓸 수 없는 글자가 있다" % k)
        self._stop_if_bad(ref, N, more)
        old = F.fit_posting(old_raw, Notes()) if old_raw is not None else None
        new["form"] = F.draft_version
        new["updated"] = self.today() if old is None or not old.get("updated") or body(new) != body(old) else old["updated"]
        if self._commit(ref, old_bytes, new):
            self.write_rendered()
        return self.posting_view(ref.key)

    def _save_company(self, doc, base_hash, ref) -> dict:
        F = self.forms
        old_raw, old_hash, old_bytes = self._current(ref)
        self._same_base(ref, base_hash, old_raw, old_hash)
        N = Notes()
        new = F.fit_company(copy.deepcopy(doc), N)
        more = []
        if new is not None:
            new["name"] = ref.key.partition("/")[2]
            for i, f in enumerate(new["facts"], 1):
                if not (f.get("fact") or "").strip() or not (f.get("source") or "").strip():
                    more.append("facts[%d]: 사실과 출처가 있어야 한다" % i)
        self._stop_if_bad(ref, N, more)
        old = F.fit_company(old_raw, Notes()) if old_raw is not None else None
        new["form"] = F.draft_version
        new["updated"] = self.today() if old is None or not old.get("updated") or body(new) != body(old) else old["updated"]
        if self._commit(ref, old_bytes, new):
            self.write_rendered()
        return self.company_view(ref.key)

    def posting_put(self, folder, analysis, by, base_hash=None) -> dict:
        """대화에서 '공고 분석해 줘'(스킬 jaso-posting): AI가 만든 판단표와 AI 의견을 공고에 넣는다.
        요건(text)은 공고 원문에 글자 그대로 있어야 하고(빈칸과 줄바꿈은 보지 않는다), 닿는 일화는 있는 에피소드여야 한다.
        하나라도 틀리면 아무것도 넣지 않는다. 앞의 분석은 고친 기록에 남는다.
        base_hash 를 주면 그 사이에 공고 파일이 바뀌었을 때 덮어쓰지 않고 changed 로 멈춘다."""
        F = self.forms
        if F.posting is None:
            raise ExpError("bad_form", "이 양식에는 공고(posting) 묶음이 없다")
        if not isinstance(by, str) or not by.strip():
            raise ExpError("bad", "만든 AI 이름(by)이 필요하다")
        if not isinstance(analysis, dict):
            raise ExpError("bad", "분석은 묶음({…})이어야 한다")
        with self.lock():
            ref = self.ref("%s/%s" % (nfc(folder), F.posting_stem))
            doc, h = self.load(ref)
            if base_hash is not None:
                self._same_base(ref, base_hash, doc, h)
            if h is None or not (doc.get("text") or "").strip():
                raise ExpError("no_posting", "공고 원문이 아직 없다. 새 문항 창이나 문항 위 회사 줄에서 먼저 넣는다")
            whole = re.sub(r"\s+", "", doc["text"])
            snap = self.snapshot()
            a = copy.deepcopy(analysis)
            a["by"], a["at"] = by.strip(), self.now_stamp()
            bad = []
            for i, r in enumerate(a.get("requirements") or [], 1):
                if not isinstance(r, dict):
                    continue
                t = re.sub(r"\s+", "", str(r.get("text") or ""))
                if not t or t not in whole:
                    bad.append("요건 %d이 공고 원문에 글자 그대로 없다: %s" % (i, short(r.get("text"))))
                for e in r.get("episodes") or []:
                    if e not in snap.episodes:
                        bad.append("요건 %d의 일화 번호가 없다: %s" % (i, short(e)))
            if bad:
                raise ExpError("bad_analysis", "; ".join(bad[:MAX_SHOWN]), problems=bad)
            doc["analysis"] = a
            return self._save_posting(doc, h, ref)

    def company_put(self, name, facts, by) -> dict:
        """대화에서 '이 회사 조사해 줘'(스킬 jaso-posting): 공식 자료에서 찾은 사실을 '확인 필요'로 더한다(받기는 사람이 한다).
        같은 사실(빈칸을 뺀 글이 같은 것)은 다시 넣지 않는다. 출처가 없는 사실은 받지 않는다."""
        F = self.forms
        if F.company is None:
            raise ExpError("bad_form", "이 양식에는 회사 한 장(company) 묶음이 없다")
        if not isinstance(by, str) or not by.strip():
            raise ExpError("bad", "넣는 AI 이름(by)이 필요하다")
        if not isinstance(facts, list) or any(not isinstance(f, dict) for f in facts):
            raise ExpError("bad", "사실은 묶음의 목록([{…}])이어야 한다")
        with self.lock():
            ref = self.ref("%s/%s" % (F.company_dir, nfc(name)))
            doc, h = self.load(ref)
            have = set(re.sub(r"\s+", "", f.get("fact") or "") for f in doc["facts"])
            added = 0
            for f in facts:
                row = dict(f)
                row["checked"], row["by"] = F.fact_checks[-1], by.strip()
                k = re.sub(r"\s+", "", str(row.get("fact") or ""))
                if not k:
                    raise ExpError("bad", "사실 한 줄이 빈 것이 있다")
                if not str(row.get("source") or "").strip():
                    raise ExpError("bad", "출처가 없는 사실은 넣지 않는다: %s" % short(row.get("fact")))
                if k in have:
                    continue
                have.add(k)
                doc["facts"].append(row)
                added += 1
            view = self._save_company(doc, h, ref)
            view["added"] = added
            return view

    def project_view(self, key, snap=None) -> dict:
        ref = self.ref(key)
        if ref.kind != "project":
            raise ExpError("bad_id", "프로젝트 번호가 아니다: %s" % key)
        doc, h = self.load(ref)
        info = self.project_info(doc, snap or self.snapshot())
        return {"doc": doc, "hash": h, "file": ref.file, "fill": info["fill"], "used": info["used"], "missing": info["missing"]}

    def plain_view(self, key) -> dict:
        ref = self.ref(key)
        doc, h = self.load(ref)
        return {"doc": doc, "hash": h, "file": ref.file}

    def draft_view(self, key, snap=None) -> dict:
        ref = self.ref(key)
        if ref.kind != "draft":
            raise ExpError("bad_id", "조립본의 이름이 아니다: %s" % key)
        doc, h = self.load(ref)
        info = self.draft_info(ref.key, doc, snap or self.snapshot())
        return {"doc": doc, "hash": h, "file": ref.file, "final": self.final_of(doc), "stale": info["stale"], "frame": info["frame"],
                "numbers": info["numbers"], "used": info["used"]}

    def view(self, key) -> dict:
        ref = self.ref(key)
        return {"project": self.project_view, "draft": self.draft_view, "posting": self.posting_view,
                "company": self.company_view}.get(ref.kind, self.plain_view)(ref.key)

    def drafts_list(self, snap=None) -> dict:
        """조립본 목록. 폴더(회사와 공고)마다 묶는다."""
        snap = snap or self.snapshot()
        folders = {}
        for key, doc in snap.drafts.items():
            folder, _, name = key.rpartition("/")
            text = self.final_text(doc)
            entry = folders.setdefault(folder, {"folder": folder, "company": doc["company"], "posting": doc["posting"], "items": []})
            entry["items"].append({"file": name, "q_no": doc["q_no"], "question": doc["question"], "state": doc["state"], "types": doc["types"],
                                   "limit": doc["limit"], "limit_unit": doc["limit_unit"], "chars": self.used_count(doc, text),
                                   "empty_slots": len(self.empty_slots(doc)), "stale_slots": len(self.stale_slots(doc, snap)),
                                   "episodes": doc["episodes"], "updated": doc["updated"], "mtime": snap.mtimes.get(("draft", key))})
        out = {"folders": list(folders.values())}
        errors = dict((f, m) for f, m in snap.errors.items() if f.startswith(DRAFT_DIR + "/"))
        if errors:
            out["errors"] = errors
        return out

    def drafts_sheet(self, folder, snap=None) -> dict:
        """지원서 한 장: 지원서 폴더(<회사>_<공고>) 하나의 문항을 한 줄씩 모아 돌려준다.

        걸림은 지금 '점검'이 계산하는 것(빈 칸, 글자 수, 세는 법, 기록에 없는·확인 전·쓰지 않을 숫자, 다른 회사 이름, 바뀐 끼울 문장)을
        그대로 다시 쓰고 새 규칙을 만들지 않는다. 같은 일화를 두 문항 이상에 썼으면 overlaps 에 이름과 문항을 함께 담는다.
        """
        F = self.forms
        folder = nfc(folder) if isinstance(folder, str) else ""
        if not F.folder_re.fullmatch(folder) or CONTROL_RE.search(folder):
            raise ExpError("bad_id", "지원서 폴더의 이름이 틀렸다. <회사>_<공고> 처럼 적는다")
        snap = snap or self.snapshot()
        rows = [(k, d) for k, d in snap.drafts.items() if k.rpartition("/")[0] == folder]
        if not rows:
            raise ExpError("not_found", "그런 지원서가 없다: %s" % folder, status=404)
        rows.sort(key=lambda pair: (pair[1].get("q_no") or 0, pair[0]))
        first = rows[0][1]
        company, posting = first["company"], first["posting"]
        blank_co = F.draft.get("blank_company") or "회사 미정"
        is_blank = company.strip() == blank_co
        extra = sorted(set(
            [d["company"].strip() for d in snap.drafts.values()
             if isinstance(d.get("company"), str) and d["company"].strip() and d["company"].strip() != blank_co]
            + [c for c in snap.companies if isinstance(c, str) and c.strip() and c.strip() != blank_co]
        ))
        pdoc = snap.postings.get(folder)
        deadline = pdoc.get("deadline") if pdoc else None
        dday = self.dday(deadline) if deadline else None
        ep_used = {}
        items = []
        unknown_rule_val = F.count_rules[-1]
        for key, doc in rows:
            name = key.rpartition("/")[2]
            text = self.final_text(doc)
            used = self.used_count(doc, text)
            limit = doc.get("limit") if isinstance(doc.get("limit"), int) and not isinstance(doc.get("limit"), bool) and doc.get("limit") > 0 else None
            unit = doc.get("limit_unit") or F.limit_units[0]
            over = used - limit if limit is not None and used > limit else 0
            empty = len(self.empty_slots(doc))
            stale = len(self.stale_slots(doc, snap))
            unknown_rule = not doc.get("count_rule") or doc.get("count_rule") == unknown_rule_val
            nums = self.number_check(doc, snap, text)
            co = exp_gauge.company_report(text, None if is_blank else company, extra)
            other_co = co["other"] if co["company"] else []
            issues = []
            if empty:
                issues.append("빈 칸 %d곳" % empty)
            if over:
                issues.append("%d%s 넘침" % (over, unit))
            if unknown_rule:
                issues.append("세는 법 미확인")
            if nums["unknown"]:
                issues.append("기록에 없는 숫자 %d개" % len(nums["unknown"]))
            if nums["unchecked"]:
                issues.append("확인 전 숫자 %d개" % len(nums["unchecked"]))
            if nums["barred"]:
                issues.append("쓰지 않을 숫자 %d개" % len(nums["barred"]))
            if other_co:
                issues.append("다른 회사 이름 %d개" % len(other_co))
            if stale:
                issues.append("바뀐 끼울 문장 %d곳" % stale)
            eps = []
            for eid in self.draft_episodes(doc, snap):
                ep = snap.episodes.get(eid)
                title = (ep.get("title") or "").strip() if ep else ""
                eps.append({"id": eid, "title": title})
                ep_used.setdefault(eid, []).append({"file": name, "q_no": doc["q_no"], "types": list(doc["types"])})
            items.append({
                "id": key, "file": name, "q_no": doc["q_no"], "question": doc["question"], "state": doc["state"],
                "types": list(doc["types"]), "limit": limit, "limit_unit": unit, "count_rule": doc.get("count_rule"),
                "chars": used, "episodes": eps,
                "checks": {"count": len(issues), "issues": issues, "empty_slots": empty, "over": over,
                           "unknown_rule": unknown_rule, "numbers_unknown": nums["unknown"],
                           "numbers_unchecked": len(nums["unchecked"]), "numbers_barred": len(nums["barred"]),
                           "other_companies": other_co, "stale_slots": stale},
                "final": text,
            })
        overlaps = []
        for eid, where in ep_used.items():
            if len(where) >= 2:
                ep = snap.episodes.get(eid)
                title = (ep.get("title") or "").strip() if ep else ""
                overlaps.append({"episode": eid, "title": title, "items": where})
        return {"folder": folder, "company": company, "posting": posting, "blank_company": is_blank,
                "deadline": deadline, "dday": dday, "overlaps": overlaps, "items": items}

    # ----- 자소서 완성 방: 문항에 맞는 경험(약속 1-1, 결정 Q45, Q46)

    def match(self, question, types=None, key=None, snap=None, posting=None) -> dict:
        """문항에 맞는 경험의 차례. 고르지 않고 보여 주기만 한다(넣는 것은 사용자가 누른다).
        경험에 적어 둔 '답할 수 있는 문항 유형'이 문항의 유형과 같은 것을 앞에 두고, 그 안에서는 문항에 나온 낱말이
        경험의 '보여 주는 역량'과 겹치는 수, 써 둔 조각이 있는 칸의 수, 조각의 글자 수의 차례로 놓는다(규칙은 조립본 양식의 match).
        그 지원서의 공고에 판단표가 있으면(posting) 판단표가 근거로 짚은 일화를 가장 앞에 둔다: 요건의 상태마다 match.posting 의 무게를 더한 값의 차례.
        일화마다 닿는 요건은 post_hit [{"text", "state"}] 에 적는다(무게가 큰 차례).
        key(<폴더>/Q1)를 주면 같은 폴더(같은 지원서)의 다른 문항에 이미 쓴 경험을 here 에, 이 문항에 쓴 것을 in_this 에 적는다.
        돌려주는 것: {"types": 문항 유형, "show": 먼저 보이는 수, "items": [경험마다 까닭의 재료]}. 글(조각의 문장)은 싣지 않는다."""
        F = self.forms
        rule = F.draft.get("match") if isinstance(F.draft.get("match"), dict) else {}
        least = rule.get("least") if isinstance(rule.get("least"), int) and rule.get("least") > 0 else 2
        skip = set(x for x in rule.get("skip") or [] if isinstance(x, str))
        show = rule.get("show") if isinstance(rule.get("show"), int) and rule.get("show") > 0 else 3
        weight = dict((k, v) for k, v in (rule.get("posting") or {}).items() if isinstance(v, int) and not isinstance(v, bool) and v > 0) \
            if isinstance(rule.get("posting"), dict) else {}
        hits = {}
        for r in ((posting or {}).get("analysis") or {}).get("requirements") or []:
            w = weight.get(r.get("state"))
            if not w:
                continue
            for eid in r.get("episodes") or []:
                hits.setdefault(eid, []).append((w, {"text": r.get("text") or "", "state": r.get("state")}))
        snap = snap or self.snapshot()
        q = nfc(question) if isinstance(question, str) else ""
        types = [t for t in (types if types else F.classify(q)) if t in F.type_names]
        folder = key.rpartition("/")[0] if key else None
        items, fill_rank = [], {}
        for pid, doc in snap.projects.items():
            for ep in doc["episodes"]:
                if not ep["id"]:
                    continue
                words = []
                for skill in ep.get("skills") or []:
                    for w in WORD_RE.findall(nfc(skill) if isinstance(skill, str) else ""):
                        if len(w) >= least and w not in skip and w in q and all(x["word"] != w for x in words):
                            words.append({"word": w, "skill": skill})
                pieces, chars = dict((k, 0) for k in F.piece_slots), 0
                for pc in ep["pieces"]:
                    if pc["id"] and not blank(pc["text"]):
                        pieces[pc["slot"]] = pieces.get(pc["slot"], 0) + 1
                        chars += len(pc["text"].strip())
                fill = self.episode_fill(ep)
                must_done, must_all = fill["must"]
                answered = sum(1 for k in F.answer_keys if not blank((ep.get("answers") or {}).get(k)))
                memos = sum(1 for m in ep.get("memos") or [] if isinstance(m, dict) and not blank(m.get("text")))
                fill_rank[ep["id"]] = ((must_done / must_all) if must_all else 0.0, must_done, answered, memos)
                used = snap.used_episodes.get(ep["id"], [])
                ph = sorted(hits.get(ep["id"], []), key=lambda x: -x[0])
                items.append({"id": ep["id"], "project": pid, "project_title": doc["title"], "title": ep["title"],
                              "one_line": ep.get("one_line", ""), "state": ep["state"], "types": list(ep["types"]),
                              "type_hit": [t for t in ep["types"] if t in types], "words": words, "pieces": pieces, "chars": chars,
                              "post_hit": [x[1] for x in ph], "post_score": sum(x[0] for x in ph),
                              "here": sorted((u.rpartition("/")[2] for u in used if folder and u != key and u.rpartition("/")[0] == folder),
                                             key=lambda n: (tail_number(n, "Q") or 0, n)),
                              "elsewhere": sorted(u for u in used if not folder or u.rpartition("/")[0] != folder),
                              "in_this": bool(key) and key in used})
        items.sort(key=lambda x: (
            -x["post_score"], not x["type_hit"], -len(x["words"]),
            -sum(1 for v in x["pieces"].values() if v), -x["chars"],
            -fill_rank[x["id"]][0], -fill_rank[x["id"]][1], -fill_rank[x["id"]][2], -fill_rank[x["id"]][3],
            x["title"], x["id"],
        ))
        return {"types": types, "show": show, "items": items}

    def match_draft(self, key, snap=None) -> dict:
        """조립본 하나의 문항(원문과 작은 질문)과 유형으로 match 를 돌린다."""
        ref = self.ref(key)
        if ref.kind != "draft":
            raise ExpError("bad_id", "조립본의 이름이 아니다: %s" % key)
        doc, _ = self.load(ref)
        text = "\n".join([doc["question"] or ""] + [s for s in doc.get("sub_questions") or [] if isinstance(s, str)])
        snap = snap or self.snapshot()
        return dict(self.match(text, doc["types"], ref.key, snap, snap.postings.get(ref.key.rpartition("/")[0])), draft=ref.key)

    def next_q_no(self, folder) -> int:
        """그 폴더(지원서)의 다음 문항 번호. 폴더가 없으면 1."""
        d = self.root / DRAFT_DIR / folder
        nums = [tail_number(nfc(p.stem), "Q") for p in d.glob("*.json")] if d.is_dir() else []
        return max([n for n in nums if n] + [0]) + 1

    # ----- 쓰기의 바탕

    def _write(self, path, data: bytes) -> None:
        """임시 파일에 쓴 뒤 이름을 바꾼다(쓰다 끊겨도 파일이 깨지지 않는다). 임시 파일은 같은 폴더의 .기록/ 에 둔다."""
        hold = path.parent / HISTORY_DIR
        hold.mkdir(parents=True, exist_ok=True)
        tmp = hold / (".tmp-%s-%d-%d" % (path.name, os.getpid(), threading.get_ident()))
        try:
            with open(tmp, "wb") as f:
                f.write(data)
                f.flush()
                os.fsync(f.fileno())
            os.replace(tmp, path)
        finally:
            if tmp.exists():
                tmp.unlink()

    @staticmethod
    def _atomic_write(path, data: bytes, prefix=".tmp-") -> None:
        """같은 폴더의 임시 파일에 쓰고 fsync 한 뒤 이름을 바꾼다. 실패해도 임시 파일을 남기지 않는다."""
        path = pathlib.Path(path)
        path.parent.mkdir(parents=True, exist_ok=True)
        fd, raw_tmp = tempfile.mkstemp(dir=str(path.parent), prefix=prefix)
        tmp = pathlib.Path(raw_tmp)
        try:
            with os.fdopen(fd, "wb") as f:
                f.write(data)
                f.flush()
                os.fsync(f.fileno())
            os.replace(tmp, path)
        finally:
            if tmp.exists():
                try:
                    tmp.unlink()
                except OSError:
                    pass

    def _keep(self, ref, old: bytes) -> None:
        """앞의 내용을 .기록/<파일 이름>/<때>.json 으로 남긴다(고친 기록). 오래된 것은 솎는다(thin_history)."""
        folder = ref.path.parent / HISTORY_DIR / ref.path.name
        folder.mkdir(parents=True, exist_ok=True)
        files = sorted(p for p in folder.iterdir() if p.suffix == ".json")
        if files and files[-1].read_bytes() == old:
            return
        stamp = self.clock().strftime("%Y%m%d-%H%M%S")
        path, n = folder / (stamp + ".json"), 1
        while path.exists():
            n += 1
            path = folder / ("%s_%02d.json" % (stamp, n))
        self._atomic_write(path, old, prefix=".기록-")
        keep = set(thin_history([p.name for p in files + [path]], self.clock()))
        for p in files:
            if p.name not in keep:
                p.unlink()

    def _commit(self, ref, old_bytes, doc) -> bool:
        """문서를 파일에 쓴다. 내용이 같으면 쓰지 않는다. 썼으면 True."""
        try:
            data = dumps(doc).encode("utf-8")
        except UnicodeEncodeError:
            raise ExpError("bad", "글에 깨진 글자가 있어 저장하지 못했다")
        if old_bytes is not None and data == old_bytes:
            return False
        if old_bytes is not None:
            self._keep(ref, old_bytes)
        self._write(ref.path, data)
        return True

    def _same_base(self, ref, base_hash, old_raw, old_hash) -> None:
        if base_hash == old_hash:
            return
        now = None
        if old_raw is not None:
            try:
                now = self.load(ref)[0]
            except ExpError:
                now = old_raw
        raise ExpError("changed", "그 사이에 파일이 바뀌었다(%s). 다시 불러온 뒤 고친다" % ref.file, doc=now, hash=old_hash, file=ref.file)

    def _stop_if_bad(self, ref, N, more=()) -> None:
        bad = N.of("bad") + list(more)
        if bad:
            rest = " 밖에 %d곳" % (len(bad) - MAX_SHOWN) if len(bad) > MAX_SHOWN else ""
            raise ExpError("bad", "양식과 달라 저장하지 않았다(%s): %s%s" % (ref.file, "; ".join(bad[:MAX_SHOWN]), rest), problems=bad)

    # ----- 번호

    def _id_problems(self, doc) -> tuple:
        """프로젝트 문서의 번호를 본다. (틀린 것, 번호가 아직 없는 항목의 수)"""
        F, bad, seen, none = self.forms, [], set(), 0
        pid = doc["id"]

        def once(id_, what):
            if id_ in seen:
                bad.append("%s 번호가 겹친다: %s" % (what, id_))
            seen.add(id_)

        for a in doc["artifacts"]:
            if a["id"] is None:
                none += 1
            elif tail_number(a["id"], F.artifact_prefix) is None:
                bad.append("남은 것의 번호는 %s1 처럼 적는다: %s" % (F.artifact_prefix, short(a["id"])))
            else:
                once(a["id"], "남은 것의")
        for ep in doc["episodes"]:
            eid = ep["id"]
            if eid is None:
                none += 1
            elif not F.episode_re.fullmatch(eid) or not eid.startswith(str(pid) + "-"):
                bad.append("에피소드 번호는 %s-E1 처럼 적는다: %s" % (pid, short(eid)))
            else:
                once(eid, "에피소드")
            rows = set()
            for n in ep["numbers"]:
                if n["id"] is None:
                    none += 1
                elif tail_number(n["id"], F.number_prefix) is None:
                    bad.append("%s: 숫자의 번호는 %s1 처럼 적는다: %s" % (eid, F.number_prefix, short(n["id"])))
                elif n["id"] in rows:
                    bad.append("%s: 숫자의 번호가 겹친다: %s" % (eid, n["id"]))
                rows.add(n["id"])
            for pc in ep["pieces"]:
                if pc["id"] is None:
                    none += 1
                elif eid is None or not F.piece_re.fullmatch(pc["id"]) or tail_number(pc["id"], "%s-%s" % (eid, pc["slot"])) is None:
                    bad.append("조각 번호는 에피소드 번호에 칸과 차례를 붙인다(%s-%s1 처럼). 칸을 바꾸려면 새 조각을 만든다: %s"
                               % (eid, pc["slot"], short(pc["id"])))
                else:
                    once(pc["id"], "조각")
        return bad, none

    def _past_ids(self, ref) -> list:
        """.기록/ 에 남아 있는 앞 내용에 나온 에피소드와 조각의 번호. 지운 번호를 다시 쓰지 않으려고 본다."""
        return self._past_project_ids(ref)[1]

    def _past_project_ids(self, ref) -> tuple:
        """.기록/ 과 휴지통에 남아 있는 프로젝트 항목 번호: (산출물, 에피소드·조각, {에피소드 번호: 숫자 줄들})."""
        arts, eps_pcs, nums = set(), set(), {}
        folder = ref.path.parent / HISTORY_DIR / ref.path.name
        for p in folder.glob("*.json") if folder.is_dir() else []:
            try:
                doc = json.loads(p.read_text(encoding="utf-8"))
            except (OSError, ValueError):
                continue
            if not isinstance(doc, dict):
                continue
            arts.update(a.get("id") for a in doc.get("artifacts") or [] if isinstance(a, dict))
            for ep in doc.get("episodes") or []:
                if isinstance(ep, dict):
                    eid = ep.get("id")
                    eps_pcs.add(eid)
                    eps_pcs.update(pc.get("id") for pc in ep.get("pieces") or [] if isinstance(pc, dict))
                    if isinstance(eid, str):
                        nums.setdefault(eid, set()).update(n.get("id") for n in ep.get("numbers") or [] if isinstance(n, dict))
        eps_pcs.update(self._trash_ids(ref.key))            # 휴지통에 든 에피소드와 조각의 번호도
        return ([{"id": x} for x in arts if isinstance(x, str)],
                [{"id": x} for x in eps_pcs if isinstance(x, str)],
                {eid: [{"id": x} for x in xs if isinstance(x, str)] for eid, xs in nums.items()})

    def _past_view_ids(self, ref) -> list:
        """.기록/ 에 남아 있는 앞 내용의 생각 번호(V01 …). 지운 번호를 다시 쓰지 않으려고 본다."""
        out = set()
        folder = ref.path.parent / HISTORY_DIR / ref.path.name
        for p in folder.glob("*.json") if folder.is_dir() else []:
            try:
                doc = json.loads(p.read_text(encoding="utf-8"))
            except (OSError, ValueError):
                continue
            for v in (doc.get("views") if isinstance(doc, dict) else None) or []:
                if isinstance(v, dict):
                    out.add(v.get("id"))
        return [{"id": x} for x in out if isinstance(x, str)]

    def _give_ids(self, new, old, ref) -> None:
        """번호가 없는 새 항목에 번호를 붙인다. 지운 번호를 다시 쓰지 않게 앞 파일과 .기록/ 에 남은 번호도 함께 본다."""
        F, pid = self.forms, new["id"]
        old_eps = dict((e["id"], e) for e in (old or {}).get("episodes", []) if e.get("id"))
        fresh = (any(a["id"] is None for a in new["artifacts"])
                 or any(ep["id"] is None or any(n["id"] is None for n in ep["numbers"]) or any(pc["id"] is None for pc in ep["pieces"])
                        for ep in new["episodes"]))
        past_arts, past_eps, past_nums = self._past_project_ids(ref) if fresh else ([], [], {})

        def give(rows, more, stem, regex=None):
            used = [n for n in (tail_number(r.get("id"), stem) for r in list(rows) + list(more)) if n is not None]
            n = max(used or [0])
            for r in rows:
                if r["id"] is None:
                    n += 1
                    r["id"] = F.make_id(regex, stem, n)

        give(new["artifacts"], list((old or {}).get("artifacts", [])) + past_arts, F.artifact_prefix)
        give(new["episodes"], list(old_eps.values()) + past_eps, "%s-E" % pid, F.episode_re)
        for ep in new["episodes"]:
            oe = old_eps.get(ep["id"]) or {}
            give(ep["numbers"], list(oe.get("numbers", [])) + past_nums.get(ep["id"], []), F.number_prefix)
            for slot in F.piece_slots:
                give([pc for pc in ep["pieces"] if pc["slot"] == slot], [pc for pc in oe.get("pieces", []) if pc.get("slot") == slot] + past_eps,
                     "%s-%s" % (ep["id"], slot), F.piece_re)

    def next_project_id(self) -> str:
        F = self.forms
        used = [tail_number(pid, "P") for pid in self.project_ids()]
        hold = self.root / EXP_DIR / HISTORY_DIR
        if hold.is_dir():                         # 지워진 프로젝트의 번호도 다시 쓰지 않는다
            used += [tail_number(p.name[:-len(".json")], "P") for p in hold.iterdir() if p.name.endswith(".json")]
        used += [tail_number(x, "P") for x in self._trash_ids()]        # 휴지통에 든 프로젝트의 번호도
        return F.make_id(F.project_re, "P", max([n for n in used if n is not None] or [0]) + 1)

    # ----- 메모

    def _tidy_memos(self, new_rows, where) -> list:
        """내 말(메모)은 언제든 고치고 지울 수 있다(결정 Q72). 고치기 전 내용은 .기록/ 에 남는다(고친 기록).

        날짜가 없는 새 메모에는 오늘을 적고, 빈 메모는 저장하지 않고, 오늘보다 뒤의 날짜는 받지 않는다.
        """
        today, out = self.today(), []
        for m in new_rows:
            if blank(m["text"]):
                continue
            if m["at"] is None:
                m["at"] = today
            elif m["at"][:10] > today:
                raise ExpError("bad", "메모의 날짜가 오늘보다 뒤다(%s)" % where)
            out.append(m)
        return out

    # ----- 저장

    def save(self, doc, base_hash, key=None) -> dict:
        """문서를 저장한다. 서버도 에이전트도 이 함수 하나로 쓴다.

        base_hash 는 불러올 때 받은 hash 다(새 파일이면 None). 파일의 지금 hash 와 다르면 쓰지 않고 멈춘다(code 는 changed).
        key 는 번호나 이름("P01", "me", "views", "<폴더>/Q1")이고, 주지 않으면 문서에서 읽는다.
        저장한 뒤의 문서와 hash, 딸린 것(채움 정도, 쓰인 곳, 완성 글 등)을 돌려준다.
        """
        if not isinstance(doc, dict):
            raise ExpError("bad", "문서가 묶음({…})이 아니다")
        F = self.forms
        if key is None:
            if "views" in doc:
                key = "views"
            elif any(lst["key"] in doc for lst in F.exp["me"]["lists"]):
                key = "me"
            elif isinstance(doc.get("id"), str):
                key = doc["id"]
            elif "episodes" in doc or "summary" in doc:
                with self.lock():
                    return self._save_project(doc, base_hash, self.ref(self.next_project_id()))
            else:
                raise ExpError("bad_id", "어느 문서인지 알 수 없다. 번호(key)를 함께 준다")
        ref = self.ref(key)
        with self.lock():
            return {"project": self._save_project, "me": self._save_me, "views": self._save_views, "draft": self._save_draft,
                    "posting": self._save_posting, "company": self._save_company}[ref.kind](doc, base_hash, ref)

    @staticmethod
    def _episode_has_content(ep) -> bool:
        """일화에 휴지통을 거쳐야 할 쓸 내용(내 말 · 답 · 기록 · 조각 · 숫자 · 씨앗 · 물음 · 꼬리질문)이 남아 있는가."""
        return (any(not blank(m.get("text")) for m in ep.get("memos") or [])
                or any(not blank(v) for v in (ep.get("answers") or {}).values())
                or any(not blank(v) for v in (ep.get("record") or {}).values())
                or any(not blank(pc.get("text")) for pc in ep.get("pieces") or [])
                or any(not blank(n.get("value")) or not blank(n.get("meaning")) or not blank(n.get("basis")) for n in ep.get("numbers") or [])
                or any(not blank(s.get("text")) for s in ep.get("seed") or [])
                or any(not blank(a.get("q")) or not blank(a.get("a")) for a in ep.get("asks") or [])
                or any(not blank(f.get("q")) or not blank(f.get("a")) for f in ep.get("followups") or []))

    def _save_project(self, doc, base_hash, ref) -> dict:
        F, today = self.forms, self.today()
        old_raw, old_hash, old_bytes = self._current(ref)
        self._same_base(ref, base_hash, old_raw, old_hash)
        N = Notes()
        new = F.fit_project(copy.deepcopy(doc), N)
        self._stop_if_bad(ref, N)
        if new["id"] is None:
            new["id"] = ref.key
        if new["id"] != ref.key:
            raise ExpError("bad", "문서의 번호(%s)가 파일 이름(%s)과 다르다. 한 번 붙은 번호는 바꾸지 않는다" % (new["id"], ref.key))
        old = F.fit_project(old_raw, Notes()) if old_raw is not None else None
        self._stop_if_bad(ref, Notes(), self._id_problems(new)[0])
        self._give_ids(new, old, ref)
        old_eps = dict((e["id"], e) for e in (old or {}).get("episodes", []) if e.get("id"))
        old_pieces = dict((pc["id"], pc) for e in old_eps.values() for pc in e["pieces"] if pc.get("id"))
        new_eps = set(ep["id"] for ep in new["episodes"])
        snap = None
        for eid, oe in old_eps.items():
            if eid not in new_eps:
                snap = snap or self.snapshot()
                if snap.used_episodes.get(eid):
                    raise ExpError("episode_in_use", "조립본에서 쓰고 있는 에피소드는 지울 수 없다: %s(%s)" % (eid, ", ".join(snap.used_episodes[eid])),
                                   episodes=[eid], used={eid: snap.used_episodes[eid]})
                if not getattr(_HELD, "trashing", False) and self._episode_has_content(oe):
                    raise ExpError("has_words", "글이나 기록이 남아 있는 에피소드는 그냥 지우지 않고 휴지통으로 보낸다(%s)" % eid, episode=eid)
        gone = sorted(set(old_pieces) - set(pc["id"] for ep in new["episodes"] for pc in ep["pieces"]))
        if gone:
            used = (snap or self.snapshot()).used_pieces
            hit = [g for g in gone if used.get(g)]
            if hit:
                raise ExpError("piece_in_use", "조립본에서 쓰고 있는 조각은 지울 수 없다: %s" % ", ".join("%s(%s)" % (g, ", ".join(used[g])) for g in hit),
                               pieces=hit, used=dict((g, used[g]) for g in hit))
        if new["state"] == F.states[-1] and (old is None or body(new) != body(old)):
            pmiss = self.project_missing(new)
            if pmiss:
                raise ExpError("not_ready", "아직 %s(으)로 바꿀 수 없다(%s). 비어 있는 꼭 칸이 있다: %s"
                               % (new["state"], new["id"], exp_render.missing_labels(F, pmiss)), missing=pmiss, project=new["id"])
        for ep in new["episodes"]:
            oe = old_eps.get(ep["id"])
            ep["memos"] = self._tidy_memos(ep["memos"], ep["id"])
            for a in ep["asks"]:
                a["at"] = a["at"] or today
            for pc in ep["pieces"]:
                op = old_pieces.get(pc["id"])
                pc["numbers"] = exp_gauge.rows_in_text(pc["text"], ep["numbers"])
                pc["ai_draft"] = bool(pc["ai_draft"] or (op and op.get("ai_draft")))
                pc["updated"] = op["updated"] if op and op.get("updated") and op.get("text") == pc["text"] else today
                if pc["state"] == F.piece_states[-1] and blank(pc["text"]):
                    raise ExpError("not_ready", "글이 비어 있는 조각은 %s(으)로 바꿀 수 없다: %s" % (pc["state"], pc["id"]), missing=["%s.text" % pc["id"]])
            if ep["state"] == F.states[-1] and (oe is None or oe != ep):
                miss = self.episode_missing(ep)
                if miss:
                    raise ExpError("not_ready", "아직 %s(으)로 바꿀 수 없다(%s). 비어 있는 꼭 칸이나 확인이 안 된 숫자가 있다: %s"
                                   % (ep["state"], ep["id"], exp_render.missing_labels(F, miss)), missing=miss, episode=ep["id"])
            self._check_arrange(ep, oe)
            self._check_tool_parts(ep, oe)
        new["form"] = F.version
        new["updated"] = today if old is None or not old.get("updated") or body(new) != body(old) else old["updated"]
        if self._commit(ref, old_bytes, new):
            self.write_rendered()
        return self.project_view(ref.key)

    # ----- 정리 요청과 AI 초안(약속 1-1, 결정 Q52, Q57)

    # 그냥 저장으로 바꿀 수 있는 정리 상태: (앞, 뒤). '초안 옴'은 AI가 초안을 넣을 때(arrange_put), '받음'은 받기(accept_arranged)로만 된다
    def _plain_moves(self):
        none_, asked, came, took, dropped = self.forms.arrange_states
        return {(none_, asked), (dropped, asked), (took, asked), (asked, none_), (came, dropped)}

    def _check_arrange(self, ep, oe):
        """정리 상태가 정해진 길로만 바뀌는지 본다. 요청하면 요청한 때, 버리면 버린 때를 적는다."""
        F = self.forms
        none_, asked, came, took, dropped = F.arrange_states
        a, oa = ep["arrange"], (oe or {}).get("arrange") or {"state": none_}
        old_state, state = oa.get("state") or none_, a["state"]
        now = self.now_stamp()
        if getattr(_HELD, "arranging", False):
            return
        if oe is not None and ep["arranged"] != oe.get("arranged"):
            raise ExpError("arranged_locked", "AI 초안은 그냥 저장으로 고칠 수 없다(%s). 고쳐서 받으려면 받기로, 새 초안은 대화에서 부탁한다" % ep["id"],
                           episode=ep["id"])
        if oe is None and any(not blank(v) for v in ep["arranged"].values()):
            raise ExpError("arranged_locked", "새 에피소드에 AI 초안을 함께 넣을 수 없다(%s)" % ep["id"], episode=ep["id"])
        if state != old_state and (old_state, state) not in self._plain_moves():
            raise ExpError("bad_arrange", "정리 상태를 '%s'에서 '%s'(으)로 바꿀 수 없다(%s). '%s'은 AI가 초안을 넣을 때, '%s'은 받기로만 된다"
                           % (old_state, state, ep["id"], came, took), episode=ep["id"])
        if state != old_state and state == asked:
            a["asked"], a["made"], a["by"], a["decided"] = now, None, "", None
        if state != old_state and state == dropped:
            a["decided"] = now
        if state == old_state:
            for k in ("asked", "made", "by", "decided"):
                a[k] = oa.get(k, a[k])

    def _arranging(self):
        """정리 상태를 '초안 옴'이나 '받음'으로 바꾸는 저장(이 도구 안에서만 쓴다)."""
        held = self

        @contextlib.contextmanager
        def on():
            _HELD.arranging = True
            try:
                yield held
            finally:
                _HELD.arranging = False
        return on()

    def _tooling(self):
        """도구만 쓰는 묶음(예전 글에서 옮긴 표시, AI가 붙임)을 적는 저장(이 도구 안에서만 쓴다)."""
        held = self

        @contextlib.contextmanager
        def on():
            _HELD.tooling = True
            try:
                yield held
            finally:
                _HELD.tooling = False
        return on()

    def _check_tool_parts(self, ep, oe):
        """예전 글에서 옮긴 표시(answers_from)와 AI가 붙임(ai_made)은 경험 도구만 쓴다(결정 Q41 A, Q42 C).

        그냥 저장(화면, 에이전트의 save)은 받은 그대로 돌려줘야 한다. 답을 고치거나 비우는 것은 answers 만 바꾸면 된다.
        """
        if getattr(_HELD, "arranging", False) or getattr(_HELD, "tooling", False):
            return
        e = self.forms.exp["episode"]
        for k, how in (("answers_from", "prefill-put"), ("ai_made", "ai-mark")):
            if ep[k] != ((oe or {}).get(k) or {}):
                raise ExpError("tool_locked", "'%s' 표시는 그냥 저장으로 고칠 수 없다(%s). 경험 도구의 %s 로 적는다. 답을 고치거나 비우려면 답만 바꾼다"
                               % (e[k]["label"], ep["id"], how), episode=ep["id"])

    def _episode_of(self, eid):
        F = self.forms
        if not isinstance(eid, str) or not F.episode_re.fullmatch(eid):
            raise ExpError("bad_id", "에피소드 번호가 틀렸다. P01-E1 처럼 적는다")
        pid = eid.split("-")[0]
        ref = self.ref(pid)
        doc, h = self.load(ref)
        for ep in doc["episodes"]:
            if ep["id"] == eid:
                return ref, doc, h, ep
        raise ExpError("not_found", "그런 에피소드가 없다: %s" % eid)

    def _user_text(self, ep) -> str:
        """사용자가 쓴 글(물음의 답, 메모, 더 물어볼 것의 답). AI 초안의 숫자가 여기에 있는지 본다."""
        bits = [v for v in ep["answers"].values() if isinstance(v, str)]
        bits += [m.get("text") or "" for m in ep["memos"]] + [a.get("a") or "" for a in ep["asks"]]
        bits += [r.get("value") or "" for r in ep["numbers"]]
        return "\n".join(bits)

    def arrange_list(self, snap=None) -> list:
        """정리를 기다리는 에피소드: 정리 상태가 요청함인 것. 사용자의 글은 싣지 않고 물음마다 쓴 글자 수만 싣는다."""
        F = self.forms
        snap = snap or self.snapshot()
        out = []
        for eid, ep in snap.episodes.items():
            if ep["arrange"]["state"] != F.arrange_states[1]:
                continue
            out.append({"id": eid, "title": ep["title"], "asked": ep["arrange"]["asked"],
                        "answers": dict((k, len((v or "").strip())) for k, v in ep["answers"].items()),
                        "memos": sum(1 for m in ep["memos"] if not blank(m["text"]))})
        return out

    def arrange_put(self, eid, data, by, force=False, anytime=False, heard=None) -> dict:
        """에이전트가 만든 AI 초안을 넣는다. 정리 상태가 요청함일 때만(force 면 받음 · 버림에서도) 넣고, 상태를 '초안 옴'으로 바꾼다.
        anytime 이면 정리 상태를 가리지 않는다(옆 대화가 만든 정리 초안. 사용자가 대화에서 정리를 부탁한 것이 곧 요청이다).

        사용자의 글(물음의 답, 메모, 숫자 표)에 없는 숫자가 초안에 있으면 넣지 않는다(약속 원칙 2).
        heard(사용자가 대화에서 한 말의 목록)를 주면 거기에 있는 숫자는 사용자의 글에 있는 것으로 친다.
        """
        F = self.forms
        none_, asked, came, took, dropped = F.arrange_states
        if not isinstance(by, str) or not by.strip():
            raise ExpError("bad", "초안을 만든 AI(by)를 적는다")
        with self.lock():
            ref, doc, h, ep = self._episode_of(eid)
            if not anytime and ep["arrange"]["state"] != asked and not (force and ep["arrange"]["state"] in (took, dropped, came)):
                raise ExpError("bad_arrange", "정리 요청이 없는 에피소드다(%s, 지금: %s)" % (eid, ep["arrange"]["state"]), episode=eid)
            N = Notes()
            arranged = F._fields(F.exp["episode"]["arranged"]["fields"], data, "arranged", N, F.exp["episode"]["arranged"], F.exp)
            self._stop_if_bad(ref, N)
            text = "\n".join(v if isinstance(v, str) else " ".join(v) for k, v in arranged.items() if k != "unsure")
            extra = exp_gauge.number_report(text, [self._user_text(ep)])[1]
            if extra and heard:
                spoken = exp_gauge.known_numbers([x for x in heard if isinstance(x, str)])
                # 말로 한 숫자는 "3명이에요"처럼 뒤에 말이 붙어 단위가 길게 잡힌다. 어느 쪽으로 견줘도 같으면 들은 것이다
                told = set(n.shown for n in exp_gauge.find_numbers(text)
                           if any(exp_gauge.same_number(n, k) or exp_gauge.same_number(k, n) for k in spoken))
                extra = [x for x in extra if x not in told]
            if extra:
                raise ExpError("unknown_number", "사용자의 글에 없는 숫자가 초안에 있다(%s): %s. 빼거나 사용자에게 물어 확인한다" % (eid, ", ".join(extra)),
                               numbers=extra, episode=eid)
            ep["arranged"] = arranged
            ep["arrange"].update({"state": came, "made": self.now_stamp(), "by": by.strip(), "decided": None})
            with self._arranging():
                return self._save_project(doc, h, ref)

    def accept_arranged(self, pid, eid, base_hash, edited=None) -> dict:
        """AI 초안을 받는다: 초안의 칸을 에피소드의 칸과 기록(to)에 옮기고, 문장 칸(piece)마다 조각을 하나씩 더한다(AI 초안 표시).

        edited 를 주면 사용자가 고친 초안으로 받는다. 받기 전 내용은 .기록/ 에 남는다.
        """
        F = self.forms
        none_, asked, came, took, dropped = F.arrange_states
        e_form = F.exp["episode"]
        with self.lock():
            ref = self.ref(pid)
            if ref.kind != "project":
                raise ExpError("bad_id", "프로젝트 번호가 아니다: %s" % pid)
            old_raw, old_hash, _ = self._current(ref)
            self._same_base(ref, base_hash, old_raw, old_hash)
            doc, h = self.load(ref)
            ep = next((x for x in doc["episodes"] if x["id"] == eid), None)
            if ep is None:
                raise ExpError("not_found", "그런 에피소드가 없다: %s" % eid)
            if ep["arrange"]["state"] != came:
                raise ExpError("bad_arrange", "받을 AI 초안이 없다(%s, 지금: %s)" % (eid, ep["arrange"]["state"]), episode=eid)
            if edited is not None:
                N = Notes()
                ep["arranged"] = F._fields(e_form["arranged"]["fields"], edited, "arranged", N, e_form["arranged"], F.exp)
                self._stop_if_bad(ref, N)
            ep_keys = set(f["key"] for f in e_form["fields"])
            for f in e_form["arranged"]["fields"]:
                v = ep["arranged"].get(f["key"])
                if blank(v):
                    continue
                for t in f.get("to") or []:
                    if t in ep_keys:
                        ep[t] = copy.deepcopy(v)
                    else:
                        ep["record"][t] = copy.deepcopy(v)
                if f.get("piece"):
                    row = F._fields(F.exp["piece"]["fields"], {"slot": f["piece"], "text": v, "ai_draft": True}, "", Notes(), F.exp["piece"], F.exp)
                    ep["pieces"].append(row)
            ep["arrange"].update({"state": took, "decided": self.now_stamp()})
            with self._arranging():
                return self._save_project(doc, h, ref)

    # ----- 이미 써 둔 글을 물음에(약속 5장, 결정 Q41 A)와 AI가 붙임(결정 Q42 C)

    def _old_sources(self, ep) -> list:
        """에피소드의 예전 글: [(어디서, 글)]. 기존 문서에 적힌 것(씨앗)과 내 말(메모)의 차례다."""
        e = self.forms.exp["episode"]
        out = [(s["from"].strip() or e["seed"]["label"], s["text"]) for s in ep["seed"] if not blank(s["text"])]
        out += [("%s · %s" % (e["memo"]["label"], m["at"][:10]) if m.get("at") else e["memo"]["label"], m["text"])
                for m in ep["memos"] if not blank(m["text"])]
        return out

    def _place(self, seg, sources):
        """글 조각 하나가 예전 글의 어디에 있는가. (어디서, 넣을 글). 글자 그대로 있고 문장이나 마디의 경계에서 잘렸을 때만 받는다."""
        F = self.forms
        if not isinstance(seg, str):
            raise ExpError("bad", "글 조각은 글이어야 한다")
        s = flat_text(seg)[0].strip().rstrip(",，;").rstrip()      # 끝의 쉼표는 떼고 넣는다(그 앞에서 자른 것과 같다)
        if len(s) < F.from_min:
            raise ExpError("too_short", "글 조각이 %d자보다 짧다: %s" % (F.from_min, short(s)), segment=s)
        found = False
        for label, text in sources:
            flat, breaks = flat_text(text)
            at = flat.find(s)
            while at >= 0:
                found = True
                if cut_ok(flat, breaks, at, at + len(s), F.from_cuts):
                    return label, s
                at = flat.find(s, at + 1)
        if found:
            raise ExpError("not_at_cut", "예전 글에 있지만 문장이나 마디의 경계에서 자르지 않았다: %s" % short(s), segment=s)
        raise ExpError("not_verbatim", "예전 글에 글자 그대로 있는 글이 아니다: %s" % short(s), segment=s)

    def prefill_list(self, snap=None) -> list:
        """예전 글을 물음에 넣을 수 있는 에피소드(글은 싣지 않는다): 예전 글이 있고, 비어 있으면서 한 번도 넣지 않은 물음이 있는 것."""
        F = self.forms
        snap = snap or self.snapshot()
        out = []
        for eid, ep in snap.episodes.items():
            src = self._old_sources(ep)
            if not src:
                continue
            open_ = [k for k in F.answer_keys if not str(ep["answers"].get(k) or "").strip() and k not in ep["answers_from"]]
            if not open_:
                continue
            out.append({"id": eid, "title": ep["title"], "sources": len(src), "chars": sum(len(t) for _, t in src), "open": open_,
                        "done": [k for k in F.answer_keys if k in ep["answers_from"]]})
        return out

    def prefill_put(self, eid, data, by, dry=False) -> dict:
        """예전 글(기존 문서에 적힌 것, 내 말)의 문장을 글자 그대로 물음의 빈 답에 넣는다(사용자 T39, 결정 Q41 A).

        data 는 {물음 key: [글 조각, …]} 이다. 조각마다 이 에피소드의 예전 글 하나에 글자 그대로 있어야 하고(빈칸이 여럿이거나
        줄이 바뀐 것은 빈칸 하나로 본다), 문장이나 마디의 경계에서 잘려야 하며(양식 answers_from 의 cut_after), min_chars 자 이상이어야
        한다. 한 물음의 조각은 빈칸 하나로 잇는다. 같은 조각은 한 번만 쓴다. 빈 답에만 넣고, 한 번 넣은 물음(사용자가 비운 것도)에는
        다시 넣지 않는다. 물음마다 넣은 글, 어디서, 넣은 날, 넣은 AI 를 answers_from 에 남긴다. 하나라도 틀리면 아무것도 넣지 않는다.
        dry 면 보기만 하고 쓰지 않는다.
        돌려주는 것: {"put": {물음: {"from": [...], "chars": n}}, "skipped": {물음: 까닭}} (쓰면 저장한 뒤의 문서와 hash 에 prefill 로 붙인다)
        """
        F = self.forms
        if not isinstance(by, str) or not by.strip():
            raise ExpError("bad", "넣는 AI(by)를 적는다")
        if not isinstance(data, dict) or not data:
            raise ExpError("bad", "{물음 key: [글 조각, …]} 모양이어야 한다")
        with self.lock():
            ref, doc, h, ep = self._episode_of(eid)
            sources = self._old_sources(ep)
            if not sources:
                raise ExpError("no_old_text", "예전 글(기존 문서에 적힌 것, 내 말)이 없는 에피소드다: %s" % eid, episode=eid)
            put, skipped, used = {}, {}, set()
            for k in data:
                if k not in F.answer_keys:
                    raise ExpError("bad", "물음에 없는 key 다: %s (%s)" % (short(k), " · ".join(F.answer_keys)))
            for k in F.answer_keys:                 # 물음의 차례로
                if k not in data:
                    continue
                segs = data[k]
                if not isinstance(segs, list) or not segs:
                    raise ExpError("bad", "%s: 글 조각의 목록이어야 한다" % k)
                if str(ep["answers"].get(k) or "").strip():
                    skipped[k] = "이미 쓴 답이 있다"
                    continue
                if k in ep["answers_from"]:
                    skipped[k] = "한 번 넣은 물음이다(비운 물음은 다시 넣지 않는다)"
                    continue
                froms, parts = [], []
                for seg in segs:
                    label, s = self._place(seg, sources)
                    if s in used:
                        raise ExpError("dup", "같은 글 조각을 두 번 넣었다: %s" % short(s), segment=s)
                    used.add(s)
                    parts.append(s)
                    if label not in froms:
                        froms.append(label)
                put[k] = {"text": " ".join(parts), "from": froms, "at": self.today(), "by": by.strip()}
            report = {"put": dict((k, {"from": v["from"], "chars": len(v["text"])}) for k, v in put.items()), "skipped": skipped}
            if dry or not put:
                return report
            for k, v in put.items():
                ep["answers"][k] = v["text"]
                ep["answers_from"][k] = v
            with self._tooling():
                out = self._save_project(doc, h, ref)
        out["prefill"] = report
        return out

    def ai_mark(self, target) -> dict:
        """AI가 붙인 값(양식 ai_made 의 keys: 이름, 한 줄 요약, 문항 유형, 역량, 기술과 도구)을 'AI가 붙임'으로 적는다(결정 Q42 C).

        target 은 프로젝트(P01)나 에피소드(P01-E1) 번호다. 지금 값을 그대로 적어 두고, 값이 바뀌면(사용자가 고치거나 정리 초안을
        받으면) 표시가 없어진다. 빈 값과 이미 적힌 칸은 건드리지 않는다. 사용자가 쓴 값에는 쓰지 않는다(옮겨 넣은 뒤 아무도 고치지 않은
        값에만 쓴다). 돌려주는 것: {에피소드 번호: [적은 칸]}
        """
        F = self.forms
        target = nfc(target) if isinstance(target, str) else target
        if isinstance(target, str) and F.episode_re.fullmatch(target):
            pid, only = target.split("-")[0], target
        elif isinstance(target, str) and F.project_re.fullmatch(target):
            pid, only = target, None
        else:
            raise ExpError("bad_id", "프로젝트(P01)나 에피소드(P01-E1) 번호를 준다")
        with self.lock():
            ref = self.ref(pid)
            doc, h = self.load(ref)
            if only and not any(ep["id"] == only for ep in doc["episodes"]):
                raise ExpError("not_found", "그런 에피소드가 없다: %s" % only)
            marked = {}
            for ep in doc["episodes"]:
                if only and ep["id"] != only:
                    continue
                got = [k for k in F.ai_keys if not blank(ep.get(k)) and k not in ep["ai_made"]]
                for k in got:
                    ep["ai_made"][k] = copy.deepcopy(ep[k])
                if got:
                    marked[ep["id"]] = got
            if marked:
                with self._tooling():
                    self._save_project(doc, h, ref)
        return marked

    # ----- 증빙과 넣는 곳

    @staticmethod
    def _file_name(name) -> str:
        raw = nfc(str(name or "")).strip()
        if not raw or raw.startswith(".") or CONTROL_RE.search(raw) or len(raw) > 120 or any(c in raw for c in '/\\:'):
            raise ExpError("bad_name", "파일 이름이 틀렸다. 점으로 시작하지 않는 120자 안의 이름을 준다")
        return osutil.safe_filename_with_ext(raw, fallback="file", max_len=120)

    _UNSET = object()

    def attach(self, pid, name, data, base_hash=_UNSET) -> dict:
        """증빙 파일을 금고의 증빙/<프로젝트>/ 에 복사해 넣고, 그 프로젝트의 산출물 표에 한 줄을 더한다(결정 Q66).

        같은 내용의 파일이 이미 그 자리에 있으면 새로 쓰지 않고 그 파일을 잇는다. 이름만 같고 내용이 다르면 '이름 (2)'로 넣는다.
        더한 줄의 '보여 줘도 되나'는 처음에 '안 됨'이다. base_hash 를 주면(None 포함) 그 사이에 파일이 바뀌었을 때 멈춘다.
        돌려주는 것: 저장한 뒤의 문서와 hash(save 와 같다) + attached {file, copied, size}
        """
        if not isinstance(data, (bytes, bytearray)):
            raise ExpError("bad", "파일 내용이 없다")
        if len(data) > MAX_EVIDENCE:
            raise ExpError("too_big", "증빙 파일이 너무 크다(%dMB까지)" % (MAX_EVIDENCE // (1024 * 1024)))
        fname = self._file_name(name)
        with self.lock():
            ref = self.ref(pid)
            if ref.kind != "project":
                raise ExpError("bad_id", "프로젝트 번호가 아니다: %s" % pid)
            old_raw, old_hash, _ = self._current(ref)
            if old_raw is None:
                raise ExpError("not_found", "그런 프로젝트가 없다: %s" % pid)
            if base_hash is not self._UNSET:
                self._same_base(ref, base_hash, old_raw, old_hash)
            doc, h = self.load(ref)
            folder = self.root / EVIDENCE_DIR / ref.key
            folder.mkdir(parents=True, exist_ok=True)
            digest = hashlib.sha256(data).hexdigest()
            target, copied = None, False
            for p in sorted(folder.iterdir()):
                if p.is_file() and not p.name.startswith(".") and hashlib.sha256(p.read_bytes()).hexdigest() == digest:
                    target = p
                    break
            if target is None:
                stem, suffix = os.path.splitext(fname)
                target, k = folder / fname, 2
                while target.exists():
                    target, k = folder / ("%s (%d)%s" % (stem, k, suffix)), k + 1
                self._atomic_write(target, bytes(data), prefix=".넣는중-")
                copied = True
            rel = target.relative_to(self.root).as_posix()
            added = not any(a.get("where") == rel for a in doc["artifacts"])
            if added:
                doc["artifacts"].append({"id": None, "what": os.path.splitext(target.name)[0], "where": rel,
                                         "public": EVIDENCE_PUBLIC, "note": "넣은 날 %s" % self.today()})
            out = self._save_project(doc, h, ref)
        out["attached"] = {"file": rel, "copied": copied, "added": added, "size": len(data)}
        return out

    def _ledger_path(self) -> pathlib.Path:
        return self.root / INBOX_DIR / INBOX_LEDGER

    def _ledger(self) -> dict:
        try:
            got = _read_json(self._ledger_path())
        except (OSError, ValueError):
            return {}
        return got if isinstance(got, dict) else {}

    def inbox(self) -> list:
        """넣는 곳의 파일(바로 아래와 그 안의 폴더). [{name, size, sha, read: None 또는 {at, by, made}}]. 파일 내용은 싣지 않는다."""
        base = self.root / INBOX_DIR
        if not base.is_dir():
            return []
        led, out = self._ledger(), []
        for p in sorted(base.rglob("*")):
            if not p.is_file() or any(part.startswith(".") for part in p.relative_to(base).parts):
                continue
            sha = hashlib.sha256(p.read_bytes()).hexdigest()
            out.append({"name": nfc(p.relative_to(base).as_posix()), "size": p.stat().st_size, "sha": sha, "read": led.get(sha)})
        return out

    def inbox_done(self, name, by, made=None) -> dict:
        """넣는 곳의 파일 하나를 AI가 읽었다고 장부에 적는다(한 번 읽은 것은 다시 읽지 않게. 약속 원칙 9). made 는 만든 것의 번호들."""
        if not isinstance(by, str) or not by.strip():
            raise ExpError("bad", "읽은 AI의 이름(by)이 없다")
        hit = next((x for x in self.inbox() if nfc(x["name"]) == nfc(str(name))), None)
        if hit is None:
            raise ExpError("not_found", "넣는 곳에 그런 파일이 없다: %s" % name)
        with self.lock():
            led = self._ledger()
            led[hit["sha"]] = {"name": hit["name"], "at": self.now_stamp(), "by": by.strip(), "made": [str(m) for m in (made or [])]}
            path = self._ledger_path()
            self._atomic_write(path, (json.dumps(led, ensure_ascii=False, indent=2) + "\n").encode("utf-8"), prefix=".장부-")
        return led[hit["sha"]]

    def inbox_counts(self) -> dict:
        """넣는 곳의 파일 수와 AI가 아직 읽지 않은 수, 넣는 곳의 자리(처음 여는 화면의 할 일이 쓴다. 결정 S55).
        목록을 자주 부르므로 내용 지문은 크기와 고친 때가 같으면 다시 재지 않는다. 파일 이름과 내용은 싣지 않는다."""
        base = self.root / INBOX_DIR
        out = {"all": 0, "new": 0, "path": str(base)}
        if not base.is_dir():
            return out
        led, fresh = self._ledger(), {}
        for p in base.rglob("*"):
            if not p.is_file() or any(part.startswith(".") for part in p.relative_to(base).parts):
                continue
            st = p.stat()
            key = (p.as_posix(), st.st_size, st.st_mtime_ns)
            sha = self._inbox_sha.get(key) or hashlib.sha256(p.read_bytes()).hexdigest()
            fresh[key] = sha
            out["all"] += 1
            if sha not in led:
                out["new"] += 1
        self._inbox_sha = fresh
        return out

    # ----- 고친 기록(결정 Q71)

    def history_list(self, key) -> list:
        """그 파일의 앞 내용 목록(최근 것부터). [{stamp, at}]. 글은 싣지 않는다."""
        ref = self.ref(key)
        folder = ref.path.parent / HISTORY_DIR / ref.path.name
        out = []
        for p in sorted(folder.glob("*.json"), reverse=True) if folder.is_dir() else []:
            t = stamp_time(p.name)
            if t is not None:
                out.append({"stamp": p.stem, "at": t.strftime("%Y-%m-%d %H:%M:%S")})
        return out

    def history_get(self, key, stamp) -> dict:
        """그때의 내용(문서 그대로)."""
        ref = self.ref(key)
        if not isinstance(stamp, str) or not HIST_RE.match(stamp):
            raise ExpError("bad", "고친 기록의 때가 틀렸다")
        path = ref.path.parent / HISTORY_DIR / ref.path.name / (stamp + ".json")
        if not path.is_file():
            raise ExpError("not_found", "그때의 내용이 없다(오래되어 솎였을 수 있다)")
        try:
            doc = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            raise ExpError("bad", "그때의 내용을 읽지 못했다")
        if not isinstance(doc, dict):
            raise ExpError("bad", "그때의 내용이 문서가 아니다")
        return doc

    def restore_episode(self, pid, eid, stamp, base_hash) -> dict:
        """에피소드 하나를 그때의 내용으로 되돌린다. 되돌리기 전 내용도 고친 기록에 남는다. 지금 없는 에피소드면 다시 넣는다."""
        with self.lock():
            ref = self.ref(pid)
            if ref.kind != "project":
                raise ExpError("bad_id", "프로젝트 번호가 아니다: %s" % pid)
            old_raw, old_hash, _ = self._current(ref)
            if old_raw is None:
                raise ExpError("not_found", "그런 프로젝트가 없다: %s" % pid)
            self._same_base(ref, base_hash, old_raw, old_hash)
            past = self.history_get(pid, stamp)
            then = next((e for e in past.get("episodes") or [] if isinstance(e, dict) and e.get("id") == eid), None)
            if then is None:
                raise ExpError("not_found", "그때의 내용에는 이 에피소드가 없다(%s)" % eid)
            doc, h = self.load(ref)
            at = next((i for i, e in enumerate(doc["episodes"]) if e["id"] == eid), None)
            if at is None:
                doc["episodes"].append(copy.deepcopy(then))
            else:
                doc["episodes"][at] = copy.deepcopy(then)
            with self._arranging():
                out = self._save_project(doc, h, ref)
        out["restored"] = {"episode": eid, "stamp": stamp}
        return out

    # ----- 휴지통(결정 Q70)

    def _trashing(self):
        """내 말이나 답이 든 에피소드를 휴지통으로 보내는 저장(이 도구 안에서만 쓴다)."""
        held = self

        @contextlib.contextmanager
        def on():
            _HELD.trashing = True
            try:
                yield held
            finally:
                _HELD.trashing = False
        return on()

    def _trash_files(self) -> list:
        d = self.root / TRASH_DIR
        return sorted((p for p in d.glob("*.json") if TRASH_RE.match(p.stem)), reverse=True) if d.is_dir() else []

    def _trash_read(self, path) -> dict:
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return {}
        return data if isinstance(data, dict) and isinstance(data.get("doc"), dict) else {}

    def _trash_write(self, kind, rid, project, title, doc, position=None) -> str:
        d = self.root / TRASH_DIR
        d.mkdir(parents=True, exist_ok=True)
        stamp = self.clock().strftime("%Y%m%d-%H%M%S")
        key, n = "%s_%s" % (stamp, rid), 1
        while (d / (key + ".json")).exists():
            n += 1
            key = "%s_%s_%02d" % (stamp, rid, n)
        data = {"kind": kind, "id": rid, "project": project, "title": title, "removed": self.now_stamp(), "position": position, "doc": doc}
        self._write(d / (key + ".json"), dumps(data).encode("utf-8"))
        return key

    def _trash_ids(self, project=None) -> list:
        """휴지통에 든 번호들(다시 쓰지 않으려고 본다). project 를 주면 그 프로젝트의 에피소드와 조각, 없으면 프로젝트."""
        out = []
        for p in self._trash_files():
            data = self._trash_read(p)
            if project is None and data.get("kind") == "project":
                out.append(data.get("id"))
            elif project is not None:
                eps = [data["doc"]] if data.get("kind") == "episode" and data.get("project") == project else \
                      (data["doc"].get("episodes") or [] if data.get("kind") == "project" and data.get("id") == project else [])
                for ep in eps:
                    if isinstance(ep, dict):
                        out.append(ep.get("id"))
                        out += [pc.get("id") for pc in ep.get("pieces") or [] if isinstance(pc, dict)]
        return [x for x in out if isinstance(x, str)]

    def trash_episode(self, pid, eid, base_hash) -> dict:
        """에피소드를 휴지통으로 보낸다(프로젝트에서 빼고 휴지통/ 에 그대로 둔다). 문항에서 쓰는 에피소드는 먼저 그 문항에서 뺀다."""
        with self.lock():
            ref = self.ref(pid)
            if ref.kind != "project":
                raise ExpError("bad_id", "프로젝트 번호가 아니다: %s" % pid)
            old_raw, old_hash, _ = self._current(ref)
            if old_raw is None:
                raise ExpError("not_found", "그런 프로젝트가 없다: %s" % pid)
            self._same_base(ref, base_hash, old_raw, old_hash)
            doc, h = self.load(ref)
            at = next((i for i, e in enumerate(doc["episodes"]) if e["id"] == eid), None)
            if at is None:
                raise ExpError("not_found", "그런 에피소드가 없다: %s" % eid)
            used = self.snapshot().used_episodes.get(eid)
            if used:
                raise ExpError("episode_in_use", "문항에서 쓰고 있는 에피소드는 휴지통으로 보낼 수 없다: %s(%s). 먼저 그 문항에서 뺀다" % (eid, ", ".join(used)),
                               episodes=[eid], used={eid: used})
            ep = doc["episodes"].pop(at)
            key = self._trash_write("episode", eid, ref.key, ep.get("title"), ep, at)
            try:
                with self._trashing():
                    out = self._save_project(doc, h, ref)
            except Exception:
                (self.root / TRASH_DIR / (key + ".json")).unlink()
                raise
        out["trashed"] = {"key": key, "kind": "episode", "id": eid}
        return out

    def trash_project(self, pid, base_hash) -> dict:
        """프로젝트를 통째로 휴지통으로 보낸다. 문항에서 쓰는 에피소드가 있으면 먼저 그 문항에서 뺀다."""
        with self.lock():
            ref = self.ref(pid)
            if ref.kind != "project":
                raise ExpError("bad_id", "프로젝트 번호가 아니다: %s" % pid)
            old_raw, old_hash, old_bytes = self._current(ref)
            if old_raw is None:
                raise ExpError("not_found", "그런 프로젝트가 없다: %s" % pid)
            self._same_base(ref, base_hash, old_raw, old_hash)
            snap = self.snapshot()
            eps = [e.get("id") for e in old_raw.get("episodes") or [] if isinstance(e, dict)]
            used = dict((e, snap.used_episodes[e]) for e in eps if snap.used_episodes.get(e))
            if used:
                raise ExpError("episode_in_use", "문항에서 쓰고 있는 에피소드가 든 프로젝트는 휴지통으로 보낼 수 없다: %s. 먼저 그 문항에서 뺀다"
                               % ", ".join("%s(%s)" % (e, ", ".join(u)) for e, u in used.items()), episodes=sorted(used), used=used)
            key = self._trash_write("project", ref.key, None, old_raw.get("title"), old_raw)
            self._keep(ref, old_bytes)                   # 고친 기록에도 남겨 번호를 다시 쓰지 않게 한다
            ref.path.unlink()
            md = ref.path.with_suffix(".md")
            if md.exists():
                md.unlink()
            self.write_rendered()
        out = self.exp_list()
        out["trashed"] = {"key": key, "kind": "project", "id": ref.key}
        return out

    def trash_list(self) -> list:
        """휴지통에 든 것(최근 것부터). 수만 싣고 글은 싣지 않는다."""
        out = []
        for p in self._trash_files():
            data = self._trash_read(p)
            if not data:
                continue
            doc = data["doc"]
            eps = [doc] if data.get("kind") == "episode" else [e for e in doc.get("episodes") or [] if isinstance(e, dict)]
            out.append({"key": p.stem, "kind": data.get("kind"), "id": data.get("id"), "project": data.get("project"),
                        "title": data.get("title") or "", "removed": data.get("removed"),
                        "episodes": len(eps) if data.get("kind") == "project" else None,
                        "memos": sum(1 for e in eps for m in e.get("memos") or [] if isinstance(m, dict) and not blank(m.get("text"))),
                        "answers": sum(1 for e in eps for v in (e.get("answers") or {}).values() if not blank(v)),
                        "pieces": sum(len(e.get("pieces") or []) for e in eps)})
        return out

    def trash_restore(self, key) -> dict:
        """휴지통의 것을 되살린다. 에피소드는 있던 자리에, 프로젝트는 같은 번호로. 프로젝트가 휴지통에 있으면 프로젝트를 먼저 되살린다."""
        if not isinstance(key, str) or not TRASH_RE.match(key):
            raise ExpError("bad", "휴지통의 이름이 틀렸다")
        path = self.root / TRASH_DIR / (key + ".json")
        with self.lock():
            data = self._trash_read(path) if path.is_file() else {}
            if not data:
                raise ExpError("not_found", "휴지통에 그런 것이 없다")
            if data.get("kind") == "episode":
                pref = self.ref(str(data.get("project")))
                if pref.kind != "project" or not pref.path.exists():
                    raise ExpError("project_gone", "이 에피소드의 프로젝트가 없다. 휴지통에서 프로젝트를 먼저 되살린다")
                doc, h = self.load(pref)
                if any(e["id"] == data.get("id") for e in doc["episodes"]):
                    raise ExpError("clash", "같은 번호의 에피소드가 이미 있다(%s)" % data.get("id"))
                pos = data.get("position") if isinstance(data.get("position"), int) else len(doc["episodes"])
                doc["episodes"].insert(max(0, min(pos, len(doc["episodes"]))), data["doc"])
            else:
                pref = self.ref(str(data.get("id")))
                if pref.kind != "project":
                    raise ExpError("bad", "휴지통의 내용이 틀렸다")
                if pref.path.exists():
                    raise ExpError("clash", "같은 번호의 프로젝트가 이미 있다(%s)" % pref.key)
                doc, h = data["doc"], None
            with self._arranging():
                out = self._save_project(doc, h, pref)
            path.unlink()
        out["restored"] = {"kind": data.get("kind"), "id": data.get("id"), "project": pref.key}
        return out

    def trash_empty(self) -> int:
        """휴지통을 비운다(되살릴 수 없다). 지운 수를 돌려준다."""
        with self.lock():
            files = self._trash_files()
            for p in files:
                p.unlink()
        return len(files)

    def _save_me(self, doc, base_hash, ref) -> dict:
        F = self.forms
        old_raw, old_hash, old_bytes = self._current(ref)
        self._same_base(ref, base_hash, old_raw, old_hash)
        N = Notes()
        new = F.fit_me(copy.deepcopy(doc), N)
        self._stop_if_bad(ref, N)
        old = F.fit_me(old_raw, Notes()) if old_raw is not None else None
        new["form"] = F.version
        new["updated"] = self.today() if old is None or not old.get("updated") or body(new) != body(old) else old["updated"]
        if self._commit(ref, old_bytes, new):
            self.write_rendered()
        return self.plain_view(ref.key)

    def _view_id_problems(self, doc) -> list:
        bad, seen = [], set()
        for v in doc["views"]:
            if v["id"] is None:
                continue
            if not self.forms.view_re.fullmatch(v["id"]):
                bad.append("생각의 번호는 V01 처럼 적는다: %s" % short(v["id"]))
            elif v["id"] in seen:
                bad.append("생각의 번호가 겹친다: %s" % v["id"])
            seen.add(v["id"])
        return bad

    def _save_views(self, doc, base_hash, ref) -> dict:
        F = self.forms
        old_raw, old_hash, old_bytes = self._current(ref)
        self._same_base(ref, base_hash, old_raw, old_hash)
        N = Notes()
        new = F.fit_views(copy.deepcopy(doc), N)
        self._stop_if_bad(ref, N)
        self._stop_if_bad(ref, Notes(), self._view_id_problems(new))
        old = F.fit_views(old_raw, Notes()) if old_raw is not None else None
        old_views = dict((v["id"], v) for v in (old or {}).get("views", []) if v.get("id"))
        memo_keys = [f["key"] for f in F.exp["view"]["fields"] if f["kind"] == "memos"]
        past_views = self._past_view_ids(ref) if any(v["id"] is None for v in new["views"]) else []
        n = max([tail_number(v["id"], "V") or 0 for v in list(new["views"]) + list(old_views.values()) + past_views if v.get("id")] or [0])
        for v in new["views"]:
            if v["id"] is None:
                n += 1
                v["id"] = F.make_id(F.view_re, "V", n)
        for v in new["views"]:
            for k in memo_keys:
                v[k] = self._tidy_memos(v[k], v["id"])
        new["form"] = F.version
        new["updated"] = self.today() if old is None or not old.get("updated") or body(new) != body(old) else old["updated"]
        if self._commit(ref, old_bytes, new):
            self.write_rendered()
        return self.plain_view(ref.key)

    def _draft_problems(self, ref, doc, snap) -> list:
        """조립본이 제자리에 있고, 가리키는 에피소드와 조각이 경험 DB에 있는가."""
        F, bad = self.forms, []
        folder, _, name = ref.key.rpartition("/")
        if doc["id"] != ref.key:
            bad.append("문서의 번호(%s)가 자리(%s)와 다르다" % (short(doc["id"]), ref.key))
        expected_folder = "%s_%s" % (doc["company"], doc["posting"])
        safe_expected = osutil.safe_filename(expected_folder, fallback="지원서", max_len=80)
        if folder not in (expected_folder, safe_expected):
            bad.append("회사와 공고의 이름이 폴더 이름(%s)과 다르다. 만든 뒤에는 바꾸지 않는다" % folder)
        if doc["q_no"] is None or tail_number(name, "Q") != doc["q_no"]:
            bad.append("문항 번호(%s)가 파일 이름(%s)과 다르다" % (short(doc["q_no"]), name))
        if blank(doc["types"]):
            bad.append("문항 유형이 비어 있다")
        for eid in doc["episodes"]:
            if not F.episode_re.fullmatch(eid) or eid not in snap.episodes:
                bad.append("경험 DB에 없는 에피소드다: %s" % short(eid))
        if len(set(doc["episodes"])) != len(doc["episodes"]):
            bad.append("같은 에피소드를 두 번 골랐다")
        for s in doc["slots"]:
            if s["source"] == F.src_piece and s["piece"] and F.piece_re.fullmatch(s["piece"]) and s["piece"] not in snap.pieces:
                bad.append("경험 DB에 없는 조각이다: %s(칸 %s)" % (s["piece"], s["key"]))
        return bad

    def _save_draft(self, doc, base_hash, ref) -> dict:
        F, now = self.forms, self.now_stamp()
        old_raw, old_hash, old_bytes = self._current(ref)
        self._same_base(ref, base_hash, old_raw, old_hash)
        N = Notes()
        new = F.fit_draft(copy.deepcopy(doc), N)
        self._stop_if_bad(ref, N)
        if new["id"] is None:
            new["id"] = ref.key
        snap = self.snapshot()
        self._stop_if_bad(ref, Notes(), self._draft_problems(ref, new, snap))
        old = F.fit_draft(old_raw, Notes()) if old_raw is not None else None
        for s in new["slots"]:
            hit = snap.pieces.get(s["piece"]) if s["source"] == F.src_piece else None
            if hit:
                s["piece_updated"] = s["piece_updated"] or hit[1]["updated"]
                s["ai_draft"] = bool(s["ai_draft"] or hit[1]["ai_draft"])
        final = self.final_text(new)
        keep = (old or {}).get("versions") or []
        if new["versions"][:len(keep)] != keep:
            raise ExpError("version_locked", "남겨 둔 판은 고치거나 지울 수 없다. 새 판만 더할 수 있다")
        for v in new["versions"][len(keep):]:          # 새 판: 메모만 받고, 때와 글과 글자 수는 지금의 완성 글로 채운다
            v.update(at=now, note=v["note"] if isinstance(v["note"], str) else "", text=final, chars=len(final))
        if new["state"] == F.draft["states"][-1] and (old is None or old["state"] != new["state"]):
            miss = self.draft_missing(new, snap, final)                # 문턱은 끝 상태로 바꾸는 순간에만 본다
            if miss:
                raise ExpError("not_ready", "아직 %s(으)로 바꿀 수 없다(%s): %s" % (new["state"], ref.key, " · ".join(miss)), missing=miss, draft=ref.key)
        if new["state"] == F.draft["states"][-1] and (old is None or old["state"] != new["state"]) and final \
                and (not new["versions"] or new["versions"][-1]["text"] != final):
            new["versions"].append({"at": now, "note": new["state"], "text": final, "chars": len(final)})
        new["form"] = F.draft_version
        new["updated"] = now if old is None or not old.get("updated") or body(new) != body(old) else old["updated"]
        if self._commit(ref, old_bytes, new):
            self.write_rendered()
        return self.draft_view(ref.key)

    # ----- 새로 만들기

    def new_project(self, title) -> dict:
        """다음 번호의 빈 프로젝트를 만든다(에피소드 없음)."""
        if not isinstance(title, str) or not title.strip() or CONTROL_RE.search(title.strip()):
            raise ExpError("bad", "프로젝트의 이름을 한 줄로 적는다")
        with self.lock():
            return self._save_project({"title": title.strip()}, None, self.ref(self.next_project_id()))

    def add_episode(self, pid, title) -> dict:
        """프로젝트에 빈 에피소드를 더한다. 저장한 뒤의 응답을 돌려준다(새 에피소드는 doc["episodes"] 의 끝이다)."""
        if not isinstance(title, str) or not title.strip():
            raise ExpError("bad", "에피소드의 이름을 적는다")
        with self.lock():
            ref = self.ref(pid)
            if ref.kind != "project":
                raise ExpError("bad_id", "프로젝트 번호가 아니다: %s" % pid)
            doc, h = self.load(ref)
            doc["episodes"].append({"title": title.strip()})
            return self._save_project(doc, h, ref)

    def new_draft(self, company, posting, q_no, question="", limit=None, limit_unit=None, count_rule=None, types=None, posting_doc=None) -> dict:
        """새 조립본: 폴더 <회사>_<공고> 와 파일 Q<문항 번호>.json 을 만들고, 문항 유형의 첫 값에 맞는 조립 틀로 빈 칸을 만든다.
        회사나 공고를 비우면(None 이나 빈 글) 회사는 조립본 양식의 blank_company, 공고는 만든 날(YYYY-MM-DD)로 둔다.
        나중에 적으면 move_draft 가 그 폴더로 옮긴다(결정 Q74). 문항 번호를 주지 않으면(None) 그 폴더의 다음 번호를 준다.
        posting_doc({"text", "deadline", "url"})을 주면 그 지원서에 공고가 아직 없을 때 공고를 같이 만든다(결정 Q83 A. 있으면 그대로 둔다)."""
        F = self.forms
        if posting_doc is not None:
            if not isinstance(posting_doc, dict) or any(k not in ("text", "deadline", "url") for k in posting_doc) \
                    or any(v is not None and not isinstance(v, str) for v in posting_doc.values()):
                raise ExpError("bad", "공고는 {text, deadline, url} 글이어야 한다")
            if F.posting is None:
                raise ExpError("bad_form", "이 양식에는 공고(posting) 묶음이 없다")
        if company is None or company == "":
            company = F.draft.get("blank_company") or "회사 미정"
        if posting is None or posting == "":
            posting = self.today()
        company, posting = nfc(company), nfc(posting)
        for name, what in ((company, "회사"), (posting, "공고")):
            if not isinstance(name, str) or not name.strip() or name != name.strip() or CONTROL_RE.search(name):
                raise ExpError("bad_name", "%s 이름이 비었거나 앞뒤에 빈칸이 있다" % what)
        if q_no is not None and (isinstance(q_no, bool) or not isinstance(q_no, int) or q_no < 1):
            raise ExpError("bad", "문항 번호는 1 이상의 정수다")
        folder = "%s_%s" % (company, posting)
        if not F.folder_re.fullmatch(folder):
            raise ExpError("bad_name", "회사와 공고의 이름에는 / 와 \\ 를 쓸 수 없고 . 으로 시작할 수 없다. 문항 번호는 두 자리까지다")
        folder = osutil.safe_filename(folder, fallback="지원서", max_len=80)
        if not isinstance(question, str):
            raise ExpError("bad", "문항 원문은 글이어야 한다")
        if types is None or types == []:
            types = F.classify(question)
        if not isinstance(types, list) or any(t not in F.type_names for t in types):
            raise ExpError("bad", "문항 유형은 사전(%s)에 있는 값만 쓴다" % TYPES_FROM)
        frame = F.frame_for(types)
        first = next((fs["key"] for fs in frame["slots"] if fs.get("role") != SUBTITLE_ROLE), None)
        with self.lock():
            if q_no is None:
                q_no = self.next_q_no(folder)
            name = "Q%d" % q_no
            if not F.file_re.fullmatch(name):
                raise ExpError("bad_name", "회사와 공고의 이름에는 / 와 \\ 를 쓸 수 없고 . 으로 시작할 수 없다. 문항 번호는 두 자리까지다")
            doc = {"id": "%s/%s" % (folder, name), "company": company, "posting": posting, "q_no": q_no, "question": question,
                   "limit": limit, "limit_unit": limit_unit if limit_unit is not None else (F.limit_units[0] if limit else None),
                   "count_rule": count_rule, "types": types, "frame": F.frame_tag(frame),
                   "slots": [F.empty_slot(fs, para=fs["key"] == first) for fs in frame["slots"]],
                   "result": F.draft["results"][0]}
            ref = self.ref(doc["id"])
            if ref.path.exists():
                raise ExpError("exists", "이미 있는 조립본이다: %s" % ref.file, file=ref.file)
            pref = None
            if posting_doc and any((v or "").strip() for v in posting_doc.values()):
                pref = self.ref("%s/%s" % (folder, F.posting_stem))
                if pref.path.exists():
                    pref = None
                else:
                    pdoc = F.blank_doc("posting")
                    pdoc.update(company=company, title=posting, text=posting_doc.get("text") or "",
                                deadline=(posting_doc.get("deadline") or "").strip() or None, url=(posting_doc.get("url") or "").strip())
                    N = Notes()
                    F.fit_posting(copy.deepcopy(pdoc), N)
                    self._stop_if_bad(pref, N)
            view = self._save_draft(doc, None, ref)
            if pref is not None:
                self._save_posting(pdoc, None, pref)
            return view

    def move_draft(self, key, company, posting, together=True) -> dict:
        """회사와 공고를 나중에 적을 때(결정 Q74): 조립본을 <회사>_<공고> 폴더로 옮긴다. together 면 같은 폴더(같은 지원서)의 문항을 모두 옮긴다.
        옮길 곳에 같은 문항 번호가 있으면 그 폴더의 다음 번호를 준다. 글과 판과 상태는 그대로 두고 회사 · 공고 · 문항 번호 · 번호만 바꾼다.
        고친 기록(.기록/)도 함께 옮기고, 새 자리에 쓴 뒤 원래 파일과 읽는 문서를 지운다(같은 글이 새 자리에 있다).
        돌려주는 것: {"moved": [{"from", "to"}], "key": 이 문항의 새 번호}"""
        F = self.forms
        company, posting = nfc(company), nfc(posting)
        for name, what in ((company, "회사"), (posting, "공고")):
            if not isinstance(name, str) or not name.strip() or name != name.strip() or CONTROL_RE.search(name):
                raise ExpError("bad_name", "%s 이름이 비었거나 앞뒤에 빈칸이 있다" % what)
        target = "%s_%s" % (company, posting)
        if not F.folder_re.fullmatch(target):
            raise ExpError("bad_name", "회사와 공고의 이름에는 / 와 \\ 를 쓸 수 없고 . 으로 시작할 수 없다")
        target = osutil.safe_filename(target, fallback="지원서", max_len=80)
        with self.lock():
            ref = self.ref(key)
            if ref.kind != "draft":
                raise ExpError("bad_id", "조립본의 이름이 아니다: %s" % key)
            if not ref.path.is_file():
                raise ExpError("not_found", "없는 조립본이다: %s" % ref.file)
            source = ref.key.rpartition("/")[0]
            if source == target:
                raise ExpError("same", "이미 그 회사와 공고의 자리다")
            keys = [k for k in self.draft_keys() if k.rpartition("/")[0] == source] if together else [ref.key]
            docs = []
            for k in keys:
                d, _ = self.load(self.ref(k))
                docs.append((k, d))
            docs.sort(key=lambda kd: (kd[1]["q_no"] or 0, kd[0]))
            taken = set(n for n in (tail_number(nfc(p.stem), "Q") for p in (self.root / DRAFT_DIR / target).glob("*.json")) if n) \
                if (self.root / DRAFT_DIR / target).is_dir() else set()
            plan = []
            for k, d in docs:
                n = d["q_no"] if isinstance(d["q_no"], int) and d["q_no"] not in taken else max(taken | {0}) + 1
                if not F.file_re.fullmatch("Q%d" % n):
                    raise ExpError("bad_name", "옮길 곳에 문항 번호가 모자라다(두 자리까지)")
                taken.add(n)
                plan.append((k, d, n))
            snap = self.snapshot()
            news = []
            for k, d, n in plan:                      # 먼저 모두 검사한다(하나라도 틀리면 아무것도 옮기지 않는다)
                new = copy.deepcopy(d)
                new.update(id="%s/Q%d" % (target, n), company=company, posting=posting, q_no=n)
                nref = self.ref(new["id"])
                if nref.path.exists():
                    raise ExpError("exists", "옮길 곳에 이미 있는 조립본이다: %s" % nref.file, file=nref.file)
                N = Notes()
                new = F.fit_draft(new, N)
                self._stop_if_bad(nref, N, self._draft_problems(nref, new, snap))
                news.append((self.ref(k), nref, new))
            moved = []
            for old, nref, new in news:
                self._write(nref.path, dumps(new).encode("utf-8"))
                hist = old.path.parent / HISTORY_DIR / old.path.name
                if hist.is_dir():
                    dest = nref.path.parent / HISTORY_DIR / nref.path.name
                    dest.mkdir(parents=True, exist_ok=True)
                    for p in sorted(hist.iterdir()):
                        if p.is_file() and not (dest / p.name).exists():
                            os.replace(p, dest / p.name)
                    with contextlib.suppress(OSError):
                        hist.rmdir()
                old.path.unlink()
                with contextlib.suppress(FileNotFoundError):
                    old.md.unlink()
                moved.append({"from": old.key, "to": nref.key})
            if F.posting is not None and not any(k.rpartition("/")[0] == source for k in self.draft_keys()):
                pold = self.ref("%s/%s" % (source, F.posting_stem))          # 지원서의 문항이 모두 옮겨 가면 공고도 따라간다
                pnew = self.ref("%s/%s" % (target, F.posting_stem))
                if pold.path.is_file() and not pnew.path.exists():
                    pdoc, _ = self.load(pold)
                    pdoc.update(company=company, title=posting)
                    self._write(pnew.path, dumps(pdoc).encode("utf-8"))
                    hist = pold.path.parent / HISTORY_DIR / pold.path.name
                    if hist.is_dir():
                        dest = pnew.path.parent / HISTORY_DIR / pnew.path.name
                        dest.mkdir(parents=True, exist_ok=True)
                        for p in sorted(hist.iterdir()):
                            if p.is_file() and not (dest / p.name).exists():
                                os.replace(p, dest / p.name)
                        with contextlib.suppress(OSError):
                            hist.rmdir()
                    pold.path.unlink()
                    with contextlib.suppress(FileNotFoundError):
                        pold.md.unlink()
            folder_path = self.root / DRAFT_DIR / source
            for p in (folder_path / HISTORY_DIR, folder_path):   # 비었으면 치운다(임시 파일만 남은 .기록/ 도)
                with contextlib.suppress(OSError):
                    if p.is_dir() and not any(x for x in p.iterdir() if not x.name.startswith(".tmp-")):
                        for x in p.iterdir():
                            x.unlink()
                        p.rmdir()
            self.write_rendered()
            return {"moved": moved, "key": next(m["to"] for m in moved if m["from"] == ref.key)}

    # ----- 읽는 문서

    def rendered(self, snap=None) -> dict:
        """지금 원본으로 만든 읽는 문서 전부. {자리: 글}. 읽지 못한 원본의 문서는 만들지 않는다."""
        F = self.forms
        snap = snap or self.snapshot()
        out = {}
        for pid, doc in snap.projects.items():
            out["%s/%s.md" % (EXP_DIR, pid)] = exp_render.project_md(F, doc, self.project_info(doc, snap))
        if snap.me is not None:
            out[F.me_file[:-len(".json")] + ".md"] = exp_render.me_md(F, snap.me)
        if snap.views is not None:
            out[F.views_file[:-len(".json")] + ".md"] = exp_render.views_md(F, snap.views)
        for key, doc in snap.drafts.items():
            out["%s/%s.md" % (DRAFT_DIR, key)] = exp_render.draft_md(F, doc, self.draft_info(key, doc, snap))
        for folder, doc in snap.postings.items():
            out["%s/%s/%s.md" % (DRAFT_DIR, folder, F.posting_stem)] = exp_render.posting_md(F, doc, self.posting_info(doc))
        for name, doc in snap.companies.items():
            out["%s/%s/%s.md" % (F.company_dir, name, F.company["file"][:-len(".json")])] = exp_render.company_md(F, doc)
        return out

    def stale_rendered(self, snap=None) -> list:
        """원본으로 만든 것과 다른 읽는 문서. [(자리, 까닭)]"""
        out = []
        for file, text in self.rendered(snap).items():
            path = self.root.joinpath(*file.split("/"))
            try:
                if path.read_text(encoding="utf-8") != text:
                    out.append((file, "원본으로 만든 것과 다르다"))
            except (OSError, UnicodeDecodeError):
                out.append((file, "아직 없다"))
        return out

    def write_rendered(self, snap=None) -> list:
        """읽는 문서를 다시 만든다. 달라진 것만 쓴다. 쓴 문서의 자리를 돌려준다."""
        out = []
        for file, text in self.rendered(snap).items():
            path = self.root.joinpath(*file.split("/"))
            data = text.encode("utf-8")
            try:
                same = path.read_bytes() == data
            except OSError:
                same = False
            if not same:
                self._write(path, data)
                out.append(file)
        return out

    def form_docs(self) -> dict:
        """양식 문서. {자리: 글}"""
        F = self.forms
        return {"%s/%s" % (FORM_DIR, FORM_DOCS["exp"]): exp_render.form_exp_md(F), "%s/%s" % (FORM_DIR, FORM_DOCS["draft"]): exp_render.form_draft_md(F)}

    def write_form_docs(self) -> list:
        """양식 문서를 쓴다. 양식을 엔진에서 빌려 읽는 금고라면 엔진의 방법/양식/ 에 쓴다(금고에 쓰지 않는다).
        그 밖에는 작업 폴더에 쓴다(연습 폴더에서 돌려도 엔진의 파일을 건드리지 않게)."""
        base = self.home if self.is_vault and not self.own_forms() else self.root
        out = []
        for file, text in self.form_docs().items():
            path = base.joinpath(*file.split("/"))
            if not path.exists() or path.read_text(encoding="utf-8") != text:
                self._atomic_write(path, text.encode("utf-8"), prefix=".양식-")
                out.append(file)
        return out

    # ----- 검사

    def file_report(self, ref, raw, snap) -> tuple:
        """파일 하나를 본다. (양식과 다른 것, 도구가 맞출 수 있는 것, 알릴 것)"""
        F, N = self.forms, Notes()
        doc = self._fit(ref.kind, raw, N)
        bad, loose, warn = N.of("bad"), N.of("loose"), []
        if doc is None:
            return bad, loose, warn
        if not isinstance(raw.get("form"), str):
            loose.append("form: 양식의 판이 적혀 있지 않다")
        elif raw["form"] != (F.draft_version if ref.kind in ("draft", "posting", "company") else F.version):
            warn.append("옛 판(%s)의 양식으로 쓴 파일이다" % raw["form"])
        if ref.kind == "project":
            if doc["id"] != ref.key:
                bad.append("문서의 번호(%s)가 파일 이름과 다르다" % short(doc["id"]))
            more, none = self._id_problems(doc)
            bad += more
            if none:
                loose.append("번호가 아직 없는 항목 %d개" % none)
            if doc["state"] == F.states[-1] and self.project_missing(doc):
                bad.append("%s: %s 인데 비어 있는 꼭 칸이 있다(%s)"
                           % (doc["id"], doc["state"], exp_render.missing_labels(F, self.project_missing(doc))))
            for ep in doc["episodes"]:
                if ep["state"] == F.states[-1] and self.episode_missing(ep):
                    bad.append("%s: %s 인데 비어 있는 꼭 칸이나 확인이 안 된 숫자가 있다(%s)"
                               % (ep["id"], ep["state"], exp_render.missing_labels(F, self.episode_missing(ep))))
        elif ref.kind == "views":
            bad += self._view_id_problems(doc)
            if any(v["id"] is None for v in doc["views"]):
                loose.append("번호가 아직 없는 생각이 있다")
        elif ref.kind == "draft":
            if F.frame_of(doc["frame"]) is not None:
                bad += self._draft_problems(ref, doc, snap)
                if doc["frame"] != F.frame_tag(F.frame_of(doc["frame"])):
                    warn.append("조립 틀의 판이 다르다(문서 %s, 지금 %s)" % (doc["frame"], F.frame_tag(F.frame_of(doc["frame"]))))
                over = self.overlap(ref.key, doc, snap)
                if over:
                    warn.append("같은 공고의 다른 문항과 에피소드가 겹친다: %s" % ", ".join("%s(%s)" % (e, ", ".join(o)) for e, o in sorted(over.items())))
        elif ref.kind == "posting":
            gone = sorted(set(e for r in (doc.get("analysis") or {}).get("requirements") or [] for e in r.get("episodes") or [] if e not in snap.episodes))
            if gone:
                warn.append("판단표에 없는 일화 번호가 있다: %s" % ", ".join(gone))
        return bad, loose, warn

    def _loose_snapshot(self) -> Snapshot:
        """검사할 때 쓰는 것: 양식과 조금 달라도 읽히는 데까지 읽은 경험과 조립본."""
        snap = Snapshot()
        for kind, keys, into in (("project", self.project_ids(), snap.projects), ("draft", self.draft_keys(), snap.drafts)):
            for key in keys:
                try:
                    raw = self._current(self.ref(key))[0]
                    doc = self._fit(kind, raw, Notes()) if raw is not None else None
                except ExpError:
                    continue
                if doc is not None:
                    into[key] = doc
        return snap.index(self.forms)

    def inspect(self) -> list:
        """경험/ 과 작성/ 과 양식을 본다. [(PASS · WARN · FAIL, 무엇, 어디, 덧붙임)]"""
        rows = []

        def add(level, what, where, detail=""):
            rows.append((level, what, where, detail))

        def cut(items):
            return "; ".join(items[:MAX_SHOWN]) + (" 밖에 %d곳" % (len(items) - MAX_SHOWN) if len(items) > MAX_SHOWN else "")

        if self.own_forms():
            data, broken = {}, False
            for name, path in self.form_paths().items():
                where = "%s/%s" % (FORM_DIR, path.name) if name in FORM_FILES else TYPES_FROM
                try:
                    data[name] = _read_json(path)
                except (OSError, ValueError) as e:
                    add(FAIL, "양식", where, "읽지 못했다: %s" % e)
                    broken = True
            bad = [] if broken else form_problems(data["exp"], data["draft"], data["frames"], data["types"])
            for file, msg in bad[:MAX_SHOWN * 2]:
                add(FAIL, "양식", "%s/%s" % (FORM_DIR, file) if file in FORM_FILES.values() else TYPES_FROM, msg)
            if broken or bad:
                add(WARN, "경험", EXP_DIR + "/", "양식이 틀려서 경험과 조립본은 보지 못했다")
                return rows
            for name, file in FORM_FILES.items():
                add(PASS, "양식", "%s/%s" % (FORM_DIR, file), "판 %s" % data[name].get("version"))
            for file, text in self.form_docs().items():
                path = self.root.joinpath(*file.split("/"))
                if not path.exists():
                    add(WARN, "양식", file, "아직 없다. python3 tools/jaso.py exp form 으로 만든다")
                elif path.read_text(encoding="utf-8") != text:
                    add(WARN, "양식", file, "양식에서 만든 것과 다르다(양식을 고친 뒤 다시 만들지 않았거나 손으로 고쳤다). python3 tools/jaso.py exp form")
                else:
                    add(PASS, "양식", file, "양식에서 만든 그대로다")
        exp_dir, draft_dir = self.root / EXP_DIR, self.root / DRAFT_DIR
        if not exp_dir.is_dir() and not draft_dir.is_dir():
            return rows
        try:
            F = self.forms
        except ExpError as e:
            add(FAIL, "양식", FORM_DIR + "/", e.message)
            return rows
        snap = self._loose_snapshot()
        refs = []
        known = (pathlib.PurePosixPath(F.me_file).name, pathlib.PurePosixPath(F.views_file).name)
        for p in sorted(exp_dir.glob("*.json")) if exp_dir.is_dir() else []:
            if F.project_re.fullmatch(p.stem):
                refs.append(("경험", self.ref(p.stem)))
            elif nfc(p.name) in known:
                refs.append(("경험", self.ref("me" if nfc(p.name) == known[0] else "views")))
            else:
                add(WARN, "경험", "%s/%s" % (EXP_DIR, p.name), "양식에 없는 파일 이름이다(보지 않았다). 프로젝트는 P01.json 처럼 적는다")
        for sub in sorted(draft_dir.iterdir()) if draft_dir.is_dir() else []:
            if sub.is_dir() and not sub.name.startswith(".") and not F.folder_re.fullmatch(nfc(sub.name)):
                add(WARN, "조립본", "%s/%s" % (DRAFT_DIR, sub.name), "폴더 이름이 <회사>_<공고> 모양이 아니다(보지 않았다)")
        refs += [("조립본", self.ref(key)) for key in self.draft_keys()]
        refs += [("공고", self.ref(key)) for key in self.posting_keys()]
        refs += [("회사 한 장", self.ref(key)) for key in self.company_keys()]
        for what, ref in refs:
            try:
                raw = self._current(ref)[0]
            except ExpError as e:
                add(FAIL, what, ref.file, e.message)
                continue
            bad, loose, warn = self.file_report(ref, raw, snap)
            if bad:
                add(FAIL, what, ref.file, "양식과 다르다 %d곳 → %s" % (len(bad), cut(bad)))
            if loose:
                add(FAIL, what, ref.file, "빠진 칸이나 번호가 있다 %d곳(python3 tools/jaso.py exp tidy 로 맞춘다) → %s" % (len(loose), cut(loose)))
            for w in warn:
                add(WARN, what, ref.file, w)
            if not bad and not loose:
                add(PASS, what, ref.file, "양식대로다")
        try:
            stale = self.stale_rendered()
        except ExpError as e:
            add(WARN, "읽는 문서", EXP_DIR + "/", "보지 못했다: %s" % e.message)
            return rows
        for file, why in stale:
            add(WARN, "읽는 문서", file, "%s. python3 tools/jaso.py exp render 로 다시 만든다" % why)
        if not stale and refs:
            add(PASS, "읽는 문서", "%s/, %s/" % (EXP_DIR, DRAFT_DIR), "원본으로 만든 그대로다")
        return rows

    def tidy(self) -> list:
        """손으로 쓴 파일을 양식에 맞춘다(고치기 전에 일괄 되돌리기 사본을 남긴다). [(자리, 한 일)]"""
        import exp_tidy
        return exp_tidy.run_tidy(self)

    def tidy_backups(self) -> list:
        """일괄 정리(tidy) 직전에 남긴 되돌리기 사본 목록(최신순)."""
        import exp_tidy
        return exp_tidy.list_backups(self)

    def tidy_rollback(self, stamp=None) -> dict:
        """일괄 정리(tidy) 사본으로 한 번에 되돌린다. stamp 가 없으면 가장 최근 사본."""
        import exp_tidy
        return exp_tidy.rollback(self, stamp)


# ---------------------------------------------------------------- 파이썬에서 바로 쓰는 함수

_SPACES = {}


def workspace(root=None) -> Workspace:
    """작업 폴더 하나의 Workspace. root 를 주지 않으면 금고(내 자료의 자리, tools/vault.py)를 본다.
    명령 줄과 MCP 서버와 같은 자리를 보게 해서, 자료를 금고로 옮긴 뒤 엔진 폴더에 남은 옛 사본을 몰래 고치지 않게 한다."""
    root = root or vault.root()
    key = str(pathlib.Path(root).resolve())
    if key not in _SPACES:
        _SPACES[key] = Workspace(root)
    return _SPACES[key]


def load(key, root=None):
    """문서와 hash. 예: doc, h = exp.load("P01")"""
    return workspace(root).load(key)


def load_raw(key, root=None):
    return workspace(root).load_raw(key)


def save(doc, base_hash, key=None, root=None) -> dict:
    """저장한다. 예: exp.save(doc, h). 그 사이에 파일이 바뀌었으면 ExpError(code 는 changed)."""
    return workspace(root).save(doc, base_hash, key)


def find_episode(doc, eid):
    """프로젝트 문서에서 그 번호의 에피소드를 찾는다. 없으면 None."""
    return next((e for e in doc.get("episodes") or [] if e.get("id") == eid), None)


# ---------------------------------------------------------------- 명령

def cmd_check(a, ws) -> int:
    rows = ws.inspect()
    for level, what, where, detail in rows:
        if a.quiet and level == PASS:
            continue
        print("%s %s %s%s" % (level, what, where, ": " + detail if detail else ""))
    n_fail, n_warn = sum(1 for r in rows if r[0] == FAIL), sum(1 for r in rows if r[0] == WARN)
    print("요약: PASS %d · WARN %d · FAIL %d" % (sum(1 for r in rows if r[0] == PASS), n_warn, n_fail))
    return 1 if n_fail else 0


def cmd_render(a, ws) -> int:
    snap = ws.snapshot()
    wrote = ws.write_rendered()
    for file, why in snap.errors.items():
        print("건너뜀: %s" % why)
    print("읽는 문서 %d개 가운데 %d개를 다시 만들었다." % (len(ws.rendered(snap)), len(wrote)))
    for file in wrote:
        print("- %s" % file)
    return 0


def cmd_form(a, ws) -> int:
    wrote = ws.write_form_docs()
    print("양식 문서 %d개 가운데 %d개를 다시 만들었다." % (len(ws.form_docs()), len(wrote)))
    for file in wrote:
        print("- %s" % file)
    return 0


def _fill_words(F, fill) -> str:
    return exp_render.fill_text(F, fill)


def cmd_list(a, ws) -> int:
    F, snap = ws.forms, ws.snapshot()
    got = ws.exp_list(snap)
    if not got["projects"]:
        print("프로젝트가 아직 없다. python3 tools/jaso.py exp new \"<이름>\" 으로 만든다.")
    for p in got["projects"]:
        print("%s %s [%s] %s" % (p["id"], exp_render.flat(p["title"]), p["state"], _fill_words(F, p["fill"])))
        for e in p["episodes"]:
            pieces = " ".join("%s%d" % (k, n) for k, n in e["pieces"].items())
            print("  %s %s [%s] %s · 메모 %d · 조각 %s · 숫자 %d(확인 안 됨 %d) · 답할 물음 %d%s" % (
                e["id"], exp_render.flat(e["title"]), e["state"], _fill_words(F, e["fill"]), e["memos"], pieces, e["numbers"],
                e["numbers_unchecked"], e["asks_open"], " · 쓰인 곳 " + ", ".join(e["used"]) if e["used"] else ""))
    print("%s: %s" % (F.exp["me"]["label"], "줄 %d개(확인 안 됨 %d개)" % (got["me"]["rows"], got["me"]["unchecked"]) if got["me"]["exists"] else "아직 없다"))
    print("%s: %s" % (F.exp["view"]["label"], "%d개" % got["views"]["count"] if got["views"]["exists"] else "아직 없다"))
    drafts = ws.drafts_list(snap)["folders"]
    if not drafts:
        print("조립본: 아직 없다")
    for f in drafts:
        for it in f["items"]:
            limit = "%s/%s%s" % (it["chars"], it["limit"], it["limit_unit"] or "") if it["limit"] else "%s자" % it["chars"]
            print("조립본 %s/%s [%s] %s · 빈 칸 %d · 오래된 칸 %d" % (f["folder"], it["file"], it["state"], limit, it["empty_slots"], it["stale_slots"]))
    for file, why in snap.errors.items():
        print("읽지 못함: %s" % why)
    return 0


def cmd_show(a, ws) -> int:
    F, snap = ws.forms, ws.snapshot()
    key = nfc(a.id)
    if key in snap.episodes:
        doc = next(d for d in snap.projects.values() if any(e["id"] == key for e in d["episodes"]))
        print("\n".join(exp_render.episode_lines(F, snap.episodes[key], ws.project_info(doc, snap))))
        return 0
    ref = ws.ref(key)
    doc, _ = ws.load(ref)
    if ref.kind == "project":
        print(exp_render.project_md(F, doc, ws.project_info(doc, snap)), end="")
    elif ref.kind == "draft":
        print(exp_render.draft_md(F, doc, ws.draft_info(ref.key, doc, snap)), end="")
    elif ref.kind == "posting":
        print(exp_render.posting_md(F, doc, ws.posting_info(doc)), end="")
    elif ref.kind == "company":
        print(exp_render.company_md(F, doc), end="")
    else:
        print((exp_render.me_md if ref.kind == "me" else exp_render.views_md)(F, doc), end="")
    return 0


def cmd_posting_list(a, ws) -> int:
    rows = ws.postings_list()
    if a.json:
        print(json.dumps(rows, ensure_ascii=False, indent=1))
        return 0
    if not rows:
        print("공고가 있는 지원서가 없다. 새 문항 창의 '회사와 공고'에서 공고 원문을 넣는다")
        return 0
    for p in rows:
        d = "마감 없음" if p["dday"] is None else ("D-%d" % p["dday"] if p["dday"] > 0 else ("오늘 마감" if p["dday"] == 0 else "마감 지남"))
        c = " · ".join("%s %d" % kv for kv in p["counts"].items())
        print("%s  %s  %s  %s  문항 %d개 · 빈 칸 %d  회사 한 장 %s" % (p["folder"], d, "분석함(%s)" % c if p["analyzed"] else ("분석 전" if p["has_text"] else "원문 없음"),
                                                         p["deadline"] or "", len(p["drafts"]), p["empty_slots"], "있음" if p["company_card"] else "없음"))
    return 0


def _read_put_file(path):
    try:
        return json.loads(pathlib.Path(path).read_text(encoding="utf-8"))
    except (OSError, ValueError) as e:
        raise ExpError("bad", "넣을 파일을 읽지 못했다: %s" % e)


def cmd_posting_put(a, ws) -> int:
    view = ws.posting_put(a.folder, _read_put_file(a.file), a.by)
    c = " · ".join("%s %d" % kv for kv in view["info"]["counts"].items())
    print("넣었다: %s (%s). 화면의 문항 위 회사 줄을 펴면 판단표가 보인다" % (view["file"], c))
    return 0


def cmd_company_put(a, ws) -> int:
    view = ws.company_put(a.name, _read_put_file(a.file), a.by)
    print("넣었다: %s (새 사실 %d개, 모두 확인 필요. 받기는 사용자가 화면에서 한다)" % (view["file"], view["added"]))
    return 0


def cmd_gaps(a, ws) -> int:
    F, snap = ws.forms, ws.snapshot()
    print("[문항 유형마다 답할 수 있는 에피소드]")
    print("유형 | 에피소드 | 그 가운데 %s | 조각이 있는 것 | 합격 글의 답변 수" % F.states[-1])
    for row in ws.cover(snap):
        print("%s | %d | %d | %d | %s" % (row["type"], row["episodes"], row["fixed"], row["with_pieces"],
                                         "-" if row["corpus_answers"] is None else row["corpus_answers"]))
    print("")
    print("[에피소드마다 모자란 %s 칸]" % F.must)
    if not snap.episodes:
        print("에피소드가 아직 없다.")
    for eid, ep in snap.episodes.items():
        miss = ws.episode_missing(ep)
        print("%s [%s]: %s" % (eid, ep["state"], exp_render.missing_labels(F, miss) if miss else "없음"))
    print("")
    print("[답하지 않은 물음]")
    n = 0
    for eid, ep in snap.episodes.items():
        for ask in ep["asks"]:
            if not ask["done"] and blank(ask["a"]):
                n += 1
                q = exp_render.flat(ask["q"])
                print("%s: %s" % (eid, q if len(q) <= 80 else q[:79] + "…"))
    if not n:
        print("없음")
    return 0


def cmd_new(a, ws) -> int:
    got = ws.new_project(a.title)
    print("만듦: %s (%s). 에피소드는 %s exp episode %s \"<이름>\" 으로 더한다." % (got["doc"]["id"], got["file"], vault.command(), got["doc"]["id"]))
    return 0


def cmd_episode(a, ws) -> int:
    got = ws.add_episode(a.project, a.title)
    print("만듦: %s (%s)" % (got["doc"]["episodes"][-1]["id"], got["file"]))
    return 0


def cmd_tidy(a, ws) -> int:
    if getattr(a, "list_backups", False):
        rows = ws.tidy_backups()
        if not rows:
            print("남아 있는 일괄 정리 사본이 없다.")
            return 0
        for row in rows:
            print("%s  (%s · 전체 %d개 · 바뀐 파일 %d개)" % (row["stamp"], row["created_at"], row["count"], len(row["changed"])))
        return 0
    if getattr(a, "rollback", None) is not None:
        got = ws.tidy_rollback(a.rollback or None)
        print("되돌렸다(%s): 파일 %d개" % (got["stamp"], len(got["files"])))
        return 0
    rows = ws.tidy()
    for file, did in rows:
        print("%s: %s" % (file, did))
    stamp = getattr(ws, "last_tidy_backup", None)
    if stamp:
        print("사본을 남겼다(%s). 되돌리려면: %s exp tidy --rollback %s" % (stamp, vault.command(), stamp))
    print("%d개를 봤다. 못 맞춘 것은 파일을 고친 뒤 다시 돌린다." % len(rows) if any(d.startswith("못") for _, d in rows) else "%d개를 봤다." % len(rows))
    return 1 if any(d.startswith("못") for _, d in rows) else 0


def cmd_sample(a, ws) -> int:
    import exp_sample
    made = exp_sample.make(ws)
    print("지어낸 보기 자료를 만들었다: %s" % ws.root)
    for file in made:
        print("- %s" % file)
    return 0


def cmd_arrange_list(a, ws) -> int:
    rows = ws.arrange_list()
    if not rows:
        print("정리 요청이 없다")
        return 0
    print("정리 요청 %d개 (글은 찍지 않는다. 읽으려면 show <번호>)" % len(rows))
    for r in rows:
        done = sum(1 for n in r["answers"].values() if n)
        print("  %-7s 요청 %s · 답한 물음 %d/%d · 글자 %d · 메모 %d · %s" % (r["id"], r["asked"] or "?", done, len(r["answers"]),
                                                               sum(r["answers"].values()), r["memos"], short(r["title"])))
    return 0


def cmd_arrange_put(a, ws) -> int:
    data = _read_put_file(a.file)
    if not isinstance(data, dict):
        print("멈춤: %s 가 묶음({…})이 아니다" % a.file)
        return 1
    ws.arrange_put(nfc(a.id), data, a.by, force=a.force)
    print("넣었다: %s 의 AI 초안(%s). 사용자가 글 쓰는 프로그램에서 받기 · 고쳐서 받기 · 버리기를 고른다" % (a.id, a.by))
    return 0


def cmd_prefill_list(a, ws) -> int:
    rows = ws.prefill_list()
    if not rows:
        print("예전 글을 넣을 물음이 남은 에피소드가 없다")
        return 0
    print("예전 글을 넣을 수 있는 에피소드 %d개 (글은 찍지 않는다. 읽으려면 show <번호>)" % len(rows))
    for r in rows:
        print("  %-7s 예전 글 %d개 · %d자 · 넣을 수 있는 물음 %s%s · %s" % (r["id"], r["sources"], r["chars"], ", ".join(r["open"]),
                                                                (" · 넣은 물음 " + ", ".join(r["done"])) if r["done"] else "", short(r["title"])))
    return 0


def cmd_prefill_put(a, ws) -> int:
    data = _read_put_file(a.file)
    if not isinstance(data, dict):
        print("멈춤: %s 가 묶음({…})이 아니다" % a.file)
        return 1
    data = dict((nfc(k), [nfc(x) for x in v] if isinstance(v, list) else v) for k, v in data.items())
    got = ws.prefill_put(nfc(a.id), data, a.by, dry=a.dry)
    rep = got.get("prefill", got)
    word = "넣을 것(보기만 함)" if a.dry else "넣었다"
    for k, v in rep["put"].items():
        print("%s %s: %d자 ← %s" % (word, k, v["chars"], " / ".join(v["from"])))
    for k, why in rep["skipped"].items():
        print("건너뜀 %s: %s" % (k, why))
    if not rep["put"]:
        print("넣은 물음이 없다")
    return 0


def cmd_ai_mark(a, ws) -> int:
    got = ws.ai_mark(nfc(a.target))
    if not got:
        print("새로 적은 칸이 없다(빈 값이거나 이미 적혀 있다)")
        return 0
    for eid, keys in got.items():
        print("AI가 붙임으로 적었다: %s %s" % (eid, ", ".join(keys)))
    return 0


def cmd_attach(a, ws) -> int:
    src = pathlib.Path(a.file).expanduser()
    if not src.is_file():
        print("멈춤: 파일이 없다: %s" % src)
        return 1
    got = ws.attach(nfc(a.project), src.name, src.read_bytes())["attached"]
    print("%s: %s (%d바이트)" % ("복사해 넣었다" if got["copied"] else "같은 파일이 이미 있어 그것을 이었다", got["file"], got["size"]))
    print("산출물 표에 한 줄을 더했다. '보여 줘도 되나'는 '%s'(으)로 넣었다(사용자가 바꾼다)" % EVIDENCE_PUBLIC if got["added"]
          else "산출물 표에 이미 있는 줄이다")
    return 0


def cmd_inbox(a, ws) -> int:
    rows = ws.inbox()
    if not rows:
        print("넣는 곳(%s/)에 파일이 없다" % INBOX_DIR)
        return 0
    new = [r for r in rows if not r["read"]]
    print("넣는 곳: 파일 %d개 (새로 넣음 %d, 읽음 %d)" % (len(rows), len(new), len(rows) - len(new)))
    for r in rows:
        tag = "새로 넣음" if not r["read"] else "읽음 %s · %s%s" % (r["read"]["at"], r["read"]["by"], (" → " + ", ".join(r["read"]["made"])) if r["read"]["made"] else "")
        print("  %s  (%d바이트)  %s" % (r["name"], r["size"], tag))
    return 0


def cmd_inbox_done(a, ws) -> int:
    made = [m.strip() for m in (a.made or "").split(",") if m.strip()]
    got = ws.inbox_done(a.name, a.by, made)
    print("장부에 적었다: %s (%s, %s)" % (got["name"], got["by"], got["at"]))
    return 0


def cmd_match(a, ws) -> int:
    """문항에 맞는 경험의 차례(글 쓰는 프로그램의 자소서 완성 방과 같은 규칙). 조각의 문장은 찍지 않는다."""
    if a.draft:
        got = ws.match_draft(nfc(a.draft))
    elif a.question:
        types = [t.strip() for t in (a.types or "").split(",") if t.strip()]
        bad = [t for t in types if t not in ws.forms.type_names]
        if bad:
            print("멈춤: 사전에 없는 문항 유형이다: %s" % ", ".join(bad))
            return 1
        got = ws.match(nfc(a.question), types or None)
    else:
        print("멈춤: --draft <회사>_<공고>/Q1 이나 --question \"<문항>\" 을 준다")
        return 1
    if a.json:
        print(json.dumps(got, ensure_ascii=False, indent=1))
        return 0
    F = ws.forms
    print("문항 유형: %s · 먼저 보이는 수 %d" % (", ".join(got["types"]), got["show"]))
    if not got["items"]:
        print("경험이 아직 없다")
    for i, it in enumerate(got["items"], 1):
        why = []
        if it["type_hit"]:
            why.append("유형 %s" % ", ".join(it["type_hit"]))
        if it["words"]:
            why.append("낱말 " + ", ".join("%s→%s" % (w["word"], w["skill"]) for w in it["words"]))
        have = ", ".join("%s %d" % (s["label"], it["pieces"].get(s["key"], 0)) for s in F.exp["piece"]["slots"])
        used = []
        if it["in_this"]:
            used.append("이 문항에 씀")
        if it["here"]:
            used.append("같은 지원서 %s에 씀" % ", ".join(it["here"]))
        if it["elsewhere"]:
            used.append("다른 지원서 %d곳" % len(it["elsewhere"]))
        print("%s%2d. %s %s · %s" % ("*" if i <= got["show"] else " ", i, it["id"], short(it["title"]), " · ".join(why) or "겹치는 것 없음"))
        print("      조각: %s (%d자)%s" % (have, it["chars"], " · " + " · ".join(used) if used else ""))
    return 0


def cmd_draft_move(a, ws) -> int:
    got = ws.move_draft(nfc(a.draft), a.company, a.posting, together=not a.alone)
    for m in got["moved"]:
        print("옮김: %s → %s" % (m["from"], m["to"]))
    return 0


def cmd_new_draft(a, ws) -> int:
    """문항과 글자 수로 조립본을 만든다(자소서 완성 방의 새 문항과 같다). 회사 · 공고 · 문항 번호는 비워도 된다."""
    types = [t.strip() for t in (a.types or "").split(",") if t.strip()] or None
    got = ws.new_draft(nfc(a.company or ""), nfc(a.posting or ""), a.q_no, nfc(a.question), a.limit, a.unit, a.rule, types)
    d = got["doc"]
    print("만듦: %s (%s) · 문항 유형 %s · 칸 %d개" % (d["id"], got["file"], ", ".join(d["types"]), len(d["slots"])))
    print("맞는 경험은 %s exp match --draft \"%s\" 로 본다." % (vault.command(), d["id"]))
    return 0


def main(argv=None) -> int:
    osutil.configure_utf8_stdio()
    ap = argparse.ArgumentParser(description="경험 도구: 내 경험 DB(경험/)와 조립본(작성/)을 검사하고, 읽는 문서를 만들고, 모자란 것을 보여 준다")
    ap.add_argument("--root", default=None, help="작업 폴더(주지 않으면 금고. 시험과 화면 개발에서만 바꾼다)")
    sub = ap.add_subparsers(dest="cmd", metavar="명령")
    cp = sub.add_parser("check", help="경험/ 과 작성/ 의 json 이 양식대로인지, 읽는 문서가 원본 그대로인지 본다")
    cp.add_argument("--quiet", action="store_true", help="WARN, FAIL 과 요약만 찍는다")
    cp.set_defaults(fn=cmd_check)
    sub.add_parser("render", help="읽는 문서(.md)를 다시 만든다").set_defaults(fn=cmd_render)
    sub.add_parser("form", help="양식 문서(방법/양식/경험카드.md, 문항파일.md)를 양식에서 다시 만든다").set_defaults(fn=cmd_form)
    sub.add_parser("list", help="프로젝트와 에피소드, 채움 정도, 조립본").set_defaults(fn=cmd_list)
    sp = sub.add_parser("show", help="에피소드나 조립본 하나를 읽기 좋게 화면에")
    sp.add_argument("id", help="P01-E1, P01, <회사>_<공고>/Q1, <회사>_<공고>/공고, 대상/<회사>, me, views")
    sp.set_defaults(fn=cmd_show)
    sub.add_parser("gaps", help="문항 유형마다 답할 수 있는 에피소드, 에피소드마다 모자란 꼭 칸, 답하지 않은 물음").set_defaults(fn=cmd_gaps)
    np_ = sub.add_parser("new", help="새 프로젝트를 만든다")
    np_.add_argument("title", help="프로젝트의 이름")
    np_.set_defaults(fn=cmd_new)
    ep = sub.add_parser("episode", help="프로젝트에 새 에피소드를 더한다")
    ep.add_argument("project", help="프로젝트 번호(P01)")
    ep.add_argument("title", help="에피소드의 이름")
    ep.set_defaults(fn=cmd_episode)
    tp = sub.add_parser("tidy", help="손으로 쓴 파일을 양식에 맞춘다(고치기 전 사본 남김, --rollback 으로 일괄 되돌리기)")
    tp.add_argument("--rollback", nargs="?", const="", default=None, metavar="시각", help="일괄 정리 직전 사본으로 되돌린다(시각을 빼면 가장 최근 사본)")
    tp.add_argument("--list-backups", action="store_true", help="되돌릴 수 있는 일괄 정리 사본 목록을 본다")
    tp.set_defaults(fn=cmd_tidy)
    sub.add_parser("sample", help="지어낸 보기 자료로 연습용 작업 폴더를 만든다(--root 와 함께)").set_defaults(fn=cmd_sample)
    sub.add_parser("arrange-list", help="정리 요청이 붙은 에피소드(글은 찍지 않는다)").set_defaults(fn=cmd_arrange_list)
    ap_ = sub.add_parser("arrange-put", help="정리 요청에 AI 초안을 넣는다(에이전트가 쓴다. 사용자의 글에 없는 숫자는 받지 않는다)")
    ap_.add_argument("id", help="에피소드 번호(P01-E1)")
    ap_.add_argument("--file", required=True, help="AI 초안 json(양식 episode.arranged 의 칸)")
    ap_.add_argument("--by", required=True, help="초안을 만든 AI(예: Codex)")
    ap_.add_argument("--force", action="store_true", help="이미 받았거나 버린 초안 자리에도 새로 넣는다")
    ap_.set_defaults(fn=cmd_arrange_put)
    pl = sub.add_parser("prefill-list", help="예전 글을 물음에 넣을 수 있는 에피소드(글은 찍지 않는다)")
    pl.set_defaults(fn=cmd_prefill_list)
    pp = sub.add_parser("prefill-put", help="예전 글의 문장을 글자 그대로 물음의 빈 답에 넣는다(에이전트가 쓴다. 다른 글자가 섞이면 받지 않는다)")
    pp.add_argument("id", help="에피소드 번호(P01-E1)")
    pp.add_argument("--file", required=True, help="{물음 key: [글 조각, …]} json. 조각은 예전 글에 글자 그대로 있고 문장이나 마디의 경계에서 자른 것")
    pp.add_argument("--by", required=True, help="넣는 AI(예: Codex)")
    pp.add_argument("--dry", action="store_true", help="보기만 하고 쓰지 않는다")
    pp.set_defaults(fn=cmd_prefill_put)
    am = sub.add_parser("ai-mark", help="AI가 붙인 이름 · 한 줄 요약 · 문항 유형 · 역량 · 기술과 도구를 'AI가 붙임'으로 적는다(지금 값 그대로)")
    am.add_argument("target", help="프로젝트(P01)나 에피소드(P01-E1) 번호")
    am.set_defaults(fn=cmd_ai_mark)
    at = sub.add_parser("attach", help="증빙 파일을 금고의 증빙/<프로젝트>/ 에 복사해 넣고 산출물 표에 잇는다(원래 파일은 그대로)")
    at.add_argument("project", help="프로젝트 번호(P01)")
    at.add_argument("file", help="넣을 파일")
    at.set_defaults(fn=cmd_attach)
    sub.add_parser("inbox", help="넣는 곳의 파일과, AI가 이미 읽었는지(글은 찍지 않는다)").set_defaults(fn=cmd_inbox)
    idn = sub.add_parser("inbox-done", help="넣는 곳의 파일 하나를 AI가 읽었다고 장부에 적는다(다시 읽지 않게)")
    idn.add_argument("name", help="넣는 곳 안의 파일 이름(inbox 에 찍힌 그대로)")
    idn.add_argument("--by", required=True, help="읽은 AI(예: Codex)")
    idn.add_argument("--made", help="거기서 만든 것의 번호들(쉼표로. 예: P11,P11-E1)")
    idn.set_defaults(fn=cmd_inbox_done)
    mt = sub.add_parser("match", help="문항에 맞는 경험의 차례(자소서 완성 방과 같은 규칙. 조각의 문장은 찍지 않는다)")
    mt.add_argument("--draft", help="조립본(<회사>_<공고>/Q1). 그 문항과 유형으로 본다")
    mt.add_argument("--question", help="문항 글(조립본 없이 볼 때)")
    mt.add_argument("--types", help="문항 유형(쉼표로). 주지 않으면 낱말 규칙으로 단다")
    mt.add_argument("--json", action="store_true", help="json 으로 찍는다")
    mt.set_defaults(fn=cmd_match)
    mv = sub.add_parser("draft-move", help="회사와 공고를 나중에 적을 때: 조립본을 <회사>_<공고> 폴더로 옮긴다(같은 지원서의 문항을 함께)")
    mv.add_argument("draft", help="조립본(<회사>_<공고>/Q1)")
    mv.add_argument("--company", required=True, help="회사")
    mv.add_argument("--posting", required=True, help="공고")
    mv.add_argument("--alone", action="store_true", help="이 문항만 옮긴다")
    mv.set_defaults(fn=cmd_draft_move)
    nd = sub.add_parser("new-draft", help="문항과 글자 수로 조립본을 만든다(회사 · 공고 · 번호는 비우면 회사 미정 · 오늘 날짜 · 다음 번호)")
    nd.add_argument("--question", required=True, help="문항 글(지원서에 적힌 그대로)")
    nd.add_argument("--limit", type=int, help="글자 수 제한")
    nd.add_argument("--unit", help="단위(자 · byte). 주지 않으면 자")
    nd.add_argument("--rule", help="세는 법(공백 포함 · 공백 제외 · 미확인). 주지 않으면 미확인")
    nd.add_argument("--company", help="회사")
    nd.add_argument("--posting", help="공고")
    nd.add_argument("--q-no", type=int, dest="q_no", help="문항 번호")
    nd.add_argument("--types", help="문항 유형(쉼표로). 주지 않으면 낱말 규칙으로 단다")
    nd.set_defaults(fn=cmd_new_draft)
    pls = sub.add_parser("posting-list", help="공고가 있는 지원서(마감이 가까운 차례. 공고의 글은 찍지 않는다)")
    pls.add_argument("--json", action="store_true", help="json 으로 찍는다")
    pls.set_defaults(fn=cmd_posting_list)
    ppt = sub.add_parser("posting-put", help="'공고 분석해 줘': AI가 만든 판단표와 AI 의견을 공고에 넣는다(요건은 공고 원문에 글자 그대로 있어야 한다)")
    ppt.add_argument("folder", help="지원서 폴더(<회사>_<공고>)")
    ppt.add_argument("--file", required=True, help="분석 json(양식 조립본.json 의 posting.analysis 의 칸. by 와 at 은 도구가 적는다)")
    ppt.add_argument("--by", required=True, help="만든 AI(예: Codex)")
    ppt.set_defaults(fn=cmd_posting_put)
    cpt = sub.add_parser("company-put", help="'이 회사 조사해 줘': 공식 자료에서 찾은 사실을 '확인 필요'로 회사 한 장에 더한다")
    cpt.add_argument("name", help="회사 이름")
    cpt.add_argument("--file", required=True, help="사실 json 목록(양식 조립본.json 의 company.fact 의 칸)")
    cpt.add_argument("--by", required=True, help="넣는 AI(예: Codex)")
    cpt.set_defaults(fn=cmd_company_put)
    a = ap.parse_args(argv)
    if not getattr(a, "fn", None):
        ap.print_help()
        return 0
    try:
        return a.fn(a, Workspace(a.root or vault.root()))
    except vault.VaultError as e:
        print("멈춤: %s" % e.message)
        return 1
    except ExpError as e:
        print("멈춤: %s" % e.message)
        return 1


if __name__ == "__main__":
    sys.exit(main())
