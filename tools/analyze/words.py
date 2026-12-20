#!/usr/bin/env python3
"""낱말 계측기: 합격 글을 낱말 단위로 잰다(형태소 분석기 Kiwi).

계측기(measure.py)가 만든 분석/문장.jsonl 과 분석/문항.jsonl 을 읽어 문장을 말 조각(형태소)으로 가르고,
아래를 세어 분석/낱말.json 한 파일로 쓴다. 칸과 세는 법은 방법/분석_양식.md(5-5), 값과 문턱은 낱말 사전(방법/사전/낱말.json)이 정한다.
  keywords    문항 유형(과 모범 집합, 모범 집합의 가까움)마다 나머지보다 유독 많이 쓰는 낱말과 유독 적게 쓰는 낱말
  positions   답변의 첫 문장과 마지막 문장이 가운데 문장보다 많이 쓰는 낱말과 적게 쓰는 낱말(전체, 글이 넉넉한 문항 유형)
  phrases     되풀이 어구(이어진 형태소 3~7개): 전체, 자리(첫 · 가운데 · 마지막 문장), 문항 유형
  pairs       낱말 짝: 명사와 그 명사를 목적어로 받는 동사, 꾸미는 말과 명사
  marks       전문가가 좋다고 한 대목과 아쉽다고 한 대목에 유독 많은 낱말과 어구
  profile     품사 분포, 문장마다의 연결 어미 수, 낱말의 다양함

사용법 (작업 폴더에서):
  python3 tools/analyze/setup_words.py                  형태소 분석기를 작업 폴더의 .vendor/ 아래에 설치한다(처음 한 번)
  python3 tools/analyze/words.py                        분석/낱말.json 을 다시 만든다
  python3 tools/analyze/words.py --out 폴더             결과를 다른 폴더에 쓴다(분석/ 은 읽기만 한다)
  python3 tools/analyze/words.py --src 폴더 --norm 폴더   다른 자리의 분석 데이터와 정리본으로 잰다(시험할 때)
  python3 tools/analyze/words.py --no-cache             형태소 캐시를 읽지도 쓰지도 않는다

지키는 것:
  - 분석 데이터는 읽기만 한다. 쓰는 것은 낱말.json 과 형태소 캐시(낱말_형태소.jsonl)뿐이다. 둘 다 분석/ 아래라 밖에 올라가지 않는다.
  - 통계에 쓰는 글의 범위(같은 글과 나누기가 불확실한 글을 뺀다)와 묶음, 답변 안의 자리는 계측기(measure.py)와 같다.
    계측기를 고치지 않고 그 함수와 이름을 불러 쓴다. 다 잰 뒤 글 · 답변 · 문장 수가 통계.json 과 같은지 견줘 meta.check 에 적는다.
  - 통계에는 여러 글에 공통으로 나오는 낱말과 짧은 어구만 싣는다(전체에서 글 스무 건 이상. 낱말 사전의 floor_records).
    어느 한 글의 문장은 싣지 않는다. 고유 명사는 어구에서 자리표로 바꾸고, 회사 이름과 한 회사 글에 몰린 낱말은 따로 갈라 낸다.
  - 문턱, 내용어로 보는 품사, 세지 않는 낱말은 코드에 두지 않고 낱말 사전에서 읽는다. 그때의 값과 사전의 판을 meta 에 적는다.
  - 형태소 분석기가 없으면 멈추지 않고 건너뛴다고 알린 뒤 종료 코드 0 으로 끝낸다(캐시에 모든 문장이 있으면 분석기 없이도 잰다).
  - "합격 글에서 자주 보이는 말"까지만 말한다. 탈락 글과 견준 것이 아니다. 자주 나온다고 좋은 표현이라는 뜻이 아니다.
  - 분석기 말고는 파이썬 표준 라이브러리만 쓴다(3.9 이상).
"""
import argparse
import collections
import datetime
import hashlib
import json
import math
import os
import pathlib
import sys
import time

HERE = pathlib.Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
sys.path.insert(0, str(HERE))
import lexicon  # noqa: E402  사전 읽는 공용 모듈(tools/lexicon.py)
import measure  # noqa: E402  계측기. 글의 범위, 묶음의 이름, 답변 안의 자리를 여기서 가져다 쓴다
import setup_words  # noqa: E402  형태소 분석기를 까는 자리(.vendor/<파이썬 판>)
import stamp  # noqa: E402  결정적 생성 시각 도우미(tools/analyze/stamp.py)

ROOT = HERE.parents[1]
SRC = ROOT / "분석"
NORM = ROOT / "모범" / "정리"
OUT_NAME = "낱말.json"
CACHE_NAME = "낱말_형태소.jsonl"
STATS_NAME = "통계.json"
VERSION = "0.8"                  # 따르는 분석_양식.md 의 판
CACHE_FORMAT = 1
SKIP_NOTE = "낱말 분석을 건너뛴다. python3 tools/analyze/setup_words.py 로 설치한다"
NO_DATA = "분석 데이터가 없다(문장.jsonl, 문항.jsonl). python3 tools/jaso.py build 를 먼저 돌린다"

# 묶음의 갈래. 앞의 넷은 계측기가 문장을 끝맺는 말을 세는 갈래(measure.FRAME_DIMS)와 같고, 뒤의 셋은 문장마다 갈리는 갈래다
ALL = "전체"
DIM_MODEL, DIM_NEAR, DIM_TYPE = "모범 집합", measure.NEAR_DIM, "문항 유형"
DIM_SLOT, DIM_TYPE_SLOT, DIM_MARK = "자리", "문항 유형의 자리", "전문가 표시"
SLOTS = list(measure.FRAME_SLOTS)                 # first · middle · last
SIDES = list(measure.KINDS) + [measure.MARK_NONE]  # 좋은점 · 아쉬운점 · 표시 없음

# 코드가 알아야 하는 Kiwi(세종) 품사 태그. 어느 품사를 세고 어느 낱말을 빼는지는 낱말 사전이 정한다
TAG_NOUN, TAG_PROPER, TAG_VERB, TAG_ADJECTIVE, TAG_ADVERB = "NNG", "NNP", "VV", "VA", "MAG"
TAG_LATIN, TAG_NUMBER = "SL", "SN"
TAG_OBJECT, TAG_ADVERBIAL = "JKO", "JKB"         # 목적격 조사(을/를), 부사격 조사(에, 으로 …)
TAG_MODIFIER, TAG_CONNECT, TAG_PAST, TAG_COPULA = "ETM", "EC", "EP", "VCP"
ADNOMINAL = "적"                                  # '효율적 방법'처럼 뒤의 명사를 꾸미는 명사의 뒷가지
TOWARD = ("으로", "로")                            # '~을 바탕으로'의 조사


class WordsError(Exception):
    """분석 데이터가 없거나 읽지 못했다."""


# ---------------------------------------------------------------- 형태소 분석기와 캐시

class KiwiAnalyzer:
    """형태소 분석기 Kiwi. 문장 글의 목록을 받아 문장마다 (조각, 품사, 시작, 끝)의 목록을 차례대로 내놓는다."""

    def __init__(self, spec):
        import kiwipiepy
        self.package = spec["package"]
        self.version = str(kiwipiepy.__version__)
        self.kiwi = kiwipiepy.Kiwi(model_type=spec.get("model") or None)
        self.model = str(getattr(self.kiwi, "model_type", None) or spec.get("model"))
        try:
            import kiwipiepy_model
            self.model_version = str(getattr(kiwipiepy_model, "__version__", "") or "") or None
        except ImportError:
            self.model_version = None

    def identity(self) -> dict:
        """결과와 캐시에 적는 분석기의 이름표. 이것이 같으면 같은 문장을 같게 가른다고 본다."""
        return {"name": "Kiwi", "package": self.package, "version": self.version, "model": self.model,
                "model_version": self.model_version, "options": {"compatible_jamo": True}}

    def analyze(self, texts):
        # compatible_jamo: 받침만 있는 조각(ᆫ, ᆯ, ᆸ니다)을 화면에 보이는 글자(ㄴ, ㄹ, ㅂ니다)로 받는다
        for toks in self.kiwi.tokenize(list(texts), compatible_jamo=True):
            yield [(t.form, t.tag, t.start, t.start + t.len) for t in toks]


def load_analyzer(rules, root=ROOT):
    """형태소 분석기를 찾아 돌려준다. (분석기, None) 또는 (None, 못 찾은 까닭)."""
    setup_words.use(root)
    try:
        return KiwiAnalyzer(rules["analyzer"]), None
    except ImportError:
        return None, "형태소 분석기(%s)가 이 파이썬에 설치돼 있지 않다" % rules["analyzer"]["package"]
    except Exception as e:      # 모델 파일을 읽지 못하는 등. 멈추지 않고 건너뛴다
        return None, "형태소 분석기를 부르지 못했다: %s" % e


def text_key(text) -> str:
    """문장 글의 지문. 캐시에서 이 값으로 찾는다."""
    return hashlib.blake2b(text.encode("utf-8"), digest_size=10).hexdigest()


def same_analyzer(identity, spec) -> bool:
    """캐시에 적힌 분석기가 낱말 사전이 정한 분석기(꾸러미, 판, 모델)와 같은가."""
    return isinstance(identity, dict) and all(identity.get(k) == spec.get(k) for k in ("package", "version", "model"))


def read_cache(path):
    """형태소 캐시를 읽는다. (캐시를 만든 분석기의 이름표, {지문: 형태소}). 없거나 깨졌으면 (None, {}).

    형태소는 (조각들을 탭으로 이은 글, 품사들을 탭으로 이은 글, 시작 자리들, 끝 자리들)이다. 문장이 많아 풀지 않은 채로 들고 있는다.
    """
    entries = {}
    try:
        with open(path, encoding="utf-8") as f:
            head = json.loads(f.readline() or "null")
            if not isinstance(head, dict) or head.get("format") != CACHE_FORMAT:
                return None, {}
            for line in f:
                key, forms, tags, starts, ends = json.loads(line)
                entries[key] = (forms, tags, starts, ends)
    except (OSError, ValueError, TypeError):
        return None, {}
    return head.get("analyzer"), entries


def write_cache(path, identity, entries, keys):
    """형태소 캐시를 통째로 다시 쓴다. keys(지금 쓰는 문장의 지문)에 든 것만 남긴다."""
    path = pathlib.Path(path)
    tmp = path.with_name(path.name + ".tmp")
    with open(tmp, "w", encoding="utf-8") as f:
        f.write(json.dumps({"cache": CACHE_NAME, "format": CACHE_FORMAT, "analyzer": identity}, ensure_ascii=False) + "\n")
        for key in keys:
            f.write(json.dumps([key] + list(entries[key]), ensure_ascii=False, separators=(",", ":")) + "\n")
    os.replace(tmp, path)


def tokenize(texts, analyzer, entries):
    """문장 글마다 형태소를 얻는다. 캐시(entries)에 있으면 그것을 쓰고 없는 것만 분석기에 맡긴다.

    ({지문: 형태소}, 새로 분석한 수)를 돌려준다. 분석기가 없는데 캐시에 없는 문장이 있으면 (None, 없는 수)다.
    """
    keys = {}
    for text in texts:
        keys.setdefault(text_key(text), text)
    missing = [k for k in keys if k not in entries]
    if missing and analyzer is None:
        return None, len(missing)
    if missing:
        for key, toks in zip(missing, analyzer.analyze([keys[k] for k in missing])):
            entries[key] = ("\t".join(t[0].replace("\t", " ") for t in toks), "\t".join(t[1] for t in toks),
                            [t[2] for t in toks], [t[3] for t in toks])
    return {k: entries[k] for k in keys}, len(missing)


def unpack(packed) -> list:
    """캐시에 든 형태소를 (조각, 품사, 시작, 끝)의 목록으로 푼다. 품사에서 규칙·불규칙 표시는 뗀다."""
    forms, tags, starts, ends = packed
    if not tags:
        return []
    return [(f, base_tag(t), a, b) for f, t, a, b in zip(forms.split("\t"), tags.split("\t"), starts, ends)]


# ---------------------------------------------------------------- 형태소에서 낱말로

def base_tag(tag) -> str:
    """품사 태그에서 규칙·불규칙 표시(-R, -I)를 뗀다."""
    i = tag.find("-")
    return tag if i < 0 else tag[:i]


def glue_latin(toks, rules) -> list:
    """기호로 이어 쓴 알파벳·숫자 줄(R&D, B2B, S-OIL)을 알파벳 낱말 하나로 붙인다. toks 는 (조각, 품사, 시작, 끝)의 목록이다.

    띄지 않고 이어진 알파벳·숫자 조각과 그 사이의 이음 기호(낱말 사전의 latin.glue)를 한 줄로 본다. 알파벳이 하나도 없는 줄(2023.03)과
    조각이 하나뿐인 줄은 그대로 둔다. 줄 끝의 이음 기호는 줄에 넣지 않는다.
    """
    glue = rules["latin"]["glue"]
    out = []
    n = len(toks)
    i = 0
    while i < n:
        if toks[i][1] in (TAG_LATIN, TAG_NUMBER):
            j, last = i + 1, i
            while j < n and toks[j][2] == toks[j - 1][3]:
                tag = toks[j][1]
                if tag in (TAG_LATIN, TAG_NUMBER):
                    last = j
                elif not (tag[:1] == "S" and toks[j][0] in glue):
                    break
                j += 1
            if last > i and any(toks[k][1] == TAG_LATIN for k in range(i, last + 1)):
                out.append(("".join(toks[k][0] for k in range(i, last + 1)), TAG_LATIN, toks[i][2], toks[last][3]))
                i = last + 1
                continue
        out.append(toks[i])
        i += 1
    return out


def units_of(toks, rules) -> list:
    """형태소 줄을 낱말로 묶는다. [(갈래, 낱말)]을 돌려준다. toks 는 (조각, 품사, 시작, 끝)의 목록이고 품사는 base_tag 를 거친 것이다.

    갈래는 내용어면 낱말 사전의 품사 이름(명사, 동사 …), 아니면 품사 태그 그대로다. 묶는 법(낱말 사전의 join):
      앞가지 + 뿌리            재/XPN 검토/NNG → 명사 재검토
      뿌리 + 명사 뒷가지        전문/NNG 성/XSN → 명사 전문성. 버리는 뒷가지(들, 님 …)는 붙이지 않고 버린다
      뿌리 + 동사·형용사 뒷가지  개선/NNG 하/XSV → 동사 개선하다, 깨끗/XR 하/XSA → 형용사 깨끗하다
      동사, 형용사              배우/VV → 동사 배우다
    띄어 쓴 조각은 붙이지 않는다. 뒷가지가 붙지 않은 어근(XR)은 내용어로 세지 않는다.
    """
    join, class_of = rules["join"], rules["class_of"]
    roots, prefixes, noun_suffix, drop = join["roots"], join["prefix"], join["noun_suffix"], join["drop_suffix"]
    predicate = join["verb_suffix"] | join["adjective_suffix"]
    noun = class_of.get(TAG_NOUN)
    conjugated = (class_of.get(TAG_VERB), class_of.get(TAG_ADJECTIVE))
    out = []
    n = len(toks)
    i = 0
    while i < n:
        k = i
        while k + 1 < n and toks[k][1] in prefixes and toks[k + 1][2] <= toks[k][3]:
            k += 1
        form, tag = toks[k][0], toks[k][1]
        if tag in roots:
            word, kind = "".join(t[0] for t in toks[i:k + 1]), class_of.get(tag)
            j = k + 1
            cut = False
            while j < n and toks[j][1] in noun_suffix and toks[j][2] <= toks[j - 1][3]:
                if toks[j][0] in drop:
                    cut = True
                    j += 1
                    break
                word, kind = word + toks[j][0], noun
                j += 1
            if not cut and j < n and toks[j][2] <= toks[j - 1][3]:
                t = toks[j][1]
                if t in predicate:
                    word, kind = word + toks[j][0] + "다", class_of.get(t)
                    j += 1
                elif t in join["adverb_suffix"]:
                    word, kind = word + toks[j][0], class_of.get(TAG_ADVERB)
                    j += 1
            out.append((kind or tag, word))
            i = j
            continue
        if k > i:                                   # 앞가지 뒤에 뿌리가 오지 않았다. 앞가지를 그대로 내보내고 다음 조각부터 다시 본다
            out.extend((t[1], t[0]) for t in toks[i:k])
            i = k
            continue
        kind = class_of.get(tag)
        if kind is None or tag in predicate:
            out.append((tag, form))
        elif kind in conjugated:
            out.append((kind, form + "다"))
        elif tag == TAG_LATIN:
            out.append((kind, form.upper()))
        else:
            out.append((kind, form))
        i += 1
    return out


class Vocab:
    """낱말과 형태소에 번호를 매긴다. 세지 않는 낱말(기능 낱말, 한 글자 명사, 자리 채움용 영문)은 번호가 -1 이다."""

    def __init__(self, rules):
        self.rules = rules
        class_of = rules["class_of"]
        self.kinds = list(rules["classes"])
        self.noun, self.proper = class_of.get(TAG_NOUN), class_of.get(TAG_PROPER)
        self.verb, self.adjective = class_of.get(TAG_VERB), class_of.get(TAG_ADJECTIVE)
        self.adverb, self.latin = class_of.get(TAG_ADVERB), class_of.get(TAG_LATIN)
        self.names = (self.noun, self.proper, self.latin)        # 회사 이름에 들 수 있는 품사
        self.word_ids = {}          # (갈래, 낱말) → 번호 또는 -1
        self.words = []             # 번호 → (낱말, 품사 이름)
        self.morph_ids = {}         # "조각/품사" 또는 자리표 → 번호
        self.morphs = []            # 번호 → "조각/품사" 또는 자리표
        self.placeholder_ids = set()
        self.morph_memo = {}        # (조각, 품사) → 번호. 같은 조각을 다시 따지지 않으려고 둔다

    def counted(self, kind, word) -> bool:
        """내용어로 세는 낱말인가."""
        rules = self.rules
        if kind not in self.kinds or word in rules["stop"]:
            return False
        if kind == self.noun and len(word) == 1:
            return word in rules["one_syllable"]
        if kind == self.proper and len(word) == 1:
            return False
        if kind == self.latin:
            latin = rules["latin"]
            return len(word) >= latin["min_len"] and word not in latin["stop"] and not any(rx.search(word) for rx in latin["skip"])
        return True

    def word_id(self, unit) -> int:
        """낱말 단위 (갈래, 낱말)의 번호. 세지 않는 낱말이면 -1."""
        i = self.word_ids.get(unit)
        if i is None:
            if self.counted(unit[0], unit[1]):
                i = len(self.words)
                self.words.append((unit[1], unit[0]))
            else:
                i = -1
            self.word_ids[unit] = i
        return i

    def morph_id(self, form, tag) -> int:
        """어구를 셀 때의 형태소 번호. 어구가 넘지 못하는 품사(문장부호, 기호)는 -1, 자리표로 바꾸는 품사는 자리표의 번호다.

        앞말의 받침에 따라 모양만 바뀌는 조사와 어미(을/를, ㄴ/은 …)는 낱말 사전의 allomorphs 에 적힌 짝의 이름으로 모아 한 번호를 준다.
        """
        rules = self.rules
        key = rules["placeholders"].get(tag)
        held = key is not None
        if not held:
            if tag.startswith(rules["breaks"]):
                return -1
            key = rules["allomorphs"].get((form, tag), form) + "/" + tag
        i = self.morph_ids.get(key)
        if i is None:
            i = self.morph_ids[key] = len(self.morphs)
            self.morphs.append(key)
            if held:
                self.placeholder_ids.add(i)
        return i


def find_pairs(units, ids, vocab) -> tuple:
    """한 문장의 낱말 짝을 찾는다. ([(명사, 동사)], [(꾸미는 말, 명사)])이고 값은 낱말 번호다.

    구문을 분석한 것이 아니라 이웃한 조각으로 어림한 것이다.
      목적어와 동사   '명사+을/를' 뒤로 pair_window 개의 낱말 조각 안에서 가장 먼저 나오는 동사. 그 사이에 또 다른 '을/를'이나
                    문장부호가 나오면 짝을 짓지 않는다. '~을 바탕으로'처럼 바로 뒤에 '명사+으로'가 오면 동사 없이 굳은 말로 보고 넘어간다.
                    가장 먼저 나온 동사가 세지 않는 낱말(하다, 통하다 …)이면 짝을 짓지 않는다
      꾸미는 말과 명사  '동사·형용사 + 꾸미는 말끝(ㄴ, 는, ㄹ, 던)' 바로 뒤의 명사. '~적인 + 명사'와 '~적 + 명사'의 '~적'도 꾸미는 말로 본다
    """
    rules = vocab.rules
    window = rules["thresholds"]["pair_window"]
    breaks, held = rules["breaks"], rules["placeholders"]
    noun, predicates = vocab.noun, (vocab.verb, vocab.adjective)
    obj, mod = [], []
    n = len(units)
    for i in range(1, n):
        kind = units[i][0]
        if kind == TAG_OBJECT and ids[i - 1] >= 0 and units[i - 1][0] == noun:
            if i + 2 < n and units[i + 1][0] in vocab.names and units[i + 2][0] == TAG_ADVERBIAL and units[i + 2][1] in TOWARD:
                continue
            for j in range(i + 1, min(n, i + 1 + window)):
                other = units[j][0]
                if other == vocab.verb:
                    if ids[j] >= 0:
                        obj.append((ids[i - 1], ids[j]))
                    break
                if other == TAG_OBJECT or (other.startswith(breaks) and other not in held):
                    break
        elif kind == TAG_MODIFIER and i + 1 < n and ids[i + 1] >= 0 and units[i + 1][0] == noun:
            p = i - 1
            if p > 0 and units[p][0] == TAG_PAST:
                p -= 1
            if ids[p] >= 0 and units[p][0] in predicates:
                mod.append((ids[p], ids[i + 1]))
            elif p > 0 and units[p][0] == TAG_COPULA and ids[p - 1] >= 0 and units[p - 1][0] == noun and units[p - 1][1].endswith(ADNOMINAL):
                mod.append((ids[p - 1], ids[i + 1]))
        if ids[i] >= 0 and ids[i - 1] >= 0 and kind == noun and units[i - 1][0] == noun \
                and len(units[i - 1][1]) > len(ADNOMINAL) and units[i - 1][1].endswith(ADNOMINAL):
            mod.append((ids[i - 1], ids[i]))
    return obj, mod


# ---------------------------------------------------------------- 글, 답변, 문장

class Record:
    """글 한 건(지원서 하나)."""
    __slots__ = ("rid", "company", "names", "questions", "marked")

    def __init__(self, rid, company, names):
        self.rid, self.company, self.names = rid, company, names      # names: 그 회사를 가리키는 이름들(낱말이 회사 이름인지 볼 때 쓴다)
        self.questions = []
        self.marked = False          # 답변에서 자리를 찾은 전문가 표시가 하나라도 있는 글인가


class Question:
    """답변 하나(문항 하나에 쓴 글)."""
    __slots__ = ("record", "types", "groups", "text", "sents", "tags")

    def __init__(self, record, types, groups, text):
        self.record, self.types, self.groups, self.text = record, types, groups, text
        self.sents = []
        self.tags = collections.Counter()      # 품사 태그마다의 형태소 수


class Sent:
    """본문 문장 하나. 소제목은 만들지 않는다."""
    __slots__ = ("text", "question", "mark", "groups", "phrase_groups", "starts", "ends", "mids", "words", "kept", "obj", "mod",
                 "morphemes", "connect", "modifier", "grams", "gram_at")

    def __init__(self, text, question, mark):
        self.text, self.question, self.mark = text, question, mark


class Names:
    """묶음(갈래, 값)에 번호를 매긴다."""

    def __init__(self):
        self.ids = {}
        self.items = []

    def get(self, dim, key) -> int:
        i = self.ids.get((dim, key))
        if i is None:
            i = self.ids[(dim, key)] = len(self.items)
            self.items.append((dim, key))
        return i

    def of(self, dim) -> list:
        """그 갈래의 (값, 번호)들. 처음 나온 차례다."""
        return [(key, i) for i, (d, key) in enumerate(self.items) if d == dim]


def read_jsonl(path):
    with open(path, encoding="utf-8") as f:
        for line in f:
            if line.strip():
                yield json.loads(line)


def stat_scope(norm, with_low=False, with_dup=False) -> dict:
    """통계에서 빼는 글을 정리본에서 가려낸다. {글 번호: "dup"(같은 글) 또는 "low"(나누기 불확실)}.

    계측기(measure.run)와 같은 차례와 같은 잣대로 본다: 정리본 파일을 이름 차례로 읽으며 같은 dup_key 가 두 번째로 나온 글,
    parse.confidence 가 낮음인 글.
    """
    skip = {}
    seen = set()
    for path in sorted(pathlib.Path(norm).glob("*.jsonl")):
        for rec in measure.read_records(path):
            if rec is None:
                continue
            key = rec.get("dup_key")
            dup = key is not None and key in seen
            if key is not None:
                seen.add(key)
            low = (rec.get("parse") or {}).get("confidence") == "낮음" if isinstance(rec.get("parse"), dict) else False
            if dup and not with_dup:
                skip[rec.get("id")] = "dup"
            elif low and not with_low:
                skip[rec.get("id")] = "low"
    return skip


def company_of(name, lex) -> tuple:
    """회사 이름을 (회사를 가리는 열쇠, 그 회사를 가리키는 이름들)로. 이름이 없으면 (None, []).

    회사 사전에 있는 회사면 사전의 이름으로 모으고(다른 표기를 한 회사로 센다), 없으면 "(주)"와 빈칸을 뗀 이름을 쓴다.
    이름들은 "(주)"와 빈칸을 떼고 대문자로 맞춘 것이고, 낱말이 회사 이름인지 볼 때 쓴다(사전의 다른 이름까지 넣는다).
    """
    if not name or not isinstance(name, str):
        return None, []
    entry = lex.company(name)
    key = entry["name"] if entry else lexicon.company_key(name)
    names = []
    for x in [name] + ([entry["name"]] + list(entry["aliases"]) if entry else []):
        plain = lexicon.company_plain(x).upper()
        if len(plain) > 1 and plain not in names:
            names.append(plain)
    return (key or None), names


def read_corpus(src, skip, lex) -> tuple:
    """문항.jsonl 과 문장.jsonl 에서 통계에 쓰는 글을 읽는다. (글 목록, 묶음 이름표)를 돌려준다.

    계측기와 같게: 뺀 글(skip)과 답변이 없는 문항은 넣지 않고, 소제목은 문장으로 세지 않는다. 답변 안의 자리는 본문 문장만으로 가른다.
    전문가 표시가 걸친 문장(소제목 포함)이 하나라도 있는 글만 문장을 세 쪽(좋은점 · 아쉬운점 · 표시 없음)으로 가른다.
    """
    src = pathlib.Path(src)
    names = Names()
    g_all = names.get(ALL, ALL)
    records, by_id, by_key = [], {}, {}
    model_yes = measure.MODEL_LABELS[True]
    for row in read_jsonl(src / "문항.jsonl"):
        rid = row.get("id")
        if rid in skip or row.get("chars") is None:
            continue
        rec = by_id.get(rid)
        if rec is None:
            company, known = company_of(row.get("company"), lex)
            rec = by_id[rid] = Record(rid, company, known)
            records.append(rec)
        types = list(row.get("q_types") or [measure.Q_DEFAULT])
        model = measure.MODEL_LABELS.get(row.get("model"), measure.NONE_LABEL)
        groups = [g_all, names.get(DIM_MODEL, model)]
        if model == model_yes:
            near = row.get("model_near")
            groups.append(names.get(DIM_NEAR, measure.NONE_LABEL if near is None else str(near)))
        groups += [names.get(DIM_TYPE, t) for t in types]
        q = Question(rec, types, groups, row.get("question") or None)
        rec.questions.append(q)
        by_key[(rid, row.get("q_no"))] = q
    for row in read_jsonl(src / "문장.jsonl"):
        q = by_key.get((row.get("id"), row.get("q_no")))
        if q is None:
            continue
        if row.get("marked"):
            q.record.marked = True
        if row.get("is_subtitle"):
            continue
        text = measure.LIST_MARK_RE.sub("", row.get("text") or "", count=1)      # 줄 앞의 번호와 글머리표는 뗀다(계측기와 같다)
        q.sents.append(Sent(text, q, row.get("marked")))
    for rec in records:
        for q in rec.questions:
            n = len(q.sents)
            for i, s in enumerate(q.sents):
                slot = measure.frame_slot(i, n)
                slot_id = names.get(DIM_SLOT, slot)
                s.groups = q.groups + [slot_id] + [names.get(DIM_TYPE_SLOT, (t, slot)) for t in q.types]
                s.phrase_groups = [g_all, slot_id] + [names.get(DIM_TYPE, t) for t in q.types]
                if rec.marked:
                    side = names.get(DIM_MARK, s.mark or measure.MARK_NONE)
                    s.groups.append(side)
                    s.phrase_groups.append(side)
    return records, names


def derive(sent, toks, vocab) -> None:
    """문장 하나의 형태소(조각들, 품사들, 시작들, 끝들)에서 통계에 쓸 것을 뽑아 문장에 적는다.

    starts · ends 조각마다 글 안의 자리, mids 어구를 셀 때의 형태소 번호(-1 은 어구가 넘지 못하는 자리), words 내용어의 낱말 번호,
    obj · mod 낱말 짝, morphemes 형태소 수(문장부호 제외), connect · modifier 연결 어미와 꾸미는 말끝의 수.
    """
    rules, memo = vocab.rules, vocab.morph_memo
    merged = glue_latin(unpack(toks), rules)
    sent.starts = [t[2] for t in merged]
    sent.ends = [t[3] for t in merged]
    mids = []
    for t in merged:
        key = (t[0], t[1])
        m = memo.get(key)
        if m is None:
            m = memo[key] = vocab.morph_id(t[0], t[1])
        mids.append(m)
    sent.mids = mids
    units = units_of(merged, rules)
    ids = [vocab.word_id(u) for u in units]
    sent.words = [i for i in ids if i >= 0]
    sent.obj, sent.mod = find_pairs(units, ids, vocab)
    kept = [t[1] for t, m in zip(merged, mids) if m >= 0]
    sent.morphemes = len(kept)
    sent.connect = kept.count(TAG_CONNECT)
    sent.modifier = kept.count(TAG_MODIFIER)
    sent.question.tags.update(kept)
    sent.grams, sent.gram_at = [], []


def by_company(records):
    """글을 회사별로 모아 (회사, 그 회사의 글들)을 차례대로 내놓는다. 회사를 모르는 글은 맨 뒤에 한 건씩 (None, [글])로 나온다."""
    known = collections.OrderedDict()
    unknown = []
    for rec in records:
        if rec.company is None:
            unknown.append(rec)
        else:
            known.setdefault(rec.company, []).append(rec)
    for company in sorted(known):
        yield company, known[company]
    for rec in unknown:
        yield None, [rec]


def sentences(records):
    for rec in records:
        for q in rec.questions:
            for s in q.sents:
                yield s


# ---------------------------------------------------------------- 세기

class Tally:
    """묶음마다 열쇠(낱말 번호, 어구 번호)가 나온 횟수와, 그 열쇠가 나온 글 수와 회사 수를 센다.

    글을 회사별로 모아 차례대로 넣는다: 문장마다 add, 글이 끝나면 end_record, 회사가 끝나면 end_company.
    watch 로 준 묶음에서는 열쇠마다 한 회사의 글에 얼마나 몰렸는지도 본다(known 회사를 아는 글 수, top 그 가운데 한 회사의 글 수로 가장 큰 값).
    """

    def __init__(self, watch=None):
        self.count = collections.defaultdict(collections.Counter)        # 묶음 → {열쇠: 횟수}
        self.records = collections.defaultdict(collections.Counter)      # 묶음 → {열쇠: 글 수}
        self.companies = collections.defaultdict(collections.Counter)    # 묶음 → {열쇠: 회사 수}
        self.watch = watch
        self.known = collections.Counter()
        self.top = {}
        self._record = collections.defaultdict(set)
        self._company = collections.defaultdict(set)
        self._watched = collections.Counter()                            # 지금 회사에서 {열쇠: 글 수}

    def add(self, groups, keys):
        for g in groups:
            self.count[g].update(keys)
            self._record[g].update(keys)

    def end_record(self):
        for g, keys in self._record.items():
            self.records[g].update(keys)
            self._company[g] |= keys
        if self.watch in self._record:
            self._watched.update(self._record[self.watch])
        self._record = collections.defaultdict(set)

    def end_company(self, known=True):
        if known:                                   # 회사를 모르는 글은 회사 수에 넣지 않는다
            for g, keys in self._company.items():
                self.companies[g].update(keys)
            top = self.top
            for key, n in self._watched.items():
                if n > top.get(key, 0):
                    top[key] = n
            self.known.update(self._watched)
        self._company = collections.defaultdict(set)
        self._watched = collections.Counter()


def tally(records, groups_of, keys_of, watch=None) -> Tally:
    """모든 문장을 돌며 묶음마다 센다. groups_of(문장)은 그 문장이 드는 묶음들, keys_of(문장)은 그 문장의 열쇠들이다."""
    t = Tally(watch)
    for company, recs in by_company(records):
        for rec in recs:
            for q in rec.questions:
                for s in q.sents:
                    keys = keys_of(s)
                    if keys:
                        t.add(groups_of(s), keys)
            t.end_record()
        t.end_company(company is not None)
    return t


class Sizes:
    """묶음마다의 크기: 글, 답변, 문장, 형태소, 내용어의 수."""

    def __init__(self, records):
        self.records, self.questions, self.sentences = collections.Counter(), collections.Counter(), collections.Counter()
        self.morphemes, self.words = collections.Counter(), collections.Counter()
        for rec in records:
            seen = set()
            for q in rec.questions:
                seen.update(q.groups)
                for g in q.groups:
                    self.questions[g] += 1
                for s in q.sents:
                    seen.update(s.groups)
                    n = len(s.words)
                    for g in s.groups:
                        self.sentences[g] += 1
                        self.morphemes[g] += s.morphemes
                        self.words[g] += n
            for g in seen:
                self.records[g] += 1

    def of(self, g, questions=True) -> dict:
        js = {"records": self.records[g]}
        if questions:
            js["questions"] = self.questions[g]
        js.update(sentences=self.sentences[g], morphemes=self.morphemes[g], words=self.words[g])
        return js


def log_likelihood(a, b, n1, n2) -> float:
    """로그 가능도(LL). 크기가 n1, n2 인 두 묶음에서 a 번, b 번 나온 말의 차이가 우연이 아니라는 증거의 세기다."""
    whole = float(n1 + n2)
    e1, e2 = n1 * (a + b) / whole, n2 * (a + b) / whole
    ll = 0.0
    if a:
        ll += a * math.log(a / e1)
    if b:
        ll += b * math.log(b / e2)
    return 2.0 * ll


def log_ratio(a, b, n1, n2, zero) -> float:
    """차이의 크기(Log Ratio). 두 묶음에서의 잦기(횟수 ÷ 크기)의 비에 밑이 2인 로그를 씌운다. 1 이면 두 배, -1 이면 절반이다.

    한쪽이 0번이면 0 대신 zero 를 넣는다(낱말 사전의 key_zero).
    """
    return math.log((a or zero) / float(n1), 2) - math.log((b or zero) / float(n2), 2)


def log_dice(pair, left, right) -> float:
    """낱말 짝의 점수(logDice). 같이 나온 횟수 pair, 두 낱말이 그 관계에 나온 횟수 left · right. 가장 높으면 14 이고 1점이 두 배다."""
    return 14.0 + math.log(2.0 * pair / (left + right), 2)


def mattr(ids, window):
    """낱말의 다양함(MATTR): 길이 window 의 창을 한 낱말씩 옮기며 창 안의 서로 다른 낱말 비율을 평균한다. 글이 창보다 짧으면 None.

    글 전체의 서로 다른 낱말 비율은 글이 길수록 낮아지지만, 이 값은 창의 길이가 같아 글의 길이에 덜 흔들린다.
    """
    n = len(ids)
    if window < 1 or n < window:
        return None
    seen = {}
    kinds = 0
    total = 0
    for i, w in enumerate(ids):
        c = seen.get(w, 0)
        if not c:
            kinds += 1
        seen[w] = c + 1
        if i >= window:
            old = ids[i - window]
            c = seen[old] - 1
            seen[old] = c
            if not c:
                kinds -= 1
        if i >= window - 1:
            total += kinds
    return total / float((n - window + 1) * window)


def find_grams(records, min_count, min_n, max_n) -> list:
    """전체에서 min_count 번 이상 나온 형태소 줄(길이 min_n~max_n)을 찾는다. 찾은 줄의 목록을 돌려준다(자리가 곧 어구 번호다).

    문장마다 그 문장에서 시작하는 줄의 번호(grams)와 시작 자리(gram_at)를 적는다. 짧은 줄부터 길이를 하나씩 늘린다:
    길이 n 인 줄이 그만큼 자주 나오려면 그 앞쪽과 뒤쪽의 길이 n-1 인 줄도 그만큼은 나와야 하므로, 그런 자리에서만 센다.
    """
    sents = [s for s in sentences(records) if s.mids]
    ones = collections.Counter()
    for s in sents:
        ones.update(s.mids)
    keep = set(m for m, c in ones.items() if m >= 0 and c >= min_count)
    alive = [[i for i, m in enumerate(s.mids) if m in keep] for s in sents]      # 문장마다, 길이 n-1 인 잦은 줄이 시작하는 자리
    grams = []
    for n in range(2, max_n + 1):
        count = collections.Counter()
        for s, at in zip(sents, alive):
            if len(at) > 1:
                mids, here = s.mids, set(at)
                count.update(tuple(mids[i:i + n]) for i in at if i + 1 in here)
        ids = {}
        for gram in sorted(g for g, c in count.items() if c >= min_count):
            ids[gram] = len(grams) + len(ids) if n >= min_n else -1
        if n >= min_n:
            grams.extend(sorted(ids))
        nxt = []
        for s, at in zip(sents, alive):
            found = []
            if len(at) > 1:
                mids, here = s.mids, set(at)
                for i in at:
                    if i + 1 in here:
                        k = ids.get(tuple(mids[i:i + n]))
                        if k is not None:
                            found.append(i)
                            if k >= 0:
                                s.grams.append(k)
                                s.gram_at.append(i)
            nxt.append(found)
        alive = nxt
    return grams


def gram_edges(records, grams, min_words) -> tuple:
    """어구마다 (어절 min_words 개 이상에 걸친 횟수, 문장의 맨 앞에서 시작한 횟수, 문장의 맨 끝에서 끝난 횟수)를 센다.

    어절은 띄어 쓴 한 덩어리다. 문장의 맨 앞과 맨 끝은 문장부호를 뺀 첫 형태소와 마지막 형태소다.
    """
    lens = [len(g) for g in grams]
    wide, first, last = [0] * len(grams), [0] * len(grams), [0] * len(grams)
    for s in sentences(records):
        if not s.grams:
            continue
        starts, ends, mids = s.starts, s.ends, s.mids
        word_no, c, end = [], 0, -1
        for i in range(len(mids)):
            if starts[i] > end:              # 앞 조각과 떨어져 있다: 새 어절
                c += 1
            word_no.append(c)
            if ends[i] > end:
                end = ends[i]
        head = next(i for i, m in enumerate(mids) if m >= 0)
        tail = max(i for i, m in enumerate(mids) if m >= 0)
        for k, at in zip(s.grams, s.gram_at):
            to = at + lens[k] - 1
            if word_no[to] - word_no[at] + 1 >= min_words:
                wide[k] += 1
            if at == head:
                first[k] += 1
            if to == tail:
                last[k] += 1
    return wide, first, last


def surface(s, at, length, held, morphs) -> tuple:
    """문장 s 의 at 자리에서 시작하는 형태소 length 개를 글에 쓰인 모습으로 되돌린다. (앞말에 붙었나, 겉모습, 뒷말이 붙었나)

    겉모습은 첫 조각의 시작부터 마지막 조각의 끝까지의 글이다. 자리표로 바꾸는 조각은 자리표로 적는다. '했'처럼 두 조각이 한 글자에
    녹아 있으면 그 글자가 통째로 들어간다(그래서 '었+습니다'의 겉모습은 '했습니다'가 된다).
    """
    text, starts, ends, mids = s.text, s.starts, s.ends, s.mids
    begin = pos = starts[at]
    parts = []
    for k in range(at, at + length):
        a, b = starts[k], ends[k]
        if a > pos:
            parts.append(text[pos:a])
            pos = a
        if mids[k] in held:
            parts.append(morphs[mids[k]])
            pos = max(pos, b)
        elif b > pos:
            parts.append(text[pos:b])
            pos = b
    return (begin > 0 and text[begin - 1].isalnum(), " ".join("".join(parts).split()), pos < len(text) and text[pos].isalnum())


def gram_texts(records, grams, want, vocab) -> dict:
    """어구마다 가장 흔한 겉모습을 고른다. {어구 번호: 겉모습}. 앞말에 붙어 쓰이면 앞에, 뒷말이 붙으면 뒤에 '~'를 단다."""
    lens = [len(g) for g in grams]
    held, morphs = vocab.placeholder_ids, vocab.morphs
    seen = collections.defaultdict(collections.Counter)
    for s in sentences(records):
        for k, at in zip(s.grams, s.gram_at):
            if k in want:
                seen[k][surface(s, at, lens[k], held, morphs)] += 1
    out = {}
    for k, forms in seen.items():
        left, body, right = min(forms, key=lambda f: (-forms[f], f[1], f[0], f[2]))
        out[k] = ("~" if left else "") + body + ("~" if right else "")
    return out


def count_pairs(records, pairs_of) -> tuple:
    """낱말 짝을 센다. ({짝: 횟수}, {짝: 그 짝이 나온 글 수})"""
    count, recs = collections.Counter(), collections.Counter()
    for rec in records:
        seen = set()
        for q in rec.questions:
            for s in q.sents:
                pairs = pairs_of(s)
                if pairs:
                    count.update(pairs)
                    seen.update(pairs)
        recs.update(seen)
    return count, recs


# ---------------------------------------------------------------- 통계 만들기

POS_REST = "그 밖"               # 품사 분포에서 낱말 사전의 갈래에 들지 않은 품사를 모으는 줄
COMPANY_WHY = {"few": "회사 몇 곳의 글에만 나온다", "name": "회사 이름에 든 낱말이다", "top": "한 회사의 글에 몰려 있다"}
COMPANY_SHOWN = 40              # 통계에 남기는 "회사 고유의 낱말"의 수(많이 나온 순서)
PAIR_TOP_ALL = 30               # 통계에 남기는 "가장 흔한 짝"의 수


def rate(count, size, per, digits=2):
    """잦기: size 가운데 count 번을 per 당 몇 번으로. 크기가 0 이면 None."""
    return round(per * count / float(size), digits) if size else None


def ordered(pairs, order) -> list:
    """(값, 번호)들을 order 에 적힌 차례로 늘어놓는다. order 에 없는 값은 그 뒤에 이름 차례로 둔다."""
    rank = {name: i for i, name in enumerate(order)}
    return sorted(pairs, key=lambda p: (rank.get(p[0], len(rank)), str(p[0])))


def unique(keys, texts, limit) -> list:
    """겉모습이 같은 어구는 앞의 것 하나만 남기며 limit 개까지 고른다."""
    seen, out = set(), []
    for k in keys:
        text = texts.get(k)
        if text and text not in seen:
            seen.add(text)
            out.append(k)
            if len(out) >= limit:
                break
    return out


class Work:
    """한 번 재는 동안 함께 쓰는 것: 규칙과 문턱, 글, 묶음, 낱말과 어구를 센 것."""

    def __init__(self, rules, records, names, vocab):
        self.rules, self.th = rules, rules["thresholds"]
        self.records, self.names, self.vocab = records, names, vocab
        self.g_all = names.get(ALL, ALL)
        self.sizes = Sizes(records)
        self.sides = dict(names.of(DIM_MARK))        # 전문가 표시의 쪽 → 묶음 번호. 표시가 있는 글이 없으면 비어 있다
        self.slots = dict(names.of(DIM_SLOT))        # 자리 → 묶음 번호
        self.types = ordered(names.of(DIM_TYPE), measure.Q_TYPES)
        self.echo = {}

    # ----- 낱말

    def count_words(self):
        """내용어를 묶음마다 센다. 전체에서 floor_records 번보다 적게 나온 낱말은 어디에도 실리지 않으므로 묶음별로는 세지 않는다."""
        total = collections.Counter()
        for s in sentences(self.records):
            total.update(s.words)
        floor = self.th["floor_records"]
        keep = set(w for w, c in total.items() if c >= floor)
        for s in sentences(self.records):
            s.kept = [w for w in s.words if w in keep]
        self.word_total, self.keep = total, keep
        self.W = tally(self.records, lambda s: s.groups, lambda s: s.kept, watch=self.g_all)

    def sort_words(self):
        """낱말마다 통계에 실어도 되는지 가린다. 실을 낱말(ok), 회사 고유의 낱말(company_words), 뺀 수(dropped)를 남긴다.

        전체에서 글 floor_records 건에 못 미친 낱말은 싣지 않는다. 사람 이름처럼 보이는 고유 명사도 싣지 않는다.
        회사 floor_companies 곳에 못 미친 낱말, 회사 이름에 든 낱말, 한 회사의 글에 몰린 낱말은 "회사 고유의 낱말"로 갈라 낸다.
        몰렸는지는 횟수가 아니라 글 수로 본다(한 글이 같은 낱말을 여러 번 써도 한 번으로 친다).
        """
        th, vocab, words = self.th, self.vocab, self.vocab.words
        W, g = self.W, self.g_all
        nameable = set(w for w in self.keep if words[w][1] in vocab.names and len(words[w][0]) > 1)
        named = collections.Counter()                              # 낱말 → 회사 이름과 겹치는 글 수(낱말이 이름에 들거나 이름이 낱말에 든다)
        for rec in self.records:
            if not rec.names:
                continue
            seen = set()
            for q in rec.questions:
                for s in q.sents:
                    seen.update(s.kept)
            for w in seen & nameable:
                word = words[w][0]
                if any(word in name or name in word for name in rec.names):
                    named[w] += 1
        person = self.rules["person"]
        in_records, in_companies = W.records[g], W.companies[g]
        self.ok, self.company_words, self.dropped = set(), [], collections.Counter()
        for w in sorted(self.keep):
            n = in_records.get(w, 0)
            word, kind = words[w]
            if n < th["floor_records"]:
                self.dropped["rare"] += 1
                continue
            if kind == vocab.proper and person["pattern"] is not None and word not in person["allow"] and person["pattern"].search(word):
                self.dropped["person"] += 1
                continue
            companies, known = in_companies.get(w, 0), W.known.get(w, 0)
            top = W.top.get(w, 0) / float(known) if known else 0.0
            name = named[w] / float(n)
            if companies < th["floor_companies"]:
                why = "few"
            elif kind in vocab.names and name > th["company_name_share"]:
                why = "name"
            elif top > th["company_top_share"]:
                why = "top"
            else:
                self.ok.add(w)
                continue
            self.company_words.append((w, why, companies, top, name))

    def add_sides(self, row, counted, key):
        """줄에 전문가 표시의 두 쪽(좋다고 한 대목, 아쉽다고 한 대목)에서 나온 횟수를 붙인다. 표시가 있는 글이 없으면 붙이지 않는다."""
        good, bad = self.sides.get(SIDES[0]), self.sides.get(SIDES[1])
        if good is not None and bad is not None:
            row["good_count"] = counted.count[good].get(key, 0)
            row["bad_count"] = counted.count[bad].get(key, 0)

    def group_head(self, g, n2) -> dict:
        sizes = self.sizes
        return {"records": sizes.records[g], "sentences": sizes.sentences[g], "morphemes": sizes.morphemes[g],
                "other_morphemes": max(n2, 0), "small": sizes.records[g] < measure.SMALL_N}

    def key_lists(self, g, ref=None, base=None, echo=()) -> dict:
        """묶음 g 가 견주는 쪽보다 유독 많이 쓴 낱말(more)과 유독 적게 쓴 낱말(less).

        견주는 쪽은 다른 묶음 ref 이거나, base 를 주면 base 에서 g 를 뺀 나머지다. 크기는 형태소 수다.
        로그 가능도가 key_min_ll 이상인 낱말만 남기고 차이의 크기(Log Ratio)로 줄 세운다. 많이 쓴 낱말은 이 묶음에서 key_min_count 번,
        글 key_min_records 건 이상 나온 것만, 적게 쓴 낱말은 견주는 쪽만큼 썼다면 key_min_count 번은 나왔을 것만 본다.
        more_common 은 more 에 든 낱말 가운데 견주는 쪽의 key_common_times 배 이상 쓰인 것을 많이 나온 순서로 다시 늘어놓은 것이다
        (차이의 크기로만 줄 세우면 드문 낱말이 앞에 오기 때문이다).
        echo 는 문항 글에 자주 든 낱말이다(줄에 in_question 을 붙인다).
        """
        th, sizes, W, words = self.th, self.sizes, self.W, self.vocab.words
        n1 = sizes.morphemes[g]
        n2 = sizes.morphemes[base] - n1 if base is not None else sizes.morphemes[ref]
        js = self.group_head(g, n2)
        more, less = [], []
        if n1 > 0 and n2 > 0:
            mine, theirs, recs = W.count[g], W.count[base if base is not None else ref], W.records[g]
            for w in self.ok:
                a = mine.get(w, 0)
                b = theirs.get(w, 0) - a if base is not None else theirs.get(w, 0)
                if a + b <= 0:
                    continue
                ll = log_likelihood(a, b, n1, n2)
                if ll < th["key_min_ll"]:
                    continue
                lr = log_ratio(a, b, n1, n2, th["key_zero"])
                if lr > 0 and a >= th["key_min_count"] and recs.get(w, 0) >= th["key_min_records"]:
                    more.append((-lr, -ll, words[w], w, a, b, ll, lr))
                elif lr < 0 and b * n1 / float(n2) >= th["key_min_count"]:
                    less.append((lr, -ll, words[w], w, a, b, ll, lr))
        more.sort()
        less.sort()
        common = sorted((m for m in more if 2.0 ** m[7] >= th["key_common_times"]), key=lambda m: (-m[4], m[2]))
        for name, found in (("more", more), ("more_common", common), ("less", less)):
            rows = []
            for _, _, (word, kind), w, a, b, ll, lr in found[:th["key_top"]]:
                row = {"word": word, "pos": kind, "count": a, "records": W.records[g].get(w, 0),
                       "per_100_sentences": rate(a, sizes.sentences[g], 100), "per_million": rate(a, n1, 1e6, 1),
                       "other_count": b, "other_per_million": rate(b, n2, 1e6, 1),
                       "ll": round(ll, 1), "log_ratio": round(lr, 2), "times": round(2.0 ** lr, 2)}
                if w in echo:
                    row["in_question"] = True
                self.add_sides(row, W, w)
                rows.append(row)
            js[name] = rows
            js[name + "_all"] = len(found)
        return js

    def keywords(self) -> dict:
        """문항 유형, 모범 집합, 모범 집합의 가까움마다의 특징 낱말."""
        names, g_all = self.names, self.g_all
        out = {DIM_TYPE: collections.OrderedDict((t, self.key_lists(g, base=g_all, echo=self.echo.get(t, ()))) for t, g in self.types)}
        yes = measure.MODEL_LABELS[True]
        g_model = names.ids.get((DIM_MODEL, yes))
        out[DIM_MODEL] = {yes: self.key_lists(g_model, base=g_all)} if g_model is not None else {}
        nears = ordered(names.of(DIM_NEAR), measure.NEARS)
        out[DIM_NEAR] = collections.OrderedDict((near, self.key_lists(g, base=g_model)) for near, g in nears if near != measure.NONE_LABEL)
        return out

    def positions(self) -> dict:
        """첫 문장과 마지막 문장이 가운데 문장보다 많이 쓰는 낱말과 적게 쓰는 낱말: 전체, 그리고 글이 slot_min_records 건 이상인 문항 유형."""
        names = self.names
        first, middle, last = SLOTS[0], SLOTS[1], SLOTS[-1]

        def lists(get):
            mid = get(middle)
            return collections.OrderedDict((slot, self.key_lists(get(slot), ref=mid)) for slot in (first, last)
                                           if get(slot) is not None and mid is not None)
        out = {ALL: lists(self.slots.get), DIM_TYPE: collections.OrderedDict()}
        for t, g in self.types:
            if self.sizes.records[g] >= self.th["slot_min_records"]:
                out[DIM_TYPE][t] = lists(lambda slot, t=t: names.ids.get((DIM_TYPE_SLOT, (t, slot))))
        return out

    # ----- 되풀이 어구

    def count_phrases(self, tokens):
        """전체에서 floor_records 번 이상 나온 형태소 줄을 찾아 묶음마다 세고, 실을 수 있는 줄(gram_ok)을 가린다.

        실을 수 있는 줄: 전체에서 글 floor_records 건 이상에 나오고, 절반 넘게 어절 phrase_min_words 개 이상에 걸쳐 쓰이고,
        자리표가 phrase_max_placeholders 개 이하이고, 한 회사의 글에 몰리지 않은 줄(그 줄이 나온 글 가운데 한 회사의 글이
        company_top_share 이하). tokens 는 문항 글의 형태소를 찾는 데 쓴다(문항의 말을 되받은 어구인지 가린다).
        """
        th = self.th
        self.grams = find_grams(self.records, th["floor_records"], th["phrase_min_n"], th["phrase_max_n"])
        self.gram_ids = {gram: k for k, gram in enumerate(self.grams)}
        self.P = P = tally(self.records, lambda s: s.phrase_groups, lambda s: s.grams, watch=self.g_all)
        wide, self.gram_first, self.gram_last = gram_edges(self.records, self.grams, th["phrase_min_words"])
        total, recs, held = P.count[self.g_all], P.records[self.g_all], self.vocab.placeholder_ids
        self.gram_ok = [recs.get(k, 0) >= th["floor_records"] and 2 * wide[k] > total.get(k, 0)
                        and sum(1 for m in gram if m in held) <= th["phrase_max_placeholders"]
                        and P.top.get(k, 0) <= th["company_top_share"] * P.known.get(k, 0) for k, gram in enumerate(self.grams)]
        self.gram_text = {}
        self.gram_echo = self.echoed_grams(tokens)

    def echoed_grams(self, tokens) -> set:
        """문항의 말을 되받은 어구의 번호들: 그 어구가 나온 답변 가운데 phrase_echo_share 이상에서 그 답변의 문항 글에도 같은 어구가 있다."""
        th, rules, vocab, gram_ids = self.th, self.rules, self.vocab, self.gram_ids
        low, high = th["phrase_min_n"], th["phrase_max_n"]
        answered, echoed = collections.Counter(), collections.Counter()
        memo = {}
        for rec in self.records:
            for q in rec.questions:
                mine = set()
                for s in q.sents:
                    mine.update(s.grams)
                if not mine:
                    continue
                answered.update(mine)
                if not q.text:
                    continue
                key = text_key(q.text)
                asked = memo.get(key)
                if asked is None:
                    mids = [vocab.morph_id(t[0], t[1]) for t in glue_latin(unpack(tokens[key]), rules)]
                    asked = memo[key] = set()
                    for i in range(len(mids) - low + 1):
                        for n in range(low, min(high, len(mids) - i) + 1):
                            k = gram_ids.get(tuple(mids[i:i + n]))
                            if k is not None:
                                asked.add(k)
                echoed.update(mine & asked)
        return set(k for k, n in echoed.items() if n >= th["phrase_echo_share"] * answered[k])

    def echoes(self, k) -> bool:
        """문항의 말을 되받은 어구인가. 그 어구가 그렇거나, 그 안에 든 더 짧은 어구가 그러면 그렇다고 본다."""
        if k in self.gram_echo:
            return True
        gram, ids, echo = self.grams[k], self.gram_ids, self.gram_echo
        for n in range(self.th["phrase_min_n"], len(gram)):
            for i in range(len(gram) - n + 1):
                j = ids.get(gram[i:i + n])
                if j is not None and j in echo:
                    return True
        return False

    def phrases_in(self, g):
        """묶음 g 에서 문턱을 넘는 어구의 번호들. 글이 phrase_group_min_records 건보다 적은 묶음은 None(뽑지 않는다).

        문턱은 묶음의 글 수로 고른다(글이 phrase_small_max_records 건 이하면 작은 묶음의 문턱). 긴 어구의 횟수가 그 안에 든
        짧은 어구 횟수의 phrase_subsume 이상이면 짧은 어구는 뺀다.
        """
        th, P, sizes = self.th, self.P, self.sizes
        n = sizes.records[g]
        if n < th["phrase_group_min_records"]:
            return None
        tier = "phrase_small_" if n <= th["phrase_small_max_records"] else "phrase_"
        need = th[tier + "per_million"] * sizes.morphemes[g] / 1e6
        min_records, min_companies = th[tier + "records"], th[tier + "companies"]
        cnt, recs, comps, ok = P.count[g], P.records[g], P.companies[g], self.gram_ok
        found = [k for k, c in cnt.items() if c >= need and ok[k] and recs.get(k, 0) >= min_records and comps.get(k, 0) >= min_companies]
        inside, gone = set(found), set()
        for k in found:
            gram = self.grams[k]
            if len(gram) > th["phrase_min_n"]:
                for part in (gram[:-1], gram[1:]):
                    j = self.gram_ids.get(part)
                    if j is not None and j in inside and cnt[k] >= th["phrase_subsume"] * cnt[j]:
                        gone.add(j)
        return sorted((k for k in found if k not in gone), key=lambda k: (-cnt[k], self.grams[k]))

    def phrase_row(self, g, k) -> dict:
        P, sizes = self.P, self.sizes
        c, whole = P.count[g][k], P.count[self.g_all][k]
        row = {"text": self.gram_text.get(k), "morphs": " ".join(self.vocab.morphs[m] for m in self.grams[k]), "n": len(self.grams[k]),
               "count": c, "records": P.records[g].get(k, 0), "companies": P.companies[g].get(k, 0),
               "per_million": rate(c, sizes.morphemes[g], 1e6, 1), "per_100_sentences": rate(c, sizes.sentences[g], 100),
               "at_start_pct": rate(self.gram_first[k], whole, 100, 1), "at_end_pct": rate(self.gram_last[k], whole, 100, 1)}
        if self.echoes(k):
            row["in_question"] = True
        self.add_sides(row, P, k)
        return row

    def phrase_lists(self, g, found, ref=None, base=None) -> dict:
        """묶음 g 의 어구 목록. top 많이 나온 순서, open 문장을 여는 어구, close 문장을 끝맺는 어구, more 견주는 쪽보다 유독 많은 어구
        (차이가 큰 순서), more_common 그 가운데 견주는 쪽의 key_common_times 배 이상인 것을 많이 나온 순서로.

        found 는 phrases_in 이 고른 번호들(많이 나온 순서)이다. 겉모습이 같은 어구는 앞의 것만 싣는다.
        문장을 여는(끝맺는) 어구는 전체에서 그 어구의 phrase_edge_share 이상이 문장 맨 앞에서 시작한(맨 끝에서 끝난) 것이다.
        """
        th, P, sizes, texts = self.th, self.P, self.sizes, self.gram_text
        n1 = sizes.morphemes[g]
        n2 = sizes.morphemes[base] - n1 if base is not None else sizes.morphemes[ref] if ref is not None else 0
        js = self.group_head(g, n2)
        if found is None:
            js.update(measured=False, all=0, top=[], open=[], close=[], more=[], more_all=0, more_common=[], more_common_all=0)
            return js
        whole, edge = P.count[self.g_all], th["phrase_edge_share"]
        js.update(measured=True, all=len(found),
                  top=[self.phrase_row(g, k) for k in unique(found, texts, th["phrase_top"])],
                  open=[self.phrase_row(g, k) for k in unique((k for k in found if self.gram_first[k] >= edge * whole[k]), texts, th["phrase_key_top"])],
                  close=[self.phrase_row(g, k) for k in unique((k for k in found if self.gram_last[k] >= edge * whole[k]), texts, th["phrase_key_top"])])
        more = []
        if n1 > 0 and n2 > 0:
            mine, theirs = P.count[g], P.count[base if base is not None else ref]
            for k in found:
                a = mine[k]
                b = theirs.get(k, 0) - a if base is not None else theirs.get(k, 0)
                ll = log_likelihood(a, b, n1, n2)
                lr = log_ratio(a, b, n1, n2, th["key_zero"])
                if ll >= th["key_min_ll"] and lr > 0:
                    more.append((-lr, -ll, self.grams[k], k, b, ll, lr))
            more.sort()
        stats = {k: (b, ll, lr) for _, _, _, k, b, ll, lr in more}
        common = sorted((m[3] for m in more if 2.0 ** m[6] >= th["key_common_times"]), key=lambda k: (-P.count[g][k], self.grams[k]))
        for name, keys in (("more", [m[3] for m in more]), ("more_common", common)):
            rows = []
            for k in unique(keys, texts, th["phrase_key_top"]):
                b, ll, lr = stats[k]
                row = self.phrase_row(g, k)
                row.update(other_count=b, other_per_million=rate(b, n2, 1e6, 1), ll=round(ll, 1), log_ratio=round(lr, 2), times=round(2.0 ** lr, 2))
                rows.append(row)
            js[name] = rows
            js[name + "_all"] = len(keys)
        return js

    def phrases(self) -> tuple:
        """되풀이 어구: 전체, 자리, 문항 유형. 전문가 표시의 두 쪽에서 유독 많은 어구도 함께 만들어 (어구 통계, 두 쪽의 목록)을 돌려준다."""
        g_all, middle = self.g_all, self.slots.get(SLOTS[1])
        good, bad = self.sides.get(SIDES[0]), self.sides.get(SIDES[1])
        groups = [g_all] + list(self.slots.values()) + [g for _, g in self.types] + [g for g in (good, bad) if g is not None]
        found = {g: self.phrases_in(g) for g in groups}
        want = set(k for ks in found.values() if ks for k in ks)
        self.gram_text = gram_texts(self.records, self.grams, want, self.vocab)
        out = {ALL: self.phrase_lists(g_all, found[g_all]), DIM_SLOT: collections.OrderedDict(), DIM_TYPE: collections.OrderedDict()}
        for slot in SLOTS:
            g = self.slots.get(slot)
            if g is not None:
                out[DIM_SLOT][slot] = self.phrase_lists(g, found[g], ref=None if g == middle else middle)
        for t, g in self.types:
            out[DIM_TYPE][t] = self.phrase_lists(g, found[g], base=g_all)
        sides = collections.OrderedDict()
        if good is not None and bad is not None:
            sides[SIDES[0]] = self.phrase_lists(good, found[good], ref=bad)
            sides[SIDES[1]] = self.phrase_lists(bad, found[bad], ref=good)
        return out, sides

    # ----- 낱말 짝

    def pairs(self) -> dict:
        """낱말 짝: 자주 쓰는 명사마다 그 명사를 목적어로 받는 동사(object)와 그 명사를 꾸미는 말(modifier).

        점수는 logDice 이고 두 낱말이 그 관계에 나온 횟수로 낸다. 같이 pair_min_count 번, 글 pair_min_records 건 이상 나온 짝만 싣는다.
        짝의 두 낱말은 모두 통계에 실을 수 있는 낱말(sort_words 의 ok)이어야 한다.
        명사는 전체에서 많이 나온 순서로 pair_nouns 개를 고르되, 실을 짝이 두 관계를 더해 pair_top 개에 못 미치는 명사는 건너뛴다.
        명사마다 top 은 점수가 높은 순서, common 은 그 가운데 글 pair_shown_records 건 이상에 나온 짝이다(참고서가 싣는 것).
        """
        th, vocab, words = self.th, self.vocab, self.vocab.words
        out = {"relations": collections.OrderedDict(), "top": collections.OrderedDict(), "nouns": []}
        found = collections.OrderedDict()            # 관계 → (명사가 그 관계에 나온 횟수, {명사: 실을 짝들})
        # (이름, 문장에서 짝을 꺼내는 법, 짝 안에서 명사의 자리)
        for name, pairs_of, at in (("object", lambda s: s.obj, 0), ("modifier", lambda s: s.mod, 1)):
            count, recs = count_pairs(self.records, pairs_of)
            noun_n, other_n = collections.Counter(), collections.Counter()
            for pair, c in count.items():
                noun_n[pair[at]] += c
                other_n[pair[1 - at]] += c
            by_noun = collections.defaultdict(list)
            for pair, c in count.items():
                noun, other = pair[at], pair[1 - at]
                if c >= th["pair_min_count"] and recs[pair] >= th["pair_min_records"] and noun in self.ok and other in self.ok:
                    score = log_dice(c, noun_n[noun], other_n[other])
                    by_noun[noun].append((-score, -c, words[other], c, recs[pair], score))
            found[name] = (noun_n, by_noun)
            flat = sorted((-c, words[noun], other, r, score) for noun, rows in by_noun.items() for _, _, other, c, r, score in rows)
            out["top"][name] = [{"noun": noun[0], "word": other[0], "pos": other[1], "count": -neg, "records": r, "log_dice": round(score, 2)}
                                for neg, noun, other, r, score in flat[:PAIR_TOP_ALL]]
            out["relations"][name] = {"pairs": sum(count.values()), "kinds": len(count), "kept": sum(len(v) for v in by_noun.values())}

        def rows_of(rows) -> list:
            return [{"word": word, "pos": kind, "count": c, "records": r, "log_dice": round(score, 2)}
                    for _, _, (word, kind), c, r, score in rows[:th["pair_top"]]]
        for w in sorted((w for w in self.ok if words[w][1] == vocab.noun), key=lambda w: (-self.word_total[w], words[w])):
            if sum(len(by_noun.get(w, ())) for _, by_noun in found.values()) < th["pair_top"]:
                continue
            entry = collections.OrderedDict(noun=words[w][0], count=self.word_total[w])
            for name, (noun_n, by_noun) in found.items():
                rows = sorted(by_noun.get(w, []))
                shown = [r for r in rows if r[4] >= th["pair_shown_records"]]
                entry[name] = {"count": noun_n.get(w, 0), "all": len(rows), "top": rows_of(rows), "common_all": len(shown), "common": rows_of(shown)}
            out["nouns"].append(entry)
            if len(out["nouns"]) >= th["pair_nouns"]:
                break
        return out

    # ----- 품사와 문장

    def profile(self) -> dict:
        """묶음(전체, 모범 집합, 가까움, 문항 유형)마다 품사 분포, 문장마다의 형태소 · 연결 어미 · 꾸미는 말끝의 수, 낱말의 다양함."""
        window = self.th["mattr_window"]
        tags = collections.defaultdict(collections.Counter)
        per = [collections.defaultdict(measure.Dist) for _ in range(3)]
        variety, short = collections.defaultdict(measure.Dist), collections.Counter()
        for rec in self.records:
            for q in rec.questions:
                value = mattr([w for s in q.sents for w in s.words], window)
                for g in q.groups:
                    tags[g].update(q.tags)
                    if value is None:
                        short[g] += 1
                    else:
                        variety[g].add(value * 1000)
                    morphemes, connect, modifier = per[0][g], per[1][g], per[2][g]
                    for s in q.sents:
                        morphemes.add(s.morphemes)
                        connect.add(s.connect)
                        modifier.add(s.modifier)
        pos_groups = self.rules["pos_groups"]

        def one(g) -> dict:
            total = sum(tags[g].values())
            pos = collections.OrderedDict((name, sum(tags[g].get(t, 0) for t in members)) for name, _, members in pos_groups)
            pos[POS_REST] = total - sum(pos.values())
            v = variety[g].summary()
            return {"records": self.sizes.records[g], "questions": self.sizes.questions[g], "sentences": self.sizes.sentences[g],
                    "morphemes": total, "small": self.sizes.records[g] < measure.SMALL_N,
                    "pos_pct": collections.OrderedDict((name, rate(c, total, 100, 1)) for name, c in pos.items()),
                    "per_sentence": {"morphemes": per[0][g].summary(), "connective": per[1][g].summary(), "modifier": per[2][g].summary()},
                    "variety": {"window": window, "answers": v["n"], "short_answers": short[g],
                                "avg": None if v["avg"] is None else round(v["avg"] / 1000.0, 3),
                                "p25": None if v["p25"] is None else v["p25"] / 1000.0, "p50": None if v["p50"] is None else v["p50"] / 1000.0,
                                "p75": None if v["p75"] is None else v["p75"] / 1000.0}}
        names = self.names
        out = collections.OrderedDict()
        out[ALL] = {ALL: one(self.g_all)}
        out[DIM_MODEL] = collections.OrderedDict((k, one(g)) for k, g in ordered(names.of(DIM_MODEL), list(measure.MODEL_LABELS.values())))
        out[DIM_NEAR] = collections.OrderedDict((k, one(g)) for k, g in ordered(names.of(DIM_NEAR), measure.NEARS))
        out[DIM_TYPE] = collections.OrderedDict((k, one(g)) for k, g in self.types)
        return out

    # ----- 묶음의 크기

    def size_tables(self) -> dict:
        names, sizes = self.names, self.sizes
        out = collections.OrderedDict()
        out[ALL] = {ALL: sizes.of(self.g_all)}
        out[DIM_MODEL] = collections.OrderedDict((k, sizes.of(g)) for k, g in ordered(names.of(DIM_MODEL), list(measure.MODEL_LABELS.values())))
        out[DIM_NEAR] = collections.OrderedDict((k, sizes.of(g)) for k, g in ordered(names.of(DIM_NEAR), measure.NEARS))
        out[DIM_TYPE] = collections.OrderedDict((k, sizes.of(g)) for k, g in self.types)
        out[DIM_SLOT] = collections.OrderedDict((k, sizes.of(g, questions=False)) for k, g in ordered(names.of(DIM_SLOT), SLOTS))
        out[DIM_TYPE_SLOT] = collections.OrderedDict()
        for t, _ in self.types:
            out[DIM_TYPE_SLOT][t] = collections.OrderedDict(
                (slot, sizes.of(names.ids[(DIM_TYPE_SLOT, (t, slot))], questions=False)) for slot in SLOTS if (DIM_TYPE_SLOT, (t, slot)) in names.ids)
        out[DIM_MARK] = collections.OrderedDict((k, sizes.of(g, questions=False)) for k, g in ordered(names.of(DIM_MARK), SIDES))
        return out

    def company_table(self) -> dict:
        """회사 고유의 낱말: 특징 낱말에서 빼고 따로 센 낱말(회사 이름, 한 회사의 글에 몰린 낱말, 회사 몇 곳의 글에만 나온 낱말)."""
        words, total, recs = self.vocab.words, self.word_total, self.W.records[self.g_all]
        rows = sorted(self.company_words, key=lambda r: (-total[r[0]], words[r[0]]))
        why = collections.Counter(r[1] for r in rows)
        return {"all": len(rows), "why": collections.OrderedDict((COMPANY_WHY[k], why[k]) for k in COMPANY_WHY),
                "top": [{"word": words[w][0], "pos": words[w][1], "count": total[w], "records": recs.get(w, 0), "companies": n,
                         "top_company_pct": round(100.0 * top, 1), "name_pct": round(100.0 * name, 1), "why": COMPANY_WHY[reason]}
                        for w, reason, n, top, name in rows[:COMPANY_SHOWN]]}


def question_echo(records, tokens, vocab, share) -> dict:
    """문항 유형마다 문항 글에 자주 든 낱말을 찾는다(답변이 문항의 말을 되받아 쓴 것인지 표시하는 데 쓴다). {유형: 낱말 번호의 모음}

    그 유형의 문항 글 가운데 share 이상에 든 낱말이다.
    """
    rules = vocab.rules
    seen, n = collections.defaultdict(collections.Counter), collections.Counter()
    memo = {}
    for rec in records:
        for q in rec.questions:
            if not q.text:
                continue
            key = text_key(q.text)
            found = memo.get(key)
            if found is None:
                units = units_of(glue_latin(unpack(tokens[key]), rules), rules)
                found = memo[key] = set(i for i in (vocab.word_id(u) for u in units) if i >= 0)
            for t in q.types:
                n[t] += 1
                seen[t].update(found)
    return {t: set(w for w, c in seen[t].items() if c >= share * n[t]) for t in seen}


def check_stats(stats, work):
    """글 · 답변 · 문장의 수가 계측기의 통계(통계.json)와 같은지 견준다. 통계가 없으면 None."""
    groups = (stats or {}).get("groups") or {}
    total = (groups.get(ALL) or {}).get(ALL)
    if not total:
        return None
    sizes, g = work.sizes, work.g_all
    mine = collections.OrderedDict(records=sizes.records[g], questions=sizes.questions[g], sentences=sizes.sentences[g])
    theirs = collections.OrderedDict(records=total.get("records"), questions=total.get("questions"),
                                     sentences=(total.get("polish") or {}).get("sentences"))
    for slot in SLOTS:
        frame = (total.get("frames") or {}).get(slot)
        if frame is not None:
            mine[slot] = sizes.sentences[work.slots[slot]] if slot in work.slots else 0
            theirs[slot] = frame.get("sentences")
    for side, js in (((stats.get("marks") or {}).get("sides")) or {}).items():
        mine[side] = sizes.sentences[work.sides[side]] if side in work.sides else 0
        theirs[side] = js.get("sentences")
    return {"ok": mine == theirs, "words": mine, "stats": theirs}


# ---------------------------------------------------------------- 실행

def read_stats(src):
    """계측기의 통계(통계.json)를 읽는다. 없거나 깨졌으면 None."""
    try:
        with open(pathlib.Path(src) / STATS_NAME, encoding="utf-8") as f:
            stats = json.load(f)
    except (OSError, ValueError):
        return None
    return stats if isinstance(stats, dict) else None


def run(src=SRC, out=None, norm=None, analyzer=None, rules=None, lex=None, cache=True, find=True, quiet=True) -> dict:
    """낱말 통계를 만들어 out/낱말.json 에 쓴다. 건수와 걸린 시간이 든 meta 를 돌려준다.

    src       문장.jsonl, 문항.jsonl(과 통계.json)이 있는 폴더
    out       낱말.json 과 형태소 캐시를 쓸 폴더. 주지 않으면 src
    norm      정리본 폴더. 같은 글과 나누기가 불확실한 글을 계측기와 같게 가려 뺀다. 주지 않으면 빼지 않는다
    analyzer  형태소 분석기(identity 와 analyze 가 있는 것). 주지 않으면 Kiwi 를 찾는다(find 가 False 면 찾지 않는다)
    rules     낱말 사전을 푼 것(lexicon 의 word_rules). 주지 않으면 사전에서 읽는다
    cache     형태소 캐시를 쓰는가. 파일 자리를 줄 수도 있다
    형태소 분석기가 없고 캐시에 없는 문장이 있으면 아무것도 쓰지 않고 {"skipped": 까닭, "missing": 가르지 못한 문장 수}를 돌려준다.
    """
    t0 = time.time()
    src = pathlib.Path(src)
    out = pathlib.Path(out) if out else src
    if not (src / "문장.jsonl").is_file() or not (src / "문항.jsonl").is_file():
        raise WordsError(NO_DATA)
    lex = lex or measure.LEX
    rules = rules or lex.word_rules()
    th = rules["thresholds"]

    def say(text):
        if not quiet:
            print("  %s (%.0f초)" % (text, time.time() - t0), flush=True)

    stats = read_stats(src)
    stats_meta = (stats or {}).get("meta") or {}
    with_low, with_dup = bool(stats_meta.get("with_low")), bool(stats_meta.get("with_dup"))
    scoped = bool(norm) and bool(sorted(pathlib.Path(norm).glob("*.jsonl")))
    skip = stat_scope(norm, with_low, with_dup) if scoped else {}
    records, names = read_corpus(src, skip, lex)
    if not records:
        raise WordsError(NO_DATA)
    say("읽음: 글 %d건" % len(records))

    why = None
    if analyzer is None and find:
        analyzer, why = load_analyzer(rules)
    cache_path = None if not cache else out / CACHE_NAME if cache is True else pathlib.Path(cache)
    identity, entries = read_cache(cache_path) if cache_path else (None, {})
    mine = analyzer.identity() if analyzer is not None else None
    usable = identity == mine if mine is not None else same_analyzer(identity, rules["analyzer"])
    if not usable:
        identity, entries = None, {}                # 다른 분석기로 만든 캐시는 쓰지 않는다
    had = len(entries)
    texts = [s.text for s in sentences(records)] + [q.text for rec in records for q in rec.questions if q.text]
    t1 = time.time()
    tokens, new = tokenize(texts, analyzer, entries)
    if tokens is None:
        return {"skipped": why or "형태소 분석기를 주지 않았다", "missing": new}
    seconds_analyze = time.time() - t1
    identity = mine if mine is not None else identity
    say("형태소: 문장과 문항 글 %d개(새로 가른 것 %d개)" % (len(tokens), new))

    vocab = Vocab(rules)
    for s in sentences(records):
        derive(s, tokens[text_key(s.text)], vocab)
    work = Work(rules, records, names, vocab)
    work.echo = question_echo(records, tokens, vocab, th["echo_share"])
    say("낱말로 묶음: 형태소 %d개, 내용어 %d개" % (work.sizes.morphemes[work.g_all], work.sizes.words[work.g_all]))
    work.count_words()
    work.sort_words()
    say("낱말을 셈: 실을 수 있는 낱말 %d가지" % len(work.ok))
    work.count_phrases(tokens)
    phrases, side_phrases = work.phrases()
    say("어구를 셈: 실을 수 있는 어구 %d가지" % sum(work.gram_ok))

    good, bad = work.sides.get(SIDES[0]), work.sides.get(SIDES[1])
    marks = collections.OrderedDict(records=sum(1 for rec in records if rec.marked), words=collections.OrderedDict(), phrases=side_phrases)
    if good is not None and bad is not None:
        marks["words"][SIDES[0]] = work.key_lists(good, ref=bad)
        marks["words"][SIDES[1]] = work.key_lists(bad, ref=good)
    g, sizes = work.g_all, work.sizes
    body = collections.OrderedDict(
        sizes=work.size_tables(), keywords=work.keywords(), positions=work.positions(), phrases=phrases, pairs=work.pairs(),
        marks=marks, profile=work.profile(), company_words=work.company_table())
    words_made_at = stats_meta.get("made_at") or stamp.deterministic_made_at(
        [src / "문장.jsonl", src / "문항.jsonl", lex.path("낱말")]
    )
    meta = collections.OrderedDict(
        made_at=words_made_at, version=VERSION,
        stats_made_at=stats_meta.get("made_at"), analyzer=identity, lexicon=lex.versions(),
        thresholds=collections.OrderedDict(th), with_low=with_low, with_dup=with_dup,
        scope={"by_norm": scoped, "skipped_dup": sum(1 for v in skip.values() if v == "dup"), "skipped_low": sum(1 for v in skip.values() if v == "low")},
        records=sizes.records[g], questions=sizes.questions[g], sentences=sizes.sentences[g],
        morphemes=sizes.morphemes[g], words=sizes.words[g],
        vocabulary={"morphemes": len(vocab.morphs), "words": len(vocab.words), "words_counted": len(work.keep), "words_listed": len(work.ok),
                    "phrases_counted": len(work.grams), "phrases_listed": sum(work.gram_ok)},
        dropped={"rare": work.dropped["rare"], "person": work.dropped["person"], "company": len(work.company_words)},
        check=check_stats(stats, work))
    out.mkdir(parents=True, exist_ok=True)
    js = collections.OrderedDict(meta=meta)
    js.update(body)
    tmp = out / (OUT_NAME + ".tmp")
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(js, f, ensure_ascii=False, indent=1)
        f.write("\n")
    os.replace(tmp, out / OUT_NAME)
    if cache_path is not None and (new or not usable or had != len(tokens) - new):
        write_cache(cache_path, identity, entries, list(tokens))       # 지금 쓰는 문장만 남긴다
    # 실행 시간과 캐시 적중 수는 파일 바이트를 흔들지 않게 저장한 뒤에 반환값에만 넣는다
    meta["cache"] = {"used": cache_path is not None, "from_cache": len(tokens) - new, "new": new}
    meta["seconds"] = {"analyze": round(seconds_analyze, 1), "total": round(time.time() - t0, 1)}
    return dict(meta)


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="낱말 계측기: 합격 글을 낱말 단위로 재서 분석/낱말.json 을 다시 쓴다(형태소 분석기 Kiwi)")
    ap.add_argument("--src", default=None, help="문장.jsonl 과 문항.jsonl 이 있는 폴더. 기본은 분석")
    ap.add_argument("--out", default=None, help="낱말.json 과 형태소 캐시를 쓸 폴더. 기본은 --src 와 같은 폴더")
    ap.add_argument("--norm", default=None,
                    help="정리본(*.jsonl)이 있는 폴더. 같은 글과 나누기가 불확실한 글을 가려 빼는 데 쓴다. 기본은 모범/정리(--src 를 바꾸면 따로 주어야 한다)")
    ap.add_argument("--no-cache", action="store_true", help="형태소 캐시를 읽지도 쓰지도 않는다")
    ap.add_argument("--quiet", action="store_true", help="진행 상황을 찍지 않는다")
    a = ap.parse_args(argv)
    src = pathlib.Path(a.src) if a.src else SRC
    norm = a.norm if a.norm else (NORM if a.src is None else None)
    try:
        meta = run(src, a.out, norm, cache=not a.no_cache, quiet=a.quiet)
    except (WordsError, lexicon.LexiconError) as e:
        print("멈춤: %s" % e)
        return 1
    if meta.get("skipped"):
        print("%s (%s. 가르지 못한 문장 %d개)" % (SKIP_NOTE, meta["skipped"], meta.get("missing") or 0))
        return 0
    if a.quiet:
        return 0
    an, voc, drop = meta["analyzer"] or {}, meta["vocabulary"], meta["dropped"]
    print("읽음: 글 %d건, 답변 %d개, 문장 %d개 (뺀 글: 같은 글 %d, 나누기 불확실 %d%s)"
          % (meta["records"], meta["questions"], meta["sentences"], meta["scope"]["skipped_dup"], meta["scope"]["skipped_low"],
             "" if meta["scope"]["by_norm"] else ". 정리본을 주지 않아 빼지 못했다"))
    print("형태소: %d개, 내용어 %d개. 분석기 %s %s(모델 %s). 새로 가른 글 %d개, 캐시에서 %d개"
          % (meta["morphemes"], meta["words"], an.get("package"), an.get("version"), an.get("model"), meta["cache"]["new"], meta["cache"]["from_cache"]))
    print("낱말: 전체에서 %d번 이상 나온 %d가지 가운데 실을 수 있는 것 %d가지 (뺀 것: 글 수가 모자람 %d, 회사 고유의 낱말 %d, 사람 이름처럼 보임 %d)"
          % (meta["thresholds"]["floor_records"], voc["words_counted"], voc["words_listed"], drop["rare"], drop["company"], drop["person"]))
    print("어구: 전체에서 %d번 이상 나온 형태소 줄 %d가지 가운데 실을 수 있는 것 %d가지" % (meta["thresholds"]["floor_records"], voc["phrases_counted"], voc["phrases_listed"]))
    check = meta["check"]
    if check is None:
        print("계측기의 통계(%s)가 없어 글 · 답변 · 문장 수를 견주지 못했다" % STATS_NAME)
    elif check["ok"]:
        print("계측기의 통계와 글 · 답변 · 문장 수가 같다")
    else:
        print("주의: 계측기의 통계와 수가 다르다. 낱말 %s / 통계 %s" % (json.dumps(check["words"], ensure_ascii=False), json.dumps(check["stats"], ensure_ascii=False)))
    print("씀: %s (%.1f초. 그 가운데 형태소 가르기 %.1f초)" % (pathlib.Path(a.out) / OUT_NAME if a.out else src / OUT_NAME, meta["seconds"]["total"], meta["seconds"]["analyze"]))
    return 0


if __name__ == "__main__":
    sys.exit(main())
