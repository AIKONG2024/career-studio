#!/usr/bin/env python3
"""사전 읽는 공용 모듈.

회사, 직무군, 문항 유형 같은 태그와 그 규칙은 방법/사전/*.json 한 곳에서만 정한다(자소서 약속 4장).
정리기, 계측기, 검사기, 수집기는 자기 안에 규칙 표를 두지 않고 이 모듈로 사전을 읽어 쓴다.

사용법 (작업 폴더에서):
  python3 tools/lexicon.py check                   사전 파일의 모양과 정규식을 본다
  python3 tools/lexicon.py tags                    방법/태그.md 를 사전에서 다시 만든다
  python3 tools/lexicon.py company 현대자동차 "기아 오토랜드"   회사 이름이 어느 회사로 잡히는지 본다
  python3 tools/lexicon.py role 생산기술 "SW 개발"   직무 이름이 어느 직무군으로 잡히는지 본다(수집 2순위인지, 가까운 직무인지도)
  python3 tools/lexicon.py merge 제안.json          회사 제안 파일을 회사 사전에 넣으면 무엇이 바뀌는지 본다(쓰지 않는다)
  python3 tools/lexicon.py merge 제안.json --write  실제로 회사 사전에 넣는다

코드에서:
  import lexicon
  lexicon.company("현대자동차(주)")     그 회사의 사전 항목(dict) 또는 None
  lexicon.company_mentions(글)          글 속에 나온 회사 이름들(회사 사전의 name · aliases. plain_words 는 찾지 않는다)
  lexicon.model_companies()            모범 집합에 드는 회사들
  lexicon.role_group("생산기술")        "생산·제조"
  lexicon.is_tech_role("공정기술 엔지니어")   수집 2순위(제조·기술 직무)인가
  lexicon.is_near_role("스마트팩토리 SW")    모범 집합에서 가장 가까운 직무(AI·데이터·SW)인가
  lexicon.model_near(회사 이름, 직무)    모범 집합 안의 가까움(정리본의 model_near). 모범 집합이 아니면 None
  lexicon.target_companies()           지원할 만한 회사들(모범 집합 가운데 수집기가 기업명 검색을 도는 회사)
  lexicon.word_rules()                 낱말 계측기가 쓰는 규칙과 문턱(낱말 사전을 쓰기 좋게 푼 것)

지키는 것:
  - 사전 파일이 깨졌거나 정규식이 틀리면 어느 파일의 어느 항목인지 알려 주며 멈춘다(LexiconError).
  - 사전에서 읽은 값은 고치지 않는다. 사전을 바꾸려면 파일을 고치고 태그.md 를 다시 만든다.
  - 파이썬 표준 라이브러리만 쓴다(3.9 이상).
"""
import argparse
import datetime
import json
import os
import pathlib
import re
import sys

ROOT = pathlib.Path(__file__).resolve().parents[1]
DIR = ROOT / "방법" / "사전"
TAGS_MD = ROOT / "방법" / "태그.md"

# 사전 이름(파일은 <이름>.json). 태그.md 에도 이 차례로 적는다
NAMES = ["회사", "직무군", "문항유형", "지적유형", "끝맺음", "잇는말", "문체패턴", "역할칸", "관계", "칸값", "낱말"]
TITLES = {"회사": "회사", "직무군": "직무군", "문항유형": "문항 유형", "지적유형": "지적 유형", "끝맺음": "끝맺음",
          "잇는말": "잇는 말", "문체패턴": "문체 패턴", "역할칸": "역할 칸", "관계": "앞 문장과의 관계", "칸값": "칸 값",
          "낱말": "낱말"}

# 회사 항목의 칸(이 차례로 적는다)과 비워 두었을 때의 값
COMPANY_KEYS = ["name", "aliases", "match", "group", "size", "industry", "ulsan", "ulsan_site", "model", "model_reason", "basis"]
COMPANY_DEFAULT = {"aliases": [], "match": None, "group": None, "size": "모름", "industry": None, "ulsan": None,
                   "ulsan_site": None, "model": False, "model_reason": None, "basis": []}
COMPANY_OPTIONAL = ["memo"]
# 끝맺음 값은 계측기의 classify_ending 이 이 이름으로 돌려준다. 사전의 값 이름이 이것과 다르면 안 된다
ENDING_NAMES = ["과거", "현재", "다짐", "바람", "생각", "이름씨 끝", "물음", "그 밖"]
ENDING_TABLES = ["ask", "wish", "will", "will_after_rieul", "past_after_ssang", "past_not", "think", "order", "open", "noun_yo"]
ENDING_PLAIN = ["past_not", "noun_yo"]      # 정규식이 아니라 글자·낱말 그대로인 목록
CONNECT_PARTS = ["head", "first_person", "connectors"]
# 모범 집합 안의 가까움(정리본의 model_near)을 가르는 때. 칸값 사전의 model_near 값마다 rule 에 이 가운데 하나를 적는다.
# 값의 이름과 보는 차례는 사전이 정한다(위에서부터 먼저 맞는 값). 여기에는 "언제 맞는가"만 둔다
#   near_role  직무가 가까운 직무다(직무군 사전의 near_groups, near_extra)
#   target     회사가 지원할 만한 회사다(칸값 사전 model_reason 값의 target 이 true 인 까닭으로 든 회사)
#   rest       모범 집합의 나머지 글. 늘 맞으므로 맨 뒤에 둔다
NEAR_RULES = ["near_role", "target", "rest"]
# 낱말 사전(낱말.json)에서 낱말 계측기(tools/analyze/words.py)가 읽는 칸
WORD_ANALYZER_KEYS = ["name", "package", "version", "model", "license"]      # 형태소 분석기를 적는 칸(모두 글자)
WORD_JOIN_KEYS = ["roots", "prefix", "noun_suffix", "drop_suffix", "verb_suffix", "adjective_suffix", "adverb_suffix"]
# 문턱의 이름과 값의 갈래. count 는 0 이상의 정수, share 는 0~1 의 비율, number 는 0 이상의 수다.
# 이름은 계측기가 읽는 이름이라 여기와 사전이 같아야 한다(빠지거나 모르는 이름이 있으면 알린다). 값과 뜻은 사전에만 있다
WORD_THRESHOLDS = [
    ("floor_records", "count"), ("floor_companies", "count"), ("company_top_share", "share"), ("company_name_share", "share"),
    ("key_min_ll", "number"), ("key_min_count", "count"), ("key_min_records", "count"), ("key_zero", "number"), ("key_top", "count"),
    ("key_common_times", "number"), ("echo_share", "share"), ("slot_min_records", "count"),
    ("phrase_min_n", "count"), ("phrase_max_n", "count"), ("phrase_per_million", "number"), ("phrase_records", "count"),
    ("phrase_companies", "count"), ("phrase_small_max_records", "count"), ("phrase_small_per_million", "number"),
    ("phrase_small_records", "count"), ("phrase_small_companies", "count"), ("phrase_group_min_records", "count"),
    ("phrase_subsume", "share"), ("phrase_min_words", "count"), ("phrase_max_placeholders", "count"), ("phrase_edge_share", "share"),
    ("phrase_echo_share", "share"), ("phrase_top", "count"), ("phrase_key_top", "count"),
    ("pair_window", "count"), ("pair_min_count", "count"), ("pair_min_records", "count"), ("pair_top", "count"), ("pair_nouns", "count"),
    ("pair_shown_records", "count"), ("mattr_window", "count")]
WORD_KIND_TEXT = {"count": "0 이상의 정수", "share": "0 과 1 사이의 수", "number": "0 이상의 수"}

ZW_RE = re.compile("[\u200b\u200c\u200d\u2060\ufeff]")
PAREN_RE = re.compile("[(（][^()（）]*[)）]")
CORP_RE = re.compile("\\(주\\)|㈜|주식회사|\\s")
DATE_RE = re.compile("^\\d{4}-\\d{2}-\\d{2}$")
PATTERN_ID_RE = re.compile("^W\\d{2,}$")


class LexiconError(Exception):
    """사전 파일이 없거나 깨졌거나 규칙이 틀렸다. 글에 어느 파일의 어느 항목인지 들어 있다."""


def _clean(s) -> str:
    """줄바꿈과 빈칸의 종류를 하나로 맞추고 보이지 않는 글자를 뺀다(정리기의 clean_text 와 같다)."""
    s = (s or "").replace("\r\n", "\n").replace("\r", "\n")
    s = s.replace("\u00a0", " ").replace("\u3000", " ").replace("\t", " ")
    return ZW_RE.sub("", s)


def company_plain(name) -> str:
    """회사 이름에서 "(주)", "㈜", "주식회사", 빈칸을 뗀다. match 정규식은 이 이름에 댄다."""
    return CORP_RE.sub("", _clean(name))


def company_key(name) -> str:
    """완전히 같은지 볼 때 쓰는 이름: 괄호 속 말까지 떼고 대문자로 맞춘다."""
    return CORP_RE.sub("", PAREN_RE.sub("", _clean(name))).upper()


def _show(v) -> str:
    return json.dumps(v, ensure_ascii=False)


# ---------------------------------------------------------------- 사전의 모양 보기
# 아래 _check_* 는 사전 하나의 내용을 보고 틀린 곳을 add(자리, 까닭)로 알린다. 읽을 때(load)는 첫 번째 틀린 곳에서 멈추고,
# 검사기(tools/check.py)는 모두 모아서 보여 준다.

def _regex(pattern, add, where, flags=0, wrap="%s"):
    if not isinstance(pattern, str) or not pattern:
        add(where, "정규식이 비었거나 글자가 아니다: %s" % _show(pattern))
        return None
    try:
        return re.compile(wrap % pattern, flags)
    except re.error as e:
        add(where, "정규식이 틀렸다: %s (%s)" % (pattern, e))
        return None


def _items(data, key, add, need=()):
    """data[key] 가 dict 의 목록인지 보고, 그런 항목만 (번호, 자리, 항목)으로 돌려준다."""
    v = data.get(key)
    if not isinstance(v, list):
        add(key, "목록이 없다")
        return []
    out = []
    for i, it in enumerate(v):
        where = "%s[%d]" % (key, i)
        if not isinstance(it, dict):
            add(where, "항목이 {…} 모양이 아니다")
            continue
        label = it.get("id") or it.get("name") or it.get("group")
        if isinstance(label, str) and label:
            where += "(%s)" % label
        miss = [k for k in need if k not in it]
        if miss:
            add(where, "칸이 빠졌다: %s" % ", ".join(miss))
            continue
        out.append((i, where, it))
    return out


def _names(items, add, key="name"):
    """이름이 글자인지, 겹치지 않는지 본다. 이름 목록을 돌려준다."""
    seen = []
    for _, where, it in items:
        n = it.get(key)
        if not isinstance(n, str) or not n.strip():
            add(where, "%s 이 비었다" % key)
        elif n in seen:
            add(where, "%s 이 겹친다: %s" % (key, n))
        else:
            seen.append(n)
    return seen


def _patterns(it, add, where, flags=0, key="patterns", empty_ok=False):
    v = it.get(key)
    if not isinstance(v, list) or (not v and not empty_ok):
        add("%s.%s" % (where, key), "정규식 목록이 없다")
        return
    for k, p in enumerate(v):
        _regex(p, add, "%s.%s[%d]" % (where, key, k), flags)


def _check_head(data, add):
    if not isinstance(data, dict):
        add("맨 위", "{…} 모양이 아니다")
        return False
    for k in ("version", "note"):
        if not isinstance(data.get(k), str) or not data[k].strip():
            add(k, "맨 위에 %s 가 없다" % k)
    if not isinstance(data.get("updated"), str) or not DATE_RE.match(data["updated"]):
        add("updated", "맨 위의 updated 가 YYYY-MM-DD 모양이 아니다: %s" % _show(data.get("updated")))
    return True


def _check_values(data, add, key="values"):
    items = _items(data, key, add, need=("name", "meaning"))
    _names(items, add)
    for _, where, it in items:
        if not isinstance(it.get("meaning"), str):
            add(where + ".meaning", "뜻이 글자가 아니다")
    return items


def _check_company(data, add, sizes=None, reasons=None):
    keys = {}
    groups, names = set(), set()
    for _, where, it in _items(data, "companies", add, need=("name",)):
        name = it.get("name")
        if not isinstance(name, str) or not company_key(name):
            add(where, "name 이 비었다")
            continue
        extra = [k for k in it if k not in COMPANY_KEYS and k not in COMPANY_OPTIONAL]
        miss = [k for k in COMPANY_KEYS if k not in it]
        if extra:
            add(where, "모르는 칸이 있다: %s" % ", ".join(extra))
        if miss:
            add(where, "칸이 빠졌다: %s" % ", ".join(miss))
        aliases = it.get("aliases")
        if not isinstance(aliases, list) or not all(isinstance(a, str) and company_key(a) for a in aliases):
            add(where + ".aliases", "글자의 목록이 아니다")
            aliases = []
        for n in [name] + aliases:
            k = company_key(n)
            if k in keys and keys[k] != name:
                add(where, "이름이 다른 회사와 겹친다: %s (%s)" % (n, keys[k]))
            keys[k] = name
        if it.get("match") is not None:
            _regex(it["match"], add, where + ".match", re.I)
        for k in ("group", "industry", "ulsan_site", "model_reason"):
            if it.get(k) is not None and (not isinstance(it[k], str) or not it[k].strip()):
                add("%s.%s" % (where, k), "글자 또는 null 이어야 한다: %s" % _show(it[k]))
        if sizes is not None and it.get("size") not in sizes:
            add(where + ".size", "%s 가운데 하나여야 한다: %s" % ("·".join(sizes), _show(it.get("size"))))
        if it.get("ulsan") not in (True, False, None):
            add(where + ".ulsan", "true, false, null 가운데 하나여야 한다: %s" % _show(it.get("ulsan")))
        if not isinstance(it.get("model"), bool):
            add(where + ".model", "true 또는 false 여야 한다: %s" % _show(it.get("model")))
        elif it["model"] and not it.get("model_reason"):
            add(where + ".model_reason", "model 이 true 면 까닭을 적는다")
        if reasons is not None and it.get("model_reason") is not None and it["model_reason"] not in reasons:
            add(where + ".model_reason", "%s 가운데 하나여야 한다: %s" % ("·".join(reasons), _show(it["model_reason"])))
        if not isinstance(it.get("basis"), list) or not all(isinstance(b, str) for b in it.get("basis") or []):
            add(where + ".basis", "글자의 목록이 아니다")
        names.add(name)
        if isinstance(it.get("group"), str):
            groups.add(it["group"])
    nots = data.get("not")
    if not isinstance(nots, list):
        add("not", "목록이 없다")
        return
    for i, it in enumerate(nots):
        where = "not[%d]" % i
        if isinstance(it, str):
            if not company_plain(it):
                add(where, "낱말이 비었다")
        elif isinstance(it, dict):
            if not isinstance(it.get("word"), str) or not company_plain(it["word"]):
                add(where, "word 가 비었다")
            if it.get("not") is not None and it["not"] not in groups and it["not"] not in names:
                add(where + ".not", "회사 사전에 없는 기업집단·회사다: %s" % _show(it["not"]))
        else:
            add(where, "낱말 또는 {word, not, why} 모양이 아니다")
    plain = data.get("plain_words", [])
    if not isinstance(plain, list):
        add("plain_words", "목록이 아니다")
        return
    every = {company_key(n) for it in data.get("companies") or [] if isinstance(it, dict)
             for n in [it.get("name")] + list(it.get("aliases") or []) if isinstance(n, str) and company_key(n)}
    for i, it in enumerate(plain):
        where = "plain_words[%d]" % i
        if not isinstance(it, dict) or not isinstance(it.get("word"), str) or not company_plain(it["word"]):
            add(where, "{word, why} 모양이 아니다")
            continue
        if company_key(it["word"]) not in every:
            add(where + ".word", "회사 사전의 name 이나 aliases 에 없는 이름이다: %s" % _show(it["word"]))
        if not isinstance(it.get("why"), str) or not it["why"].strip():
            add(where + ".why", "까닭이 비었다")


def _check_role(data, add):
    groups = _names(_check_values(data, add, "groups"), add) if isinstance(data.get("groups"), list) else []
    if not groups:
        add("groups", "직무군 목록이 없다")
    if data.get("default") not in groups:
        add("default", "groups 에 없는 값이다: %s" % _show(data.get("default")))
    for _, where, it in _items(data, "rules", add, need=("group", "patterns")):
        if it["group"] not in groups:
            add(where + ".group", "groups 에 없는 값이다: %s" % _show(it["group"]))
        _patterns(it, add, where, re.I)
    # tech_* 는 수집 2순위(제조·기술 직무), near_* 는 모범 집합에서 가장 가까운 직무(AI·데이터·SW)를 가린다
    for key in ("tech_groups", "near_groups"):
        v = data.get(key)
        if not isinstance(v, list):
            add(key, "목록이 없다")
            continue
        for g in v:
            if g not in groups:
                add(key, "groups 에 없는 값이다: %s" % _show(g))
    for key in ("tech_extra", "near_extra"):
        _patterns(data, add, "맨 위", re.I, key=key, empty_ok=True)


def _check_types(data, add):
    items = _items(data, "types", add, need=("name", "meaning", "patterns"))
    names = _names(items, add)
    if data.get("default") not in names:
        add("default", "types 에 없는 값이다: %s" % _show(data.get("default")))
    for _, where, it in items:
        _patterns(it, add, where, empty_ok=(it.get("name") == data.get("default")))


def _check_ending(data, add):
    items = _check_values(data, add)
    names = [it.get("name") for _, _, it in items]
    if sorted(n for n in names if isinstance(n, str)) != sorted(ENDING_NAMES):
        add("values", "값은 계측기가 쓰는 여덟 가지(%s)와 같아야 한다" % "·".join(ENDING_NAMES))
    tables = data.get("tables")
    if not isinstance(tables, dict):
        add("tables", "말끝 목록이 없다")
        return
    for t in ENDING_TABLES:
        v = tables.get(t)
        if not isinstance(v, list) or not v or not all(isinstance(x, str) and x for x in v):
            add("tables.%s" % t, "말끝 목록이 없거나 비었다")
        elif t not in ENDING_PLAIN:
            for k, p in enumerate(v):
                _regex(p, add, "tables.%s[%d]" % (t, k), wrap="(?:%s)$")
    for _, where, it in items:
        for t in it.get("tables") or []:
            if t not in tables:
                add(where + ".tables", "tables 에 없는 이름이다: %s" % _show(t))


def _check_connect(data, add):
    for part in CONNECT_PARTS:
        items = _items(data, part, add, need=("name", "patterns"))
        _names(items, add)
        for _, where, it in items:
            _patterns(it, add, where)


def _check_style(data, add):
    items = _items(data, "patterns", add, need=("id", "name", "regex"))
    _names(items, add, key="id")
    for _, where, it in items:
        if isinstance(it.get("id"), str) and not PATTERN_ID_RE.match(it["id"]):
            add(where + ".id", "번호가 W01 모양이 아니다: %s" % it["id"])
        if not isinstance(it.get("name"), str) or not it["name"]:
            add(where + ".name", "이름이 비었다")
        _regex(it.get("regex"), add, where + ".regex")


def _check_fields(data, add):
    fields = data.get("fields")
    if not isinstance(fields, dict) or not fields:
        add("fields", "칸 목록이 없다")
        return
    items = {}
    for key, f in fields.items():
        if not isinstance(f, dict) or not isinstance(f.get("nullable"), bool) or not isinstance(f.get("meaning"), str):
            add("fields.%s" % key, "meaning, nullable, values 가 있어야 한다")
            continue
        items[key] = _check_values(f, lambda where, msg, key=key: add("fields.%s.%s" % (key, where), msg))
    # 아래 세 칸은 값마다 도구가 읽는 표시가 있다. 칸이 없으면 읽을 때 엉뚱한 곳에서 멈추므로 여기서 알린다
    for key in ("company_size", "model_reason", "model_near"):
        if key not in fields:
            add("fields.%s" % key, "칸이 없다(값마다 도구가 읽는 표시가 있는 칸)")
    # 모범 집합 회사의 규모로 받는 값인가: company_size 값의 model_ok (검사기가 읽는다)
    for _, where, it in items.get("company_size", []):
        if not isinstance(it.get("model_ok"), bool):
            add("fields.company_size.%s.model_ok" % where,
                "true 또는 false 여야 한다(모범 집합 회사의 규모로 받는 값인가): %s" % _show(it.get("model_ok")))
    # 모범 집합 안의 가까움(model_near)을 정할 때 읽는 표시: model_reason 값의 target, model_near 값의 rule
    for _, where, it in items.get("model_reason", []):
        if not isinstance(it.get("target"), bool):
            add("fields.model_reason.%s.target" % where,
                "true 또는 false 여야 한다(그 까닭으로 든 회사가 지원할 만한 회사인가): %s" % _show(it.get("target")))
    rules, wrong = [], False
    for _, where, it in items.get("model_near", []):
        if not isinstance(it.get("rule"), str) or it["rule"] not in NEAR_RULES:
            add("fields.model_near.%s.rule" % where, "%s 가운데 하나여야 한다: %s" % ("·".join(NEAR_RULES), _show(it.get("rule"))))
            wrong = True
        else:
            rules.append(it["rule"])
    if "model_near" in items and not wrong:
        if sorted(rules) != sorted(NEAR_RULES):
            add("fields.model_near.values", "rule 은 %s 가 하나씩 있어야 한다(지금: %s)" % ("·".join(NEAR_RULES), ", ".join(rules) or "없음"))
        elif rules[-1] != NEAR_RULES[-1]:
            add("fields.model_near.values", "rule 이 %s 인 값은 맨 뒤에 둔다(늘 맞는 값이라 그 뒤의 값은 쓰이지 않는다)" % NEAR_RULES[-1])


def _str_list(v, add, where, empty_ok=True) -> list:
    """v 가 빈 글자가 없는 글자의 목록인지 본다. 맞으면 그 목록을, 아니면 빈 목록을 돌려준다."""
    if not isinstance(v, list) or (not v and not empty_ok) or not all(isinstance(x, str) and x for x in v):
        add(where, "글자의 목록이 아니다" if empty_ok else "글자의 목록이 아니거나 비었다")
        return []
    return v


def _check_words(data, add):
    """낱말 사전: 형태소 분석기, 내용어로 세는 품사, 붙이는 규칙, 세지 않는 낱말, 어구의 자리표, 품사 분포의 갈래, 문턱."""
    an = data.get("analyzer")
    if not isinstance(an, dict):
        add("analyzer", "형태소 분석기를 적은 {…} 가 없다")
    else:
        for k in WORD_ANALYZER_KEYS:
            if not isinstance(an.get(k), str) or not an[k].strip():
                add("analyzer.%s" % k, "글자가 비었다")
    for key in ("classes", "pos_groups", "phrase_placeholders"):      # 값마다 품사 태그의 목록이 있고, 한 품사는 한 값에만 든다
        used = {}
        for _, where, it in _check_values(data, add, key):
            for t in _str_list(it.get("tags"), add, where + ".tags", empty_ok=False):
                if t in used:
                    add(where + ".tags", "품사가 다른 값과 겹친다: %s (%s)" % (t, used[t]))
                used[t] = it.get("name")
    join = data.get("join")
    if not isinstance(join, dict):
        add("join", "붙이는 규칙을 적은 {…} 가 없다")
    else:
        for k in WORD_JOIN_KEYS:
            _str_list(join.get(k), add, "join.%s" % k, empty_ok=(k == "drop_suffix"))
        extra = [k for k in join if k not in WORD_JOIN_KEYS]
        if extra:
            add("join", "모르는 칸이 있다: %s" % ", ".join(extra))
    for _, where, it in _check_values(data, add, "stop"):
        _str_list(it.get("words"), add, where + ".words", empty_ok=False)
    for i, w in enumerate(_str_list(data.get("one_syllable"), add, "one_syllable")):
        if len(w) != 1:
            add("one_syllable[%d]" % i, "한 글자가 아니다: %s" % w)
    used = {}                                    # (품사, 조각) → 그 조각이 든 짝의 이름. 한 조각은 한 짝에만 든다
    for _, where, it in _check_values(data, add, "allomorphs"):
        tags = _str_list(it.get("tags"), add, where + ".tags", empty_ok=False)
        forms = _str_list(it.get("forms"), add, where + ".forms", empty_ok=False)
        if forms and len(forms) < 2:
            add(where + ".forms", "모양이 둘 이상이어야 한다(모양만 다른 같은 조각의 짝이다)")
        for key in [(t, f) for t in tags for f in forms]:
            if key in used:
                add(where, "조각이 다른 짝과 겹친다: %s/%s (%s)" % (key[1], key[0], used[key]))
            used[key] = it.get("name")
    latin = data.get("latin")
    if not isinstance(latin, dict) or not isinstance(latin.get("min_len"), int) or isinstance(latin.get("min_len"), bool) or latin["min_len"] < 1:
        add("latin", "min_len(1 이상의 정수)과 glue, skip, stop 이 있어야 한다")
    else:
        _str_list(latin.get("glue"), add, "latin.glue")
        _str_list(latin.get("stop"), add, "latin.stop")
        for k, p in enumerate(_str_list(latin.get("skip"), add, "latin.skip")):
            _regex(p, add, "latin.skip[%d]" % k)
    person = data.get("person")
    if not isinstance(person, dict):
        add("person", "pattern(정규식 또는 null)과 allow 가 있어야 한다")
    else:
        if person.get("pattern") is not None:
            _regex(person["pattern"], add, "person.pattern")
        _str_list(person.get("allow"), add, "person.allow")
    _str_list(data.get("phrase_breaks"), add, "phrase_breaks", empty_ok=False)
    # 문턱: 계측기가 읽는 이름이 모두 있고, 값이 그 갈래에 맞아야 한다
    kinds = dict(WORD_THRESHOLDS)
    items = _items(data, "thresholds", add, need=("name", "value", "meaning"))
    names = _names(items, add)
    got = {}
    for _, where, it in items:
        name, v = it.get("name"), it.get("value")
        if not isinstance(it.get("meaning"), str) or not it["meaning"].strip():
            add(where + ".meaning", "뜻이 비었다")
        if name not in kinds:
            if isinstance(name, str) and name.strip():
                add(where, "계측기가 모르는 문턱이다(아는 이름은 tools/lexicon.py 의 WORD_THRESHOLDS 에 있다)")
            continue
        ok = isinstance(v, (int, float)) and not isinstance(v, bool) and v >= 0
        if ok and kinds[name] == "count":
            ok = isinstance(v, int)
        if ok and kinds[name] == "share":
            ok = v <= 1
        if ok:
            got[name] = v
        else:
            add(where + ".value", "%s 여야 한다: %s" % (WORD_KIND_TEXT[kinds[name]], _show(v)))
    miss = [n for n, _ in WORD_THRESHOLDS if n not in names]
    if miss:
        add("thresholds", "문턱이 빠졌다: %s" % ", ".join(miss))
    lo, hi = got.get("phrase_min_n"), got.get("phrase_max_n")
    if lo is not None and hi is not None and not 2 <= lo <= hi:
        add("thresholds", "phrase_min_n 은 2 이상이고 phrase_max_n 보다 크지 않아야 한다(지금: %s, %s)" % (lo, hi))
    for name, least in (("mattr_window", 2), ("pair_window", 1)):
        if name in got and got[name] < least:
            add("thresholds", "%s 은 %d 이상이어야 한다(지금: %s)" % (name, least, got[name]))
    if "key_zero" in got and got["key_zero"] <= 0:
        add("thresholds", "key_zero 는 0 보다 커야 한다(0 이면 차이의 크기를 낼 수 없다)")


CHECKS = {"회사": _check_company, "직무군": _check_role, "문항유형": _check_types, "지적유형": _check_types,
          "끝맺음": _check_ending, "잇는말": _check_connect, "문체패턴": _check_style, "역할칸": _check_values,
          "관계": _check_values, "칸값": _check_fields, "낱말": _check_words}


def _one_per_line(v) -> bool:
    return bool(v) and all(isinstance(x, (dict, list)) for x in v)


def dumps(data) -> str:
    """사전을 파일에 적는 모양으로 바꾼다. 맨 위의 칸은 한 줄씩, 항목의 목록은 항목 하나가 한 줄이다."""
    lines = ["{"]
    keys = list(data)
    for n, k in enumerate(keys):
        v = data[k]
        tail = "," if n + 1 < len(keys) else ""
        if isinstance(v, list) and _one_per_line(v):
            lines.append(" %s: [" % _show(k))
            lines += ["  %s%s" % (_show(x), "," if m + 1 < len(v) else "") for m, x in enumerate(v)]
            lines.append(" ]" + tail)
        elif isinstance(v, dict) and _one_per_line(list(v.values())):
            lines.append(" %s: {" % _show(k))
            lines += ["  %s: %s%s" % (_show(sk), _show(v[sk]), "," if m + 1 < len(v) else "") for m, sk in enumerate(v)]
            lines.append(" }" + tail)
        else:
            lines.append(" %s: %s%s" % (_show(k), _show(v), tail))
    lines.append("}")
    return "\n".join(lines) + "\n"


# ---------------------------------------------------------------- 사전

class Lexicon:
    """사전 폴더 하나. 파일은 처음 쓸 때 읽고, 읽은 것과 만든 정규식은 들고 있는다."""

    def __init__(self, folder=None):
        self.dir = pathlib.Path(folder) if folder else DIR
        self._data = {}
        self._made = {}
        self._company_hit = {}

    # ----- 읽기

    def path(self, name) -> pathlib.Path:
        return self.dir / (name + ".json")

    def shown(self, name) -> str:
        """알림 글에 적을 파일 자리(작업 폴더 안이면 거기서부터)."""
        p = self.path(name)
        try:
            return str(p.relative_to(ROOT))
        except ValueError:
            return str(p)

    def read(self, name):
        """파일을 읽기만 한다(모양은 보지 않는다). 없거나 JSON 이 아니면 멈춘다."""
        if name not in NAMES:
            raise LexiconError("그런 사전은 없다: %s (있는 것: %s)" % (name, ", ".join(NAMES)))
        try:
            with open(self.path(name), encoding="utf-8") as f:
                return json.load(f)
        except OSError as e:
            raise LexiconError("사전 파일 %s 을 읽지 못했다: %s" % (self.shown(name), e.strerror or e))
        except ValueError as e:
            raise LexiconError("사전 파일 %s 이 깨졌다(JSON 이 아니다): %s" % (self.shown(name), e))

    def _extra(self, name):
        """모양을 볼 때 다른 사전에서 가져와야 하는 값."""
        if name != "회사":
            return {}
        return {"sizes": self.values("칸값", "company_size"), "reasons": self.values("칸값", "model_reason")}

    def problems_in(self, name, data=None):
        """사전 하나의 틀린 곳을 모두 모은다. [(파일 자리, 항목 자리, 까닭)]"""
        out = []
        shown = self.shown(name)
        try:
            data = self.read(name) if data is None else data
            extra = self._extra(name)
        except LexiconError as e:
            return [(shown, "", str(e))]

        def add(where, msg):
            out.append((shown, where, msg))
        if _check_head(data, add):
            CHECKS[name](data, add, **extra)
        return out

    def problems(self):
        """모든 사전의 틀린 곳. 검사기가 쓴다."""
        out = []
        for name in NAMES:
            out += self.problems_in(name)
        return out

    def load(self, name=None):
        """사전을 읽어 돌려준다. 이름을 안 주면 {이름: 내용} 전부. 틀린 곳이 있으면 첫 번째 것을 알리며 멈춘다."""
        if name is None:
            return {n: self.load(n) for n in NAMES}
        if name not in self._data:
            data = self.read(name)
            bad = self.problems_in(name, data)
            if bad:
                shown, where, msg = bad[0]
                if not where:
                    raise LexiconError(msg)
                more = " (이것 말고 %d곳 더)" % (len(bad) - 1) if len(bad) > 1 else ""
                raise LexiconError("사전 파일 %s 의 %s: %s%s" % (shown, where, msg, more))
            self._data[name] = data
        return self._data[name]

    def versions(self) -> dict:
        return {n: self.load(n).get("version") for n in NAMES}

    def values(self, name, part=None) -> list:
        """사전에 있는 값의 이름들. 칸값은 part 에 칸 이름을, 잇는말은 head·first_person·connectors 를 준다."""
        d = self.load(name)
        if name == "칸값":
            if part not in d["fields"]:
                raise LexiconError("사전 파일 %s 에 그런 칸이 없다: %s" % (self.shown(name), part))
            return [v["name"] for v in d["fields"][part]["values"]]
        if name == "잇는말":
            return [v["name"] for p in ([part] if part else CONNECT_PARTS) for v in d[p]]
        if name == "문체패턴":
            return [p["id"] for p in d["patterns"]]
        key = {"회사": "companies", "직무군": "groups", "문항유형": "types", "지적유형": "types", "낱말": "classes"}.get(name, "values")
        return [v["name"] for v in d[key]]

    def nullable(self, field) -> bool:
        return bool(self.load("칸값")["fields"][field]["nullable"])

    def _once(self, key, make):
        if key not in self._made:
            self._made[key] = make()
        return self._made[key]

    # ----- 회사

    def _company_index(self):
        def make():
            d = self.load("회사")
            exact, rules, nots = {}, [], []
            for e in d["companies"]:
                for n in [e["name"]] + e["aliases"]:
                    exact.setdefault(company_key(n), e)
                if e["match"]:
                    rules.append((e, re.compile(e["match"], re.I)))
            for it in d["not"]:
                word, target = (it, None) if isinstance(it, str) else (it["word"], it.get("not"))
                nots.append((company_plain(word).upper(), target))
            return exact, rules, nots
        return self._once("회사", make)

    def company(self, name):
        """회사 이름을 회사 사전의 항목으로. 사전에 없으면 None.

        "(주)", "㈜", "주식회사", 빈칸, 괄호 속 말을 뗀 이름이 name·aliases 와 완전히 같으면 그 회사다.
        아니면 companies 를 위에서부터 보며 match 정규식이 처음 맞는 회사다(빈칸을 뗀 이름과 받은 이름 둘 다에 댄다).
        not 의 낱말이 이름에 있으면 거기 적힌 기업집단·회사로는 잡지 않는다.
        """
        if not name or not isinstance(name, str):
            return None
        if name in self._company_hit:
            return self._company_hit[name]
        exact, rules, nots = self._company_index()
        plain = company_plain(name)
        up = plain.upper()
        raw = _clean(name).strip()
        barred = [target for word, target in nots if word in up]

        def allowed(e) -> bool:
            return not any(t is None or t == e["group"] or t == e["name"] for t in barred)

        hit = exact.get(company_key(name))
        if hit is not None and not allowed(hit):
            hit = None
        if hit is None:
            hit = next((e for e, rx in rules if allowed(e) and (rx.search(plain) or rx.search(raw))), None)
        self._company_hit[name] = hit
        return hit

    def company_fields(self, name) -> dict:
        """정리본에 적는 회사 칸: company_group, company_size, region, model, model_reason."""
        e = self.company(name)
        if e is None:
            return {"company_group": None, "company_size": "모름", "region": None, "model": False, "model_reason": None}
        return {"company_group": e["group"], "company_size": e["size"], "region": "울산" if e["ulsan"] is True else None,
                "model": e["model"], "model_reason": e["model_reason"] if e["model"] else None}

    def company_group(self, name):
        e = self.company(name)
        return e["group"] if e else None

    def companies(self) -> list:
        return list(self.load("회사")["companies"])

    def _mention_index(self):
        """글 속에서 찾을 회사 이름: [(이름 글자, 회사 항목)] 긴 이름부터. plain_words 와 한 글자 이름은 뺀다. 그리고 not 의 낱말들."""
        def make():
            d = self.load("회사")
            plain = {company_key(it["word"]) for it in d.get("plain_words") or []}
            names, seen = [], set()
            for e in d["companies"]:
                for n in [e["name"]] + e["aliases"]:
                    t = _clean(n).strip()
                    if len(t) < 2 or company_key(t) in plain or t in seen:
                        continue
                    seen.add(t)
                    names.append((t, e))
            names.sort(key=lambda x: -len(x[0]))
            nots = [(it, None) if isinstance(it, str) else (it["word"], it.get("not")) for it in d["not"]]
            return names, nots
        return self._once("회사 찾기", make)

    def company_mentions(self, text, extra=None) -> list:
        """글 속에 나온 회사 이름. [{"text": 글에 나온 이름, "name": 회사 사전의 이름(사전 밖이면 그 이름)}] 나온 차례, 같은 회사는 한 번.

        회사 사전의 name · aliases 를 긴 것부터 글자 그대로 찾는다(대소문자는 가리지 않는다). 이름 앞에 한글 · 영문 · 숫자가 붙어 있으면
        이름의 일부라 치지 않고, 영문이나 숫자로 끝나는 이름은 뒤에도 영문 · 숫자가 붙지 않아야 한다(뒤의 한글은 '에서', '의' 같은 토씨라 괜찮다).
        not 의 낱말 안에 든 이름은 거기 적힌 기업집단 · 회사로 잡지 않고(기아대책의 기아), plain_words 의 이름은 찾지 않는다.
        extra 는 사전 밖의 회사 이름들(예: 내가 쓰는 다른 지원서의 회사). 두 글자 이상만 같은 규칙으로 찾는다.
        """
        if not isinstance(text, str) or not text.strip():
            return []
        names, nots = self._mention_index()
        found = list(names)
        known = {t for t, _ in names}
        plain = {company_key(it["word"]) for it in self.load("회사").get("plain_words") or []}
        for n in extra or []:
            t = _clean(n).strip() if isinstance(n, str) else ""
            if len(t) >= 2 and t not in known and company_key(t) not in plain and self.company(t) is None:
                known.add(t)
                found.append((t, None))
        found.sort(key=lambda x: -len(x[0]))
        low = text.lower()
        barred = []
        for word, target in nots:
            w = word.lower()
            i = low.find(w)
            while i >= 0:
                barred.append((i, i + len(w), target))
                i = low.find(w, i + 1)
        hits, taken = [], []
        for t, e in found:
            w = t.lower()
            tail_ascii = bool(re.match(r"[0-9a-z]", w[-1]))
            i = low.find(w)
            while i >= 0:
                j = i + len(w)
                before = low[i - 1] if i > 0 else ""
                after = low[j] if j < len(low) else ""
                ok = not re.match(r"[0-9a-z가-힣]", before) and not (tail_ascii and re.match(r"[0-9a-z]", after))
                no = e is not None and any(a <= i and j <= b and (g is None or g == e["group"] or g == e["name"]) for a, b, g in barred)
                if ok and not no and not any(a <= i and j <= b for a, b in taken):
                    taken.append((i, j))
                    hits.append((i, text[i:j], e["name"] if e else t))
                i = low.find(w, i + 1)
        out, seen = [], set()
        for _, shown, name in sorted(hits):
            if name not in seen:
                seen.add(name)
                out.append({"text": shown, "name": name})
        return out

    def model_companies(self) -> list:
        """모범 집합에 드는 회사(model 이 true 인 항목)들."""
        return [e for e in self.load("회사")["companies"] if e["model"]]

    def model_sizes(self) -> list:
        """모범 집합 회사의 규모로 받는 값들: 칸값 사전의 company_size 값 가운데 model_ok 가 true 인 것."""
        return [v["name"] for v in self.load("칸값")["fields"]["company_size"]["values"] if v["model_ok"]]

    # ----- 직무군

    def _role_rules(self):
        def make():
            d = self.load("직무군")
            rules = [(r["group"], re.compile("|".join(r["patterns"]), re.I)) for r in d["rules"]]
            extra = re.compile("|".join(d["tech_extra"]), re.I) if d["tech_extra"] else None
            return rules, d["default"], set(d["tech_groups"]), extra
        return self._once("직무군", make)

    def role_groups(self) -> list:
        return self.values("직무군")

    def role_group(self, role):
        """직무 글자를 직무군으로. 직무가 비어 있으면 None, 규칙에 안 맞으면 default("기타")."""
        if not role or not isinstance(role, str) or not role.strip():
            return None
        rules, default, _, _ = self._role_rules()
        for group, rx in rules:
            if rx.search(role):
                return group
        return default

    def is_tech_role(self, text) -> bool:
        """수집 2순위(제조·기술 직무)로 볼 글인가. 직무군이 tech_groups 에 들거나 tech_extra 의 낱말이 있으면 그렇다."""
        if not text or not isinstance(text, str) or not text.strip():
            return False
        _, _, tech, extra = self._role_rules()
        return self.role_group(text) in tech or bool(extra and extra.search(text))

    # ----- 모범 집합 안의 가까움(model_near)

    def _near_rules(self):
        def make():
            d = self.load("직무군")
            extra = re.compile("|".join(d["near_extra"]), re.I) if d["near_extra"] else None
            f = self.load("칸값")["fields"]
            targets = set(v["name"] for v in f["model_reason"]["values"] if v["target"])
            order = [(v["rule"], v["name"]) for v in f["model_near"]["values"]]
            return set(d["near_groups"]), extra, targets, order
        return self._once("가까움", make)

    def is_near_role(self, text) -> bool:
        """모범 집합에서 가장 가까운 직무(제조 기업의 AI·데이터·SW 직무)로 볼 글인가.

        직무군이 직무군 사전의 near_groups 에 들거나 near_extra 의 낱말이 있으면 그렇다. 회사가 모범 집합인지는 여기서 보지 않는다.
        """
        if not text or not isinstance(text, str) or not text.strip():
            return False
        groups, extra, _, _ = self._near_rules()
        return self.role_group(text) in groups or bool(extra and extra.search(text))

    def target_reasons(self) -> list:
        """지원할 만한 회사의 까닭들: 칸값 사전의 model_reason 값 가운데 target 이 true 인 것."""
        return [v["name"] for v in self.load("칸값")["fields"]["model_reason"]["values"] if v["target"]]

    def is_target(self, e) -> bool:
        """회사 사전의 항목이 지원할 만한 회사인가: 모범 집합에 들고, 그 까닭이 target 인 회사."""
        return bool(e) and bool(e.get("model")) and e.get("model_reason") in self._near_rules()[2]

    def target_companies(self) -> list:
        """지원할 만한 회사들. 어느 까닭이 여기에 드는지는 칸값 사전이 정한다(코드에 까닭 이름을 적지 않는다)."""
        return [e for e in self.model_companies() if self.is_target(e)]

    def model_near(self, company_name, role):
        """모범 집합 안에서 얼마나 가까운 글인가(정리본의 model_near). 회사가 모범 집합이 아니면 None.

        칸값 사전의 model_near 값을 위에서부터 보며 먼저 맞는 값의 이름을 돌려준다. 맞는 때는 값의 rule 이 정한다(NEAR_RULES).
          near_role  직무가 가까운 직무다(is_near_role)
          target     회사가 지원할 만한 회사다(is_target)
          rest       모범 집합의 나머지 글
        """
        e = self.company(company_name)
        if e is None or not e["model"]:
            return None
        _, _, targets, order = self._near_rules()
        for rule, name in order:
            if rule == "near_role":
                hit = self.is_near_role(role)
            elif rule == "target":
                hit = e["model_reason"] in targets
            else:
                hit = True
            if hit:
                return name
        return None

    # ----- 계측기가 쓰는 규칙

    def _type_rules(self, name):
        def make():
            d = self.load(name)
            return [(t["name"], re.compile("|".join(t["patterns"]))) for t in d["types"] if t["patterns"]]
        return self._once(name, make)

    def q_type_rules(self) -> list:
        """문항 유형 규칙 [(이름, 정규식)]. 하나도 안 맞을 때의 값은 q_type_default()."""
        return self._type_rules("문항유형")

    def q_type_default(self) -> str:
        return self.load("문항유형")["default"]

    def advice_type_rules(self) -> list:
        return self._type_rules("지적유형")

    def advice_type_default(self) -> str:
        return self.load("지적유형")["default"]

    def connect_rules(self, part) -> list:
        """잇는 말 규칙 [(이름, 정규식 글자)]. part 는 head, first_person, connectors 가운데 하나."""
        return [(r["name"], "|".join(r["patterns"])) for r in self.load("잇는말")[part]]

    def ending_tables(self) -> dict:
        """끝맺음을 가릴 때 쓰는 말끝 표. 정규식은 만들어서 주고, past_not 과 noun_yo 는 글자 그대로 준다."""
        def make():
            t = self.load("끝맺음")["tables"]

            def tail(key, pre=""):
                return re.compile("%s(?:%s)$" % (pre, "|".join(t[key])))
            return {"ask": tail("ask"), "wish": tail("wish"), "will": tail("will"),
                    "will_after_rieul": tail("will_after_rieul", "([가-힣])\\s?"),
                    "past_after_ssang": tail("past_after_ssang", "([가-힣])"), "past_not": "".join(t["past_not"]),
                    "think": tail("think"), "order": tail("order"), "open": tail("open"), "noun_yo": tuple(t["noun_yo"])}
        return self._once("끝맺음", make)

    def style_patterns(self):
        """문체 패턴. ([(번호, 정규식)], {번호: 이름}, 사전의 판)"""
        d = self.load("문체패턴")
        return ([(p["id"], re.compile(p["regex"])) for p in d["patterns"]],
                {p["id"]: p["name"] for p in d["patterns"]}, d.get("version"))

    def word_rules(self) -> dict:
        """낱말 계측기(tools/analyze/words.py)가 쓰는 규칙과 문턱. 낱말 사전을 쓰기 좋게 풀어 돌려준다.

          version       사전의 판
          analyzer      형태소 분석기(name, package, version, model, license …)
          classes       내용어로 세는 품사의 이름들(사전에 적힌 차례)
          class_of      {품사 태그: 내용어 품사의 이름}
          join          {roots, prefix, noun_suffix, drop_suffix, verb_suffix, adjective_suffix, adverb_suffix: 값의 모음}
          stop          세지 않는 기능 낱말의 모음
          one_syllable  한 글자 명사 가운데 세는 것의 모음
          latin         알파벳으로 쓴 말의 규칙 {min_len, glue(이어 붙이는 기호), stop(대문자로 맞춘 낱말), skip(정규식들)}
          person        사람 이름처럼 보이는 고유 명사 {pattern(정규식 또는 None), allow(그래도 세는 말)}
          allomorphs    {(조각, 품사 태그): 되풀이 어구에서 그 조각을 대신 적는 짝의 이름}. 받침에 따라 모양만 바뀌는 조사와 어미다
          placeholders  {품사 태그: 되풀이 어구에서 그 품사를 바꿔 적는 자리표}
          breaks        되풀이 어구가 넘지 못하는 품사 태그의 앞머리들
          pos_groups    품사 분포를 묶는 갈래 [(이름, 보기, [품사 태그])]
          thresholds    {문턱 이름: 값}
        """
        def make():
            d = self.load("낱말")
            latin, person = d["latin"], d["person"]
            return {
                "version": d["version"], "analyzer": dict(d["analyzer"]),
                "classes": [c["name"] for c in d["classes"]],
                "class_of": {t: c["name"] for c in d["classes"] for t in c["tags"]},
                "join": {k: frozenset(d["join"][k]) for k in WORD_JOIN_KEYS},
                "stop": frozenset(w for s in d["stop"] for w in s["words"]),
                "one_syllable": frozenset(d["one_syllable"]),
                "latin": {"min_len": latin["min_len"], "glue": frozenset(latin["glue"]),
                          "stop": frozenset(w.upper() for w in latin["stop"]), "skip": [re.compile(p) for p in latin["skip"]]},
                "person": {"pattern": re.compile(person["pattern"]) if person.get("pattern") else None,
                           "allow": frozenset(person["allow"])},
                "allomorphs": {(f, t): a["name"] for a in d["allomorphs"] for t in a["tags"] for f in a["forms"]},
                "placeholders": {t: p["name"] for p in d["phrase_placeholders"] for t in p["tags"]},
                "breaks": tuple(d["phrase_breaks"]),
                "pos_groups": [(g["name"], g["meaning"], list(g["tags"])) for g in d["pos_groups"]],
                "thresholds": {t["name"]: t["value"] for t in d["thresholds"]},
            }
        return self._once("낱말", make)

    # ----- 태그.md

    def tags_md(self) -> str:
        """사람이 읽는 표(방법/태그.md)를 사전에서 만든다. 사전이 같으면 글도 같다(날짜는 사전의 updated 가운데 가장 늦은 날)."""
        d = self.load()
        updated = max(d[n]["updated"] for n in NAMES)

        def cell(v):
            return "-" if v is None or v == "" else str(v).replace("|", "\\|").replace("\n", " ")

        def table(head, rows):
            out = ["| " + " | ".join(head) + " |", "|" + "---|" * len(head)]
            return out + ["| " + " | ".join(cell(c) for c in row) + " |" for row in rows]

        def section(no, name, lines):
            return ["", "## %d. %s (%s.json)" % (no, TITLES[name], name), "",
                    "판 %s · 고친 날 %s · [사전 파일](사전/%s.json)" % (d[name]["version"], d[name]["updated"], name), "",
                    d[name]["note"], ""] + lines

        L = ["---", "title: 태그 (사전에서 자동으로 만든 표)", "status: 기준", "updated: %s" % updated,
             "summary: 회사, 직무군, 문항 유형, 지적 유형, 끝맺음, 잇는 말, 문체 패턴, 역할 칸, 관계, 칸 값, 낱말의 값과 뜻을 사전(방법/사전/)에서 뽑아 "
             "한눈에 보게 만든 표. 손으로 고치지 않는다.",
             "---", "", "# 태그", "",
             "이 문서는 사전에서 자동으로 만든다. 손으로 고치지 않는다.", "",
             "- 태그의 값과 규칙은 방법/사전/ 의 JSON 파일 한 곳에서만 정한다. 새 값이 필요하면 사전 파일에 먼저 넣는다.",
             "- 사전을 고친 뒤에는 `python3 tools/jaso.py build`(정리, 계측, 이 문서까지 다시 만든다) 또는 "
             "`python3 tools/lexicon.py tags`(이 문서만)를 돌린다.",
             "- \"규칙 수\"는 그 값을 찾는 정규식의 개수다. 0 이면 코드 규칙이 없는 값이다(AI 가 달거나, 다른 규칙에 안 맞을 때 쓰는 값).",
             "- 칸 이름과 데이터의 모양은 [분석 양식](분석_양식.md), 전체 기준은 [자소서 약속](../자소서_약속.md)이다.",
             "", "## 사전 목록", ""]
        counts = {n: len(self.values(n)) for n in NAMES if n != "칸값"}
        counts["칸값"] = sum(len(f["values"]) for f in d["칸값"]["fields"].values())
        L += table(["사전", "파일", "판", "고친 날", "값의 수"],
                   [[TITLES[n], "[%s.json](사전/%s.json)" % (n, n), d[n]["version"], d[n]["updated"], counts[n]] for n in NAMES])

        # 1 회사
        co = d["회사"]
        yes_no = {True: "있음", False: "없음", None: "모름"}
        rows = [[e["name"], ", ".join(e["aliases"]), e["group"], e["size"], e["industry"],
                 yes_no[e["ulsan"]] + (" (%s)" % e["ulsan_site"] if e["ulsan_site"] else ""),
                 "든다" if e["model"] else "-", e["model_reason"], 1 if e["match"] else 0] for e in co["companies"]]
        model = [e["name"] for e in co["companies"] if e["model"]]
        n_target = sum(1 for e in co["companies"] if self.is_target(e))
        lines = ["회사 %d곳. 모범 집합에 드는 회사 %d곳: %s" % (len(rows), len(model), ", ".join(model) or "없음"), "",
                 "모범 집합 가운데 지원할 만한 회사(까닭이 %s) %d곳, 그 밖 %d곳." % (
                     " · ".join(self.target_reasons()) or "없음", n_target, len(model) - n_target), ""]
        lines += table(["회사", "다른 이름", "기업집단", "규모", "업종", "울산 사업장", "모범 집합", "까닭", "규칙 수"], rows)
        lines += ["", "헷갈리지만 아닌 이름(not)", ""]
        lines += table(["이름에 이 낱말이 있으면", "이것으로 잡지 않는다", "까닭"],
                       [[it, "모든 회사", None] if isinstance(it, str) else [it["word"], it.get("not") or "모든 회사", it.get("why")]
                        for it in co["not"]])
        lines += ["", "글 속에서는 찾지 않는 이름(plain_words). 보통 낱말이나 땅 이름과 겹쳐서, 자소서 점검이 다른 회사 이름을 찾을 때 건너뛴다", ""]
        lines += table(["이름", "까닭"], [[it["word"], it.get("why")] for it in co.get("plain_words") or []])
        L += section(1, "회사", lines)

        # 2 직무군
        ro = d["직무군"]
        n_rules = {g["name"]: sum(len(r["patterns"]) for r in ro["rules"] if r["group"] == g["name"]) for g in ro["groups"]}
        lines = table(["값", "뜻", "규칙 수"], [[g["name"], g["meaning"], n_rules[g["name"]]] for g in ro["groups"]])
        lines += ["", "- 규칙을 보는 차례: " + " → ".join(r["group"] for r in ro["rules"]) + " → (안 맞으면) " + ro["default"],
                  "- 수집 2순위로 보는 직무군(tech_groups): " + " · ".join(ro["tech_groups"]),
                  "- 직무군 규칙에는 없지만 수집 2순위로 보는 낱말(tech_extra): %d개" % len(ro["tech_extra"]),
                  "- 모범 집합에서 가장 가까운 직무(AI·데이터·SW)로 보는 직무군(near_groups): " + (" · ".join(ro["near_groups"]) or "없음"),
                  "- 직무군이 달라도 직무 이름에 있으면 가장 가까운 직무로 보는 낱말(near_extra): %d개" % len(ro["near_extra"])]
        L += section(2, "직무군", lines)

        # 3, 4 문항 유형, 지적 유형
        for no, name in ((3, "문항유형"), (4, "지적유형")):
            L += section(no, name, table(["값", "뜻", "규칙 수"],
                                         [[t["name"], t["meaning"], len(t["patterns"])] for t in d[name]["types"]]))
        # 5 끝맺음
        en = d["끝맺음"]
        lines = table(["값", "뜻", "규칙 수"],
                      [[v["name"], v["meaning"], sum(len(en["tables"][t]) for t in v.get("tables") or [])] for v in en["values"]])
        lines += ["", "- 보는 차례: " + " → ".join(en.get("order") or [])]
        L += section(5, "끝맺음", lines)
        # 6 잇는 말
        cn = d["잇는말"]
        part_title = {"head": "첫머리 잇는 말(head)", "first_person": "'저는' 같은 시작(head, first_person)", "connectors": "문장 안 잇는 말(connectors)"}
        lines = []
        for part in CONNECT_PARTS:
            lines += ["### %s: %d개" % (part_title[part], len(cn[part])), ""]
            lines += table(["값", "규칙 수"], [[r["name"], len(r["patterns"])] for r in cn[part]]) + [""]
        L += section(6, "잇는말", lines[:-1])
        # 7 문체 패턴
        L += section(7, "문체패턴", table(["번호", "이름", "뜻", "출처", "규칙 수"],
                                       [[p["id"], p["name"], p.get("desc"), p.get("source"), 1] for p in d["문체패턴"]["patterns"]]))
        # 8, 9 역할 칸, 관계
        for no, name in ((8, "역할칸"), (9, "관계")):
            L += section(no, name, table(["값", "뜻", "규칙 수"], [[v["name"], v["meaning"], 0] for v in d[name]["values"]]))
        # 10 칸 값
        rows = []
        for key, f in d["칸값"]["fields"].items():
            for k, v in enumerate(f["values"]):
                rows.append([key if k == 0 else "", (f["meaning"] + (" (null 가능)" if f["nullable"] else "")) if k == 0 else "",
                             v["name"], v["meaning"]])
        near = d["칸값"]["fields"]["model_near"]["values"]
        L += section(10, "칸값", table(["칸", "칸의 뜻", "값", "값의 뜻"], rows) + [
            "", "- 모범 집합 회사의 규모로 받는 값(company_size 값 가운데 model_ok 가 true 인 것): " + (" · ".join(self.model_sizes()) or "없음"),
            "- 지원할 만한 회사의 까닭(model_reason 값 가운데 target 이 true 인 것): " + (" · ".join(self.target_reasons()) or "없음"),
            "- model_near 를 정하는 차례(위에서부터 먼저 맞는 값. 괄호 안은 rule): " + " → ".join("%s(%s)" % (v["name"], v["rule"]) for v in near)])
        # 11 낱말
        wd = d["낱말"]
        an, join, latin, person = wd["analyzer"], wd["join"], wd["latin"], wd["person"]
        lines = ["- 형태소 분석기(analyzer): %s (%s %s, 모델 %s, %s). %s" % (
                     an["name"], an["package"], an["version"], an["model"], an["license"], an.get("accuracy") or ""),
                 "- 설치: python3 tools/analyze/setup_words.py (작업 폴더의 .vendor/ 아래에만 깐다)",
                 "", "### 내용어로 세는 품사 (classes)", ""]
        lines += table(["값", "뜻", "품사 태그"], [[c["name"], c["meaning"], " · ".join(c["tags"])] for c in wd["classes"]])
        lines += ["", "- 붙여서 한 낱말로 세는 조각(join): 뿌리 %s 에 앞가지 %s, 명사 뒷가지 %s, 동사를 만드는 뒷가지 %s, 형용사를 만드는 뒷가지 %s, "
                  "부사를 만드는 뒷가지 %s 를 붙인다" % tuple(" · ".join(join[k]) for k in (
                      "roots", "prefix", "noun_suffix", "verb_suffix", "adjective_suffix", "adverb_suffix")),
                  "- 붙이지 않고 버리는 뒷가지(drop_suffix): " + (" · ".join(join["drop_suffix"]) or "없음"),
                  "- 한 글자 명사 가운데 세는 것(one_syllable): " + (" · ".join(wd["one_syllable"]) or "없음"),
                  "- 알파벳으로 쓴 말(latin): %d글자 이상만 센다. 기호(%s)로 이어 쓴 말은 한 낱말로 붙인다. 세지 않는 말 %d개, 세지 않는 모양 %d개"
                  % (latin["min_len"], " ".join(latin["glue"]), len(latin["stop"]), len(latin["skip"])),
                  "- 사람 이름처럼 보여 빼는 고유 명사(person): 모양 %d개. 그 모양이어도 세는 말: %s"
                  % (1 if person.get("pattern") else 0, " · ".join(person["allow"]) or "없음"),
                  "", "### 세지 않는 기능 낱말 (stop)", ""]
        lines += table(["갈래", "뜻", "낱말"], [[s["name"], s["meaning"], " · ".join(s["words"])] for s in wd["stop"]])
        lines += ["", "### 되풀이 어구에서 한 조각으로 보는 짝 (allomorphs)", "",
                  "앞말의 받침에 따라 모양만 바뀌는 조사와 어미다. 어구를 셀 때 같은 조각으로 본다('~을 통해'와 '~를 통해'를 한 어구로 센다).", ""]
        lines += table(["짝", "무엇", "품사 태그", "모양"], [[a["name"], a["meaning"], " · ".join(a["tags"]), " · ".join(a["forms"])] for a in wd["allomorphs"]])
        lines += ["", "### 되풀이 어구의 자리표 (phrase_placeholders)", ""]
        lines += table(["자리표", "뜻", "품사 태그"], [[p["name"], p["meaning"], " · ".join(p["tags"])] for p in wd["phrase_placeholders"]])
        lines += ["", "- 어구가 넘지 못하는 품사(phrase_breaks): 태그가 %s 로 시작하는 것(문장부호와 기호). 자리표로 바꾸는 품사는 여기서 뺀다"
                  % " · ".join(wd["phrase_breaks"]),
                  "", "### 품사 분포의 갈래 (pos_groups)", ""]
        lines += table(["갈래", "보기", "품사 태그"], [[g["name"], g["meaning"], " · ".join(g["tags"])] for g in wd["pos_groups"]])
        lines += ["", "### 문턱 (thresholds)", ""]
        lines += table(["문턱", "값", "뜻"], [[t["name"], t["value"], t["meaning"]] for t in wd["thresholds"]])
        changes = [c for c in wd.get("changes") or [] if isinstance(c, dict)]
        if changes:
            lines += ["", "### 고친 기록 (changes)", ""]
            lines += table(["판", "날짜", "무엇을 왜"], [[c.get("version"), c.get("date"), c.get("what")] for c in changes])
        L += section(11, "낱말", lines)
        return "\n".join(L).rstrip() + "\n"

    def write_tags(self, path=None) -> pathlib.Path:
        path = pathlib.Path(path) if path else TAGS_MD
        tmp = path.with_name(path.name + ".tmp")
        tmp.write_text(self.tags_md(), encoding="utf-8")
        os.replace(tmp, path)
        return path

    # ----- 회사 제안 받아 넣기

    def merge_companies(self, proposal):
        """회사 제안을 회사 사전에 넣은 결과를 만든다(파일은 쓰지 않는다). (새 사전 내용, 한 일을 적은 줄들, 틀린 곳)

        제안은 {"companies": [...], "not": [...]} 또는 회사 항목의 목록이다. 항목의 칸은 회사 사전과 같고, 빠진 칸은 비워 둔 값으로 채운다.
        이름(name)이 같은 회사가 이미 있으면 제안에 적힌 칸만 고친다. 새 회사는 뒤에 잇는다.
        """
        data = json.loads(json.dumps(self.read("회사")))
        items = proposal.get("companies") if isinstance(proposal, dict) else proposal
        notes, bad = [], []
        if not isinstance(items, list):
            return data, notes, ["제안에 companies 목록이 없다"]
        by_key = {company_key(e["name"]): e for e in data["companies"] if isinstance(e, dict) and isinstance(e.get("name"), str)}
        for i, it in enumerate(items):
            if not isinstance(it, dict) or not isinstance(it.get("name"), str) or not company_key(it["name"]):
                bad.append("제안 companies[%d]: name 이 없다" % i)
                continue
            extra = [k for k in it if k not in COMPANY_KEYS and k not in COMPANY_OPTIONAL]
            if extra:
                bad.append("제안 companies[%d](%s): 회사 사전에 없는 칸이다: %s" % (i, it["name"], ", ".join(extra)))
                continue
            old = by_key.get(company_key(it["name"]))
            if old is None:
                new = {"name": it["name"]}
                for k in COMPANY_KEYS[1:]:
                    new[k] = it.get(k, json.loads(json.dumps(COMPANY_DEFAULT[k])))
                for k in COMPANY_OPTIONAL:
                    if k in it:
                        new[k] = it[k]
                data["companies"].append(new)
                by_key[company_key(it["name"])] = new
                notes.append("새 회사: %s" % it["name"])
            else:
                changed = [k for k in it if k != "name" and old.get(k) != it[k]]
                for k in changed:
                    old[k] = it[k]
                notes.append("고침: %s (%s)" % (old["name"], ", ".join(changed)) if changed else "그대로: %s" % old["name"])
        have = [_show(x) for x in data.get("not") or []]
        for it in (proposal.get("not") or []) if isinstance(proposal, dict) else []:
            if _show(it) not in have:
                data.setdefault("not", []).append(it)
                have.append(_show(it))
                notes.append("아닌 이름을 더함: %s" % (it if isinstance(it, str) else it.get("word")))
        bad += ["%s: %s" % (where, msg) for _, where, msg in self.problems_in("회사", data)]
        return data, notes, bad


# ---------------------------------------------------------------- 기본 사전(방법/사전/)으로 바로 쓰는 함수

_DEFAULT = None


def default() -> Lexicon:
    global _DEFAULT
    if _DEFAULT is None:
        _DEFAULT = Lexicon()
    return _DEFAULT


def load(name=None):
    """사전을 읽는다. 이름을 안 주면 {이름: 내용} 전부."""
    return default().load(name)


def company(name):
    """회사 이름 → 회사 사전의 항목 또는 None."""
    return default().company(name)


def company_mentions(text, extra=None) -> list:
    """글 속에 나온 회사 이름들 [{"text", "name"}]. Lexicon.company_mentions 를 본다."""
    return default().company_mentions(text, extra)


def model_companies() -> list:
    """모범 집합에 드는 회사 항목들."""
    return default().model_companies()


def role_group(role):
    """직무 글자 → 직무군."""
    return default().role_group(role)


def is_tech_role(text) -> bool:
    """수집 2순위(제조·기술 직무)로 볼 글인가."""
    return default().is_tech_role(text)


def is_near_role(text) -> bool:
    """모범 집합에서 가장 가까운 직무(AI·데이터·SW)로 볼 글인가."""
    return default().is_near_role(text)


def model_near(company_name, role):
    """회사 이름과 직무 → 모범 집합 안의 가까움(정리본의 model_near). 모범 집합이 아니면 None."""
    return default().model_near(company_name, role)


def target_companies() -> list:
    """지원할 만한 회사 항목들(모범 집합 가운데 까닭이 target 인 회사)."""
    return default().target_companies()


def word_rules() -> dict:
    """낱말 계측기가 쓰는 규칙과 문턱(낱말 사전을 쓰기 좋게 푼 것)."""
    return default().word_rules()


def style_patterns(path=None):
    """문체 패턴 사전을 읽는다. ([(번호, 정규식)], {번호: 이름}, 사전의 판)

    path 를 주면 그 파일을 읽는다(자리를 바꿔 시험할 때). 모양이나 정규식이 틀리면 어디가 틀렸는지 알리며 멈춘다.
    """
    lex = default()
    if path is None or pathlib.Path(path).resolve() == lex.path("문체패턴").resolve():
        return lex.style_patterns()
    try:
        with open(path, encoding="utf-8") as f:
            data = json.load(f)
    except (OSError, ValueError) as e:
        raise LexiconError("문체 패턴 사전 %s 을 읽지 못했다: %s" % (path, e))
    bad = []
    if _check_head(data, lambda where, msg: bad.append((where, msg))):
        _check_style(data, lambda where, msg: bad.append((where, msg)))
    if bad:
        raise LexiconError("문체 패턴 사전 %s 의 %s: %s" % (path, bad[0][0], bad[0][1]))
    return ([(p["id"], re.compile(p["regex"])) for p in data["patterns"]],
            {p["id"]: p["name"] for p in data["patterns"]}, data.get("version"))


# ---------------------------------------------------------------- 실행

def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="사전(방법/사전/*.json)을 보고, 태그.md 를 만들고, 이름이 어떻게 잡히는지 알아본다")
    ap.add_argument("--dir", default=None, help="사전 폴더(시험할 때만 바꾼다). 기본은 방법/사전")
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("check", help="사전 파일의 모양과 정규식을 본다")
    tp = sub.add_parser("tags", help="방법/태그.md 를 사전에서 다시 만든다")
    tp.add_argument("--out", default=None, help="쓸 자리. 기본은 방법/태그.md")
    cp = sub.add_parser("company", help="회사 이름이 어느 회사로 잡히는지 본다")
    cp.add_argument("names", nargs="+")
    rp = sub.add_parser("role", help="직무 이름이 어느 직무군으로 잡히는지 본다")
    rp.add_argument("names", nargs="+")
    mp = sub.add_parser("merge", help="회사 제안 파일을 회사 사전에 넣는다(--write 가 없으면 보기만 한다)")
    mp.add_argument("file")
    mp.add_argument("--write", action="store_true", help="회사 사전 파일을 실제로 고친다")
    a = ap.parse_args(argv)
    lex = Lexicon(a.dir)
    try:
        if a.cmd == "check":
            bad = lex.problems()
            for shown, where, msg in bad:
                print("FAIL %s %s: %s" % (shown, where, msg) if where else "FAIL %s" % msg)
            print("사전 %d개: 틀린 곳 %d" % (len(NAMES), len(bad)))
            return 1 if bad else 0
        if a.cmd == "tags":
            print("씀: %s" % lex.write_tags(a.out))
            return 0
        if a.cmd == "company":
            for n in a.names:
                e = lex.company(n)
                print("%s → %s" % (n, "사전에 없음" if e is None else "%s | %s%s" % (
                    e["name"], _show(lex.company_fields(n)), " | 지원할 만한 회사" if lex.is_target(e) else "")))
            return 0
        if a.cmd == "role":
            for n in a.names:
                print("%s → %s | 수집 2순위 %s | 가까운 직무(AI·데이터·SW) %s" % (
                    n, lex.role_group(n), "예" if lex.is_tech_role(n) else "아니오", "예" if lex.is_near_role(n) else "아니오"))
            return 0
        if a.cmd == "merge":
            try:
                with open(a.file, encoding="utf-8") as f:
                    proposal = json.load(f)
            except (OSError, ValueError) as e:
                print("제안 파일을 읽지 못했다: %s (%s)" % (a.file, e))
                return 1
            data, notes, bad = lex.merge_companies(proposal)
            for n in notes:
                print("- " + n)
            for b in bad:
                print("FAIL " + b)
            if bad:
                print("틀린 곳이 있어 쓰지 않는다.")
                return 1
            if not a.write:
                print("보기만 했다. 실제로 넣으려면 --write 를 붙인다(넣은 뒤 python3 tools/jaso.py build).")
                return 0
            data["updated"] = datetime.date.today().isoformat()
            tmp = lex.path("회사").with_name("회사.json.tmp")
            tmp.write_text(dumps(data), encoding="utf-8")
            os.replace(tmp, lex.path("회사"))
            print("씀: %s" % lex.shown("회사"))
            return 0
    except LexiconError as e:
        print("멈춤: %s" % e)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())

