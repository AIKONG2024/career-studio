"""받은 초안의 문장 다듬기: 교열 한 번(AI) · 표기 맞추기(이 컴퓨터) · 말투 눈금.

교열은 새로 쓴 글과 분량을 넘긴 글에만 한다. 새로 쓴 글은 고른 경험의 기록과도 맞춰 보게 한다. 사실이나 뜻이 달라진 문장은 앞 글로 되돌리고, 실패하면 받은 글을 그대로 쓴다.
교열은 첫 부탁과 따로 부르므로 사용자가 대화에서 바로잡거나 빼 달라고 한 말을 다시 알려 준다(_basis).
"""
import copy
import difflib
import random
import re
import types

import ai as v3_ai
import dialogue
from ai_run import boundary, call, retry_guard
import ai_text
import charcount
import cover_prompt
import cover_request
import fact_guard
import posting_ban
import prose
import prose_gauge
import prose_guide
import prose_polish
import reference_check
import reference_style


_QUOTES = "\"'“”‘’"
_BRACKETED = re.compile(r"(?:\[[^\[\]\n]{1,60}\]|【[^】\n]{1,60}】|<[^<>\n]{1,60}>|〈[^〉\n]{1,60}〉|《[^》\n]{1,60}》|「[^」\n]{1,60}」|『[^』\n]{1,60}』)(?!\S)")
_QUOTED_LINE = re.compile(r'(?:(?:"[^"\n]+")|(?:“[^”\n]+”)|(?:\'[^\'\n]+\')|(?:‘[^’\n]+’))')
_NUMBERED_LINE = re.compile(r"\d{1,3}(?:[.)]|번)?(?:\s+\S.{0,44})?")
_SENTENCE_END = re.compile(r"[.?!]$|(?:니다|[았었했였]다|한다|이다|해요)$")


# ── 사용자가 대화에서 한 말 ──
_CUT = re.compile(r"(?<=[.?!])\s+|\n+")
_LEAVE_OUT = re.compile(r"(?:(?:빼|지워|(?:제외|삭제)해)(?= ?(?:줘|주세|주시|주면|달라))|빼(?=자|세요|$|[.!])|(?:빼고|제외하고)(?=[^.?!]{0,30}(?:주세요|줘|달라|부탁|돼요))"
                        r"|(?:쓰|넣|적|밝히|언급하|말하)지 ?(?:마|말|않았으면)|(?:쓰고|넣고|적고|밝히고|말하고) ?싶지 ?않)")  # '3개를 빼고 보냈어요' 같은 이야기는 부탁이 아니다
_AFTER_IT = re.compile(_LEAVE_OUT.pattern + r"[가-힣]*(?: ?(?:줘|주세|주시|주면|달라)[가-힣]*)?[ ,.!]*")
_ASKED = re.compile(r"남겨|남기|살려|그대로|유지|꼭|반드시|바꾸지|건드리지|고치지|강조|말투|만 ?(?:고쳐|다듬|바꿔)")
_MISSAID = r"(?:이?라고 ?(?:말|이야기|얘기)?(?:했|적었|썼|알았|생각했)|(?:으?로) ?(?:말했|적었|알았))(?:는데|지만)|인 ?줄"
_SLIP = r"정정|바로잡|잘못 ?(?:말|적|썼|알)|착각|헷갈|다시 ?(?:보니|생각해|세어 ?보니|세 ?보니)"
_PUT_RIGHT = re.compile(r"아니(?:라|고|에요|예요|었|야|요)|말고|%s|%s" % (_SLIP, _MISSAID))
_SLIP = re.compile(_SLIP)
_DENIED = re.compile(r"(?:이|가|은|는)? ?(?:아니|말고)|" + _MISSAID)
_GAUGE_LINE = re.compile(r"이 글은 [^\n]{0,20}(?:합격 글|어림한 보통)|방금 받은 초안에서 아래 점만")  # 말투 눈금의 단추가 대신 적은 말. 지원자의 이야기가 아니다
_KEEP = "하지 못한 일, 모르는 것, 하려던 일, 남과 함께 한 일, 쉬거나 그만둔 일은 더 세게 고치거나 빼지 않는다"
_OUTSIDE = "<기록>의 회사, 직무, 뽑는 까닭, 갖출 것, 내 경험과 닿는 점, 채용 공고는 회사 자료다. 지원자가 겪거나 느낀 일의 근거로 쓰지 않는다"


class Cancelled(Exception):
    """사용자가 멈췄다."""


def polish(job, reply, ctx, draft: dict) -> None:
    """초안 카드의 글을 다듬어 그 자리에서 바꾼다. 멈추면 Cancelled."""
    before = (draft.get("text") or "").strip()
    text, reverted = before, []
    basis = _basis(job, ctx)
    # 고른 한 편에서 온 호흡은 일반 교열이나 전체 말투 평균으로 다시 바꾸지 않는다.
    # 상한을 넘기면 같은 사실 보존 검사를 거쳐 줄이고, 기존 숫자·근거 점검은 계속한다.
    selected = bool(getattr(ctx, "reference_flow", ""))
    if (ctx.fresh and not selected) or _over(ctx, text):
        text, reverted = _proofread(job, reply, ctx, text, basis)
    text = tidy(ctx, text)
    if ctx.fresh and not selected and not getattr(job, "polish_failed", False):
        text = _mend(job, reply, ctx, text)
    if _over(ctx, text) and not getattr(job, "polish_failed", False):  # 한 번으로 다 덜지 못했거나 다듬다가 넘긴 때만 한 번 더
        shorter, more = _proofread(job, reply, ctx, text, basis)
        shorter = tidy(ctx, shorter)
        if charcount.count(shorter, ctx.count_rule) < charcount.count(text, ctx.count_rule):
            text, reverted = shorter, reverted + more
        plain = tidy(ctx, before)
        if _over(ctx, text) and not _over(ctx, plain):  # 그래도 넘으면 안 넘던 처음 글이 낫다
            text, reverted = plain, []
    draft["text"] = text
    notes = [draft.get("note")]
    if getattr(job, "polish_delayed_for_numbers", False):
        notes.append("공개 범위나 확인이 필요한 수치가 있어 추가 교열을 건너뛰었어요. 받기 전에 그 부분을 확인해 주세요.")
    elif notice := getattr(job, "polish_block_message", None):
        notes.append("추가 교열을 건너뛰고 마지막으로 확인한 초안을 남겼어요. " + notice)
    elif getattr(job, "polish_failed", False):
        notes.append("추가 교열이 끝나지 않아 마지막으로 확인한 초안을 남겼어요.")
    facts, meant = ([r for r in dict.fromkeys(reverted) if (r in basis.meant) == m] for m in (False, True))
    if facts:
        notes.append(fact_guard.notice(facts))
    if meant:
        notes.append("다듬다가 뜻이 달라진 문장(%s)은 처음 글 그대로 두었어요" % ", ".join(meant[:3]))
    if not ctx.fresh and ctx.base:  # 부탁한 고침이라 막지 않고 알리기만 한다
        moved = prose_polish.changed(ctx.base, text, basis.own, near=False)
        if moved:
            notes.append("지금 글과 뜻이 달라졌을 수 있어요(%s). 받기 전에 확인해 주세요" % ", ".join(moved[:3]))
    notes.append(_left_over(basis, text))
    if _over(ctx, text):
        notes.append("내가 쓴 문장은 그대로 두어 아직 글자 수를 넘어요" if ctx.saved and not ctx.waiting and not ctx.fresh else "아직 글자 수를 넘어요")
    notes.append(posting_ban.notice(posting_ban.shown(text, _banned(ctx))))
    if any(notes[1:]):
        draft["note"] = " · ".join(n for n in notes if n)


def _sayings(ctx) -> list:
    """사용자가 대화에서 한 말을 문장마다, 말한 차례로."""
    said = [m.get("text") or "" for m in ctx.history if m.get("role") == "user"] + [ctx.message or ""]
    return [s.strip() for text in said for s in _CUT.split(text) if s.strip() and not _GAUGE_LINE.search(s)]


def _counts(text: str) -> list:
    """[(자리, 열쇠, 보일 글자)]. 글에 나온 차례. '12명' 안의 '2명' 은 그 자리로 보지 않는다."""
    spots = [(re.search(r"(?<![\d.,])" + re.escape(shown), text), key, shown) for key, shown in fact_guard.numbers(text)[0].items()]
    bare = lambda key, shown: re.match(r"[\d.,]+ ?%s|" % re.escape(str(key[1])), shown).group() or shown  # '3명이요' 는 '3명' 으로 보인다
    return sorted(((m.start(), key, bare(key, shown)) for m, key, shown in spots if m), key=lambda x: x[0])


def _settled(sayings: list) -> tuple:
    """(바로잡은 숫자 {옛 열쇠: (옛 글자, 새 열쇠, 새 글자)}, 빼 달라고 한 숫자 {열쇠: 글자}). 나중에 한 말이 앞선다."""
    stale, dropped, last, slipped = {}, {}, {}, False
    for said in sayings:
        found, out = _counts(said), _LEAVE_OUT.search(said)
        if out:  # '30%는 빼고 4건만 적어 주세요': 앞의 것만 뺀다
            dropped.update({key: shown for at, key, shown in found if at < out.start()})
            found = [f for f in found if f[0] > out.start()]
        denied = [f for f in found if _DENIED.match(said[f[0] + len(f[2]):])] if _PUT_RIGHT.search(said) else []
        told = [f for f in found if f not in denied]
        for _, key, shown in told:
            stale.pop(key, None)
            dropped.pop(key, None)
        slipped = slipped or bool(_SLIP.search(said))  # '잘못 말했어요. 2명이에요.' 처럼 다음 문장에서 바로잡기도 한다
        for _, key, shown in denied or [(0,) + last[f[1][1]] for f in told if slipped and f[1][1] in last]:
            same = {f[1]: f[2] for f in told if f[1][1] == key[1] and f[1] != key}
            if len(same) == 1:  # 무엇으로 바로잡았는지 하나로 정해질 때만
                stale[key] = (shown, *next(iter(same.items())))
        last.update({key[1]: (key, shown) for _, key, shown in told if key[1]})
        slipped = slipped and not found
    return stale, dropped


def _held(job, ctx) -> dict:
    """고른 경험에서 확인하지 않았거나 쓰지 않기로 한 숫자. 재료에서는 이미 빠졌지만 대화나 예전 글에 남아 있을 수 있다."""
    db, held, usable = getattr(job, "db", None), {}, set()
    for row in (n for s in ctx.linked if db for n in (db.get_source(s.get("id")) or {}).get("numbers") or [] if isinstance(n, dict)):
        found = fact_guard.numbers(str(row.get("value") or ""))[0]
        if row.get("checked") == "확인됨" and row.get("public") in (None, "", "그대로 써도 됨"):
            usable.update(found)
        else:
            held.update(found)
    return {k: v for k, v in held.items() if k not in usable}


def _basis(job, ctx) -> types.SimpleNamespace:
    """다듬은 글을 견줄 바탕. 빼 달라고 한 말, 바로잡기 전의 말, 아직 받지 않은 AI 초안은 근거로 치지 않는다."""
    sayings = _sayings(ctx)
    stale, dropped = _settled(sayings)
    kept = " / ".join(x for x in (_AFTER_IT.split(s)[-1].strip() for s in sayings) if x)  # 빼 달라고 한 것은 덜어 낸다
    seen = copy.copy(ctx)
    saved = "" if getattr(ctx, "reference_flow", "") else ctx.saved
    seen.history, seen.message, seen.base = [], kept, saved
    plan = getattr(ctx, "plan", None) or {}
    own = [cover_prompt.source_note(s) for s in ctx.linked + ctx.credentials] + [saved, kept, str(plan.get("claim") or ""), str(plan.get("scene") or "")]
    own += [str(a.get("answer") or "") for a in plan.get("ask_answers") or [] if isinstance(a, dict)]
    orders = [s[:120] for s in sayings if any(rx.search(s) for rx in (_LEAVE_OUT, _ASKED, _PUT_RIGHT))][-6:]
    privacy = getattr(ctx, "privacy", None)
    if privacy:
        privacy = privacy.refresh()
        seen.base = privacy.without(saved, related=True)
        seen.message = " / ".join(x for s in sayings if
                                  (x := privacy.without(_AFTER_IT.split(s)[-1].strip(), related=True)))
    return types.SimpleNamespace(given=cover_request.materials(seen), own="\n".join(x for x in own if x),
                                 stale=stale, dropped=dropped, barred={**_held(job, ctx), **dropped},
                                 orders=orders, sayings=sayings, meant=set())


def _broken(basis, ctx, whole: str, shortening: bool):
    """바뀐 곳에서 버릴 까닭을 찾는 함수. 숫자와 이름은 fact_guard, 뜻은 prose_polish.changed 가 본다."""
    voice = prose_polish.speech(whole)

    def broken(old, new):
        was, now = (fact_guard.numbers(t)[0] for t in (old, new))
        facts = ["%s 더해짐" % now[k] for k in now if k not in was and (k in basis.stale or k in basis.barred)]
        same = old
        for key, (_, fixed, _) in basis.stale.items():  # 사용자가 바로잡은 대로 고친 것은 받는다
            if key in was and key not in now and fixed in now:
                same = same.replace(was[key], now[fixed])
        facts += fact_guard.broken_facts(same, new, ctx.linked, [basis.given])
        if not shortening:
            facts += [f for f in fact_guard.broken_facts(same, new, ctx.linked, [basis.given], strict=True) if f.endswith("빠짐")]
        meant = prose_polish.changed(old, new, basis.own, whole)
        if voice and prose_polish.speech(old) == voice != (prose_polish.speech(new) or voice):
            meant.append("끝말이 바뀜")
        basis.meant.update(meant)
        return list(dict.fromkeys(facts + meant))
    return broken


def _left_over(basis, text: str) -> str:
    """바로잡거나 빼 달라고 한 숫자가 글에 남았으면 알린다."""
    there = fact_guard.numbers(text)[0]
    old = ["%s → %s" % (shown, new) for key, (shown, fixed, new) in basis.stale.items() if key in there and fixed not in there]
    cut = [there[key] for key in basis.dropped if key in there]
    return " · ".join(n % ", ".join(x[:3]) for n, x in (("대화에서 바로잡은 숫자(%s)가 예전 값으로 남아 있어요", old), ("빼 달라고 한 숫자(%s)가 글에 있어요", cut)) if x)


def tidy(ctx, text: str) -> str:
    """띄어쓰기와 쉼표를 맞춘다. 고치는 부탁이면 사용자가 쓴 문장은 두고 새 문장만 사용자의 버릇에 맞춘다."""
    if getattr(ctx, "reference_flow", ""):
        return text.strip()
    if not ctx.fresh:
        return prose_polish.tidy(text, prose_polish.habit_of(ctx.base), random.Random(ctx.seed), untouched=ctx.base)
    return prose_polish.tidy(prose_polish.even_endings(text))


def gauge(ctx, text: str):
    """2022년까지의 합격 글과 말투가 얼마나 가까운지. 짧아서 셀 수 없으면 None."""
    if getattr(ctx, "reference_flow", ""):
        return None
    report = prose_gauge.report(text, ctx.qtypes, ctx.scale)
    asked = cover_prompt.asks_company((getattr(ctx, "prompt_output", ctx.output) or {}).get("title") or "", ctx.qtypes, (ctx.target or {}).get("company") or "")
    if report and ctx.points and not _touches(text, ctx.points):
        report["gaps"].append("고른 기업 포인트의 말이 글에 하나도 없어요. " + ("넣으려던 것이면 한 번 더 부탁해 보세요" if asked else "회사를 묻지 않는 문항이라 없어도 괜찮아요"))
    return report


def _touches(text: str, points: list) -> bool:
    words = {w for p in points for w in prose.TOKEN.findall("%s %s" % (p.get("title") or "", p.get("detail") or "")) if len(w) >= 3}
    return not words or any(w[:3] in text for w in words)


def _banned(ctx) -> list:
    return posting_ban.banned((ctx.target or {}).get("posting_text"))


def _mend(job, reply, ctx, text: str) -> str:
    """공고가 적지 말라고 한 말이 교열 뒤에도 남았으면 그 문장만 한 번 더 고치게 한다. 줄지 않았거나 다른 곳까지 바꾼 답은 받지 않는다."""
    left = posting_ban.shown(text, _banned(ctx))
    if not left:
        return text
    said = posting_ban.said((ctx.target or {}).get("posting_text"))
    title = _title(text)
    got = _ask(job, reply, posting_ban.mend(text, left, said), getattr(ctx, "privacy", None), (text, left))
    after = _titled(title, prose_polish.plain(got), text[len(title):])
    if not after:
        return text
    words = [w for ws in left.values() for w in ws]

    def broken(old, new):  # 막힌 말을 넓게 부르는 것 말고 숫자나 이름, 뜻을 바꾸면 받지 않는다
        if not any(w in old for w in words):
            return ["다른 문장"]
        return fact_guard.broken_facts(old, new, [], strict=True) + prose_polish.changed(old, new, whole=text)

    fixed, _ = prose_polish.accept(text, after, broken)
    return fixed if sum(map(len, posting_ban.shown(fixed, _banned(ctx)).values())) < len(words) else text


def _over(ctx, text: str) -> bool:
    return ctx.limit > 0 and charcount.count(text, ctx.count_rule) > ctx.limit


def _bare(line: str) -> str:
    """꾸밈 기호와 괄호를 뗀 말."""
    return line.strip(" \t\r\n#*[]【】<>〈〉《》「」『』")


def _title(text: str) -> str:
    """맨 위의 소제목 줄과 그 아래 빈 줄까지. 없으면 빈 글. 괄호가 없으면 빈 줄로 떨어진 것만 소제목으로 본다(문장 가운데서 줄을 바꾼 것일 수 있다)."""
    first, _, rest = text.partition("\n")
    title = text[:len(text) - len(rest.lstrip())]
    if not rest.strip() or not prose.is_title(first) or first.strip()[0] in _QUOTES:
        return ""
    return title if _BRACKETED.fullmatch(first.strip()) or title.count("\n") > 1 else ""


def _parted(after: str, title: str, body: str) -> tuple:
    """AI의 답을 (소제목, 본문)으로 가른다. 본문의 첫 문장을 소제목으로 알고 떼면 글을 잃으므로, 보낸 소제목과 같은 말이거나 괄호로 묶인 것이거나 보낸 본문에 닮은 문장이 없는 줄만 소제목으로 본다."""
    name = _bare(title)
    line, _, rest = after.partition("\n")
    if rest.strip():
        strange = prose.is_title(line) and line.strip()[0] not in _QUOTES and not prose_polish.told(line, body)
        if _bare(line) == name or strange:
            return line.strip(), rest.lstrip()
    lead = None if _BRACKETED.match(body) else _BRACKETED.match(after)
    if lead and after[lead.end():].strip():
        return lead.group(), after[lead.end():].lstrip()
    if after.startswith(name + " ") and not body.startswith(name):
        return name, after[len(name):].lstrip()
    return "", after


def _titled(title: str, after: str, body: str) -> str:
    """AI가 소제목을 빼고 본문만 답했으면 도로 붙인다. 그대로 두면 문단이 줄어든 답으로 보고 고친 글을 통째로 버린다."""
    if not title or not after:
        return after
    lead, rest = _parted(after, title, body)
    name = _bare(title)
    alike = difflib.SequenceMatcher(None, name, _bare(after)[:len(name)], autojunk=False).ratio() > 0.8
    if not lead and alike and not body.startswith(name):  # 소제목으로 본 줄을 본문에 이어 붙인 답
        return after
    return (lead or title.strip()) + title[len(title.rstrip()):] + rest


def _reference_layout(text: str) -> tuple:
    """빈 줄과 각 문단의 훅·소제목 위치 및 줄 모양을 교열 전후에 비교한다."""
    blocks = re.split(r"\n[ \t]*\n+", text.strip())
    layout = []
    for n, block in enumerate(blocks):
        lines = [line.strip() for line in block.splitlines()]
        markers = []
        for i, line in enumerate(lines):
            if marker := _BRACKETED.match(line):
                markers.append((i, marker.group(), marker.end() == len(line)))
            elif len(line) <= 60 and (_QUOTED_LINE.fullmatch(line) or reference_style._quote_template(line)):
                markers.append((i, line, True))
            elif _NUMBERED_LINE.fullmatch(line) and not _SENTENCE_END.search(line.rstrip(".)")):
                markers.append((i, line, True))
            elif (i == 0 or _SENTENCE_END.search(lines[i - 1])) and (
                    i + 1 < len(lines) or n + 1 < len(blocks)) and prose.is_title(line) and not _SENTENCE_END.search(line):
                markers.append((i, line, True))
        layout.append(tuple(markers))
    return tuple(layout)


def _proofread(job, reply, ctx, text: str, basis) -> tuple:
    """교열한 글과 되돌린 까닭들. 참고 글을 따른 초안은 훅과 소제목까지 통째로 보내고 보존한다."""
    limit, shortening = charcount.len_limit(ctx.limit, ctx.count_rule, text), _over(ctx, text)
    following = bool(getattr(ctx, "reference_flow", ""))
    title = "" if following else _title(text)
    head = title if shortening and limit > 2 * len(title) else ""
    if head:
        text, limit = text[len(head):], limit - len(head)
    record = basis.given if ctx.fresh and ctx.linked else ""
    privacy = getattr(ctx, "privacy", None)
    orders = basis.orders
    if privacy:
        privacy = privacy.refresh()
        if privacy.find(record, related=True):
            record = ""
        orders = [s[:120] for s in basis.sayings
                  if any(rx.search(s) for rx in (_LEAVE_OUT, _ASKED, _PUT_RIGHT))
                  and not privacy.find(s, related=True)][-6:]
    bare = posting_ban.shown(text, _banned(ctx))
    first = ["%s 글에 드러난 말: %s" % (posting_ban.rule(list(bare), tell=False), ", ".join(w for words in bare.values() for w in words))] if bare else []
    if orders:
        first.append("사용자가 대화에서 부탁하거나 바로잡은 말: %s. 서로 다르면 나중 말을 따르고, 이 말대로 빼거나 남긴 것을 되돌리지 않는다" % " / ".join("“%s”" % ai_text._escape_prompt_text(s) for s in orders))
    first += [_KEEP] + ([_OUTSIDE] if record else [])
    if following and shortening:
        first.append(
            "지금 글의 정확한 문단 수와 문단 사이 빈 줄을 유지한다. 첫 문단이 짧은 따옴표 한 줄 훅이면 그 줄 전체를 그대로 둔다. "
            "모든 소제목의 문구·위치·줄 배치·표기 기호([…], \"…\", “…”, 01., 1., 단독 01, 기호 없는 한 줄)를 그대로 보존한다. "
            "각 문단에서 입증하는 주장과 그 근거는 한 쌍으로 같은 자리에 남긴다. "
            "문장마다 누가 하는 일인지, 회사와 경험을 오가는 순서와 연결, 마지막 문장의 역할은 바꾸지 않는다. "
            "어미 체(~습니다/~다)를 유지하고 문단 안의 겹치는 본문 표현만 줄인다. "
            "문장마다 주어를 밝히는 위치, 이어 쓰는 방식, 끝말을 풀거나 줄인 방식과 판단의 세기를 보존한다. "
            "문단 첫 기호와 뒤 공백, 본문에서 핵심 개념을 감싼 따옴표 모양과 짝, 절을 잇는 관계 표현을 보존한다. "
            "한 문장 안의 대비나 가치의 연결을 생략하지 않고, 다짐과 희망을 서로 바꾸지 않는다."
        )
    if prose_polish.speech(text) == "했다":
        first.append("끝말은 지금처럼 `했다`로 둔다")
    job.emit("status", {"stage": "polish", "message": "걸리는 문장이 없는지 한 번 더 읽는 중이에요…"})
    prompt = prose_guide.proofread(text, limit, first, record, preserve_voice=following)
    after = prose_polish.plain(_ask(job, reply, prompt, privacy, (text, record, orders, list(bare.values()))))
    if head:  # 보내지 않은 소제목을 AI가 스스로 붙여 온 답이면 본문만 받는다
        after = _parted(after, head, text)[1]
    else:
        after = _titled(title, after, text[len(title):])
    if following:
        from ai_run.reference_revision import restore_marks
        after = restore_marks(job, ctx, after)
        layout = _reference_layout(text)
        new_layout = _reference_layout(after)
        # 맨 위 소제목 하나만 빠진 답은 정확한 원래 줄을 붙인 결과로 다시 검사한다.
        if after and layout[0] and sum(map(len, layout)) == 1 and not any(new_layout):
            after = _title(text) + after
        if _reject_reference_copy(job, after) or _reference_layout(after) != layout:
            return text, []
    if len(after) < len(text) * (0.5 if shortening else 0.8):  # 글이 아니거나 거의 다 덜어 낸 답
        return head + text, []

    got, reverted = prose_polish.accept(text, after, _broken(basis, ctx, text, shortening), mine="" if ctx.fresh else ctx.saved, shorten=shortening)
    combined = head + got
    if following and (_reference_layout(combined) != layout or
                      prose_polish.speech(text) not in ("", prose_polish.speech(combined))):
        return text, []
    slots = getattr(ctx, "reference_slots", None)
    if following and slots and combined != text:
        options = dict(company=ctx.target.get("company"), sources=ctx.linked, links=getattr(ctx, "reference_links", None),
                       question=(getattr(ctx, "prompt_output", None) or {}).get("title") or "")
        before = reference_check.compare(slots, text, **options)
        shorter = reference_check.compare(slots, combined, **options)
        if before and shorter and (reference_check.lost_purpose(before, shorter)
                                   or reference_check.lost_tone(before, shorter)
                                   or (before["actual"] == before["planned"]
                                       and shorter["logic_cost"] > before["logic_cost"]
                                       and len(shorter["issues"]) > len(before["issues"]))):
            return text, []
    if _reject_reference_copy(job, combined):
        return head + text, []
    return combined, reverted


def _reject_reference_copy(job, text):
    # 처음 전송한 참고 글을 메모리에서만 대조한다. 교열 프롬프트에는 넣지 않는다.
    inputs = getattr(job, "inputs", ())
    if not inputs or not call.repeated_reference(inputs[0].items, text):
        return False
    job.polish_failed = True
    job.polish_block_message = "교열 답이 참고 글 복제 검사를 통과하지 못했어요."
    return True


def _skip_unsafe(job, privacy, parts):
    if privacy and privacy.refresh().find(parts, related=True):
        job.polish_failed = True
        job.polish_delayed_for_numbers = True
        return True
    return False


def _ask(job, reply, prompt: str, privacy, parts) -> str:
    """교열을 한 번 부른다. 실패하면 빈 글."""
    boundary.ensure_active(job)
    if (len(prompt) > dialogue.PROMPT_CHARS
            or v3_ai.input_budget(job.agent_id, prompt).get("transport_notice")):
        job.polish_failed = True
        return ""
    blocked = retry_guard.approval_block_message(job)
    unsafe = not blocked and _skip_unsafe(job, privacy, parts)
    boundary.ensure_active(job)
    if blocked:
        job.polish_failed = True
        job.polish_block_message = blocked
        return ""
    if unsafe:
        return ""
    text = ""
    effort = v3_ai.effort_for(getattr(job, "destination", None), {"claude": "medium", "gemini": "low"}.get(job.agent_id))
    for ev in v3_ai.stream_cli(job.agent_id, prompt, job.workdir, job.run_id, None, **job.cli_kwargs(150, effort)):
        if ev["type"] == "done":
            # 이 호출의 모델로 처음 답을 만든 모델의 빈칸을 채우지 않는다.
            text = "" if ev.get("incomplete") or ev.get("returncode") else ev.get("text") or ""
        elif ev["type"] == "error":
            if ev.get("cancelled"):
                raise Cancelled()
            text = ""
            break
    boundary.ensure_active(job)
    if not text.strip():
        job.polish_failed = True
    elif _reject_reference_copy(job, text):
        return ""
    return text
