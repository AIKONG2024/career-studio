"""지원처 서류에 적힌 역할, 기간, 수치와 경험 연결을 로컬에서 대조한다."""

from collections import defaultdict
from dataclasses import dataclass
from decimal import Decimal
from functools import cache
from hashlib import sha256
from itertools import combinations
import re

from db_common import now_iso
from placeholders import company as visible_company

_LABELS = {"resume": "이력서", "portfolio": "포트폴리오", "cover": "자소서"}
_FINDINGS = {
    "role_escalation": ("blocker", "역할 범위가 달라요"),
    "period_mismatch": ("blocker", "같은 일의 기간이 달라요"),
    "number_mismatch": ("blocker", "같은 지표의 수치가 달라요"),
    "duplicate_scene": ("warning", "두 문항에서 같은 장면을 써요"),
    "unanchored_cover": ("warning", "자소서의 핵심 경험이 이력서에 없어요"),
}
_ROLE = [
    (4, re.compile(r"주도|총괄|리드(?!선)|전담|단독|최종\s*결정")),
    (1, re.compile(r"보조|지원(?!서|자|금|동기|\s*동기)|도왔|참관|단순(?!히)")),
    (3, re.compile(r"담당(?!자)|구현|수행|개발|작성|분석|운영")),
    (2, re.compile(r"참여|협업|함께|분담")),
]
_OTHER_DECISION = re.compile(r"맡으셨|(?:차장님|팀장님|담당자|동료|상사)[^,!?.]{0,30}(?:결정|지시)|지시(?:를\s*받|받|에\s*따라)")
_OTHER_ACTOR = re.compile(
    r"(?:팀장님|차장님|담당자|동료|상사|팀)(?:(?:께서|이|가|은|는)\s+|\s+(?=(?:최종\s*)?결정|주도|총괄|전담))"
)
_OWN_ACTOR = re.compile(r"(?:저는|제가|나는|내가|저\s*혼자|본인(?:이|은)?)(?=\s)")
_NEGATED_ROLE = re.compile(r"\s*(?:하지\s*않|하지\s*못|한\s*건\s*아니|한\s*것이\s*아니|는\s*아니)")
_CLAUSES = re.compile(r"[.!?。](?:\s+|$)|[;\n]|,(?!\d)|\s+(?=그\s*중|그\s*가운데)")
_MONTH = r"(?P<{0}y>\d{{4}})\s*[./년-]\s*(?P<{0}m>0?[1-9]|1[0-2])\s*월?"
_RANGE = re.compile(r"(?<!\d)" + _MONTH.format("a") + r"\s*[~～–—\-]\s*" + _MONTH.format("b") + r"(?!\d)")
_DURATION = re.compile(r"(?<!\d)(?:(?P<years>\d+)\s*년(?:\s*(?P<months>\d+)\s*개월)?|"
                       r"(?P<only_months>\d+)\s*개월)(?!차|째|\s*[./-]\s*\d)")
_TASK_SCOPE = re.compile(r"(?P<qa>(?<![a-z])QA(?![a-z])|테스트|검증|시험)|(?P<label>라벨링)|(?P<deploy>배포)"
                         r"|(?P<optimize>최적화)|(?P<design>설계)|(?P<plan>기획)", re.I)
_WHOLE_SCOPE = re.compile(r"(?:전체\s*(?:프로젝트|기간|일정|과제)|(?:프로젝트|과제|팀)\s*전체|전체\s*팀)")
_TEAM = re.compile(r"(?:팀원\s*전원|팀\s*전체|전체\s*팀|팀(?:은|이|의|에서)\s|팀으로|팀\s*차원)")
_PERSON = re.compile(r"(?:개인|본인|직접|제가|저는|내가|나는|(?<=[을를]\s)담당)")
_NUMBER = re.compile(r"(?<![\d.,])(?P<value>\d+(?:,\d{3})*(?:\.\d+)?)\s*"
                     r"(?P<unit>%|배(?!포)|건|명|시간|분|억|만(?!큼|에))")
_METRIC = re.compile(r"(?P<speed>속도|처리\s*량|처리율)|(?P<accuracy>정확도|정확률)|(?P<delay>지연|응답\s*시간|처리\s*시간)"
                     r"|(?P<sales>매출|수익)|(?P<cost>비용|원가)|(?P<error>오류|오차|실패율|불량)"
                     r"|(?P<users>이용자|사용자|고객)|(?P<processing>처리)")
_CHANGE = re.compile(r"(?P<up>개선|증가|향상|늘렸|늘어|높였|높아)|(?P<down>감소|절감|단축|줄였|줄어)")
_DELTA = re.compile(r"\s*(?:을|를)?\s*(?:" + _CHANGE.pattern + r")")
_WORD = re.compile(r"[가-힣]{2,}|[a-z][a-z0-9]+|\d{2,}", re.I)
_STOP = frozenset(("저는", "제가", "있습니다", "했습니다", "통해", "이러한", "위해", "당시", "그때"))
_FIELDS = ("title", "subtitle", "headline", "summary", "text", "body", "description", "period",
           "duration", "role", "decision", "metric", "bullets", "content", "result")


@dataclass
class _Document:
    id: str
    kind: str
    label: str
    text: str
    by_source: dict
    links: set
    lead: str = ""


@dataclass(frozen=True)
class _Claim:
    excerpt: str
    label: str
    value: object
    scope: tuple = ()


def _ids(values):
    return [value for value in values if isinstance(value, str) and value] if isinstance(values, list) else []


def _texts(value):
    if isinstance(value, str) and value.strip():
        yield value.strip()
    elif isinstance(value, list):
        for part in value:
            yield from _texts(part)
    elif isinstance(value, dict):
        for field in _FIELDS:
            yield from _texts(value.get(field))


def _form_rows(value):
    if isinstance(value, list):
        for row in value:
            if isinstance(row, dict) and not any(row.get(k) for k in ("auto_empty", "unavailable_slide", "unavailable_link")):
                yield row


def _row_ids(row):
    return _ids([row.get("source_id")]) + _ids(row.get("source_ids"))


def _claimed_source(text, explicit, source_for, fallback=""):
    if len(explicit) == 1:
        return next(iter(explicit))
    low = text.casefold()
    named = [sid for sid in explicit if (title := (source_for(sid) or {}).get("title", "").strip())
             and len(title) >= 2 and title.casefold() in low]
    if len(named) == 1:
        return named[0]
    return fallback if not named and fallback in explicit else ""


def _read_document(target, output, source_for):
    kind = output["kind"]
    content = output.get("content") or {}
    mapped = defaultdict(list)
    paragraphs = []
    links = set()
    lead = ""

    def add(text, sid=""):
        if text:
            paragraphs.append(text)
            if sid:
                mapped[sid].append(text)

    if kind == "cover":
        cited = set(_ids(content.get("cited_source_ids")))
        lead = next(iter(_ids([content.get("lead_source_id")])), "")
        links = cited | ({lead} if lead else set())
        lead = lead or (next(iter(cited)) if len(cited) == 1 else "")
        text = "\n".join(_texts(content.get("text")))
        for index, paragraph in enumerate(re.split(r"(?:\r?\n)[ \t]*(?:\r?\n)", text.strip())):
            add(paragraph, _claimed_source(paragraph, links, source_for, lead if index == 0 else ""))
    else:
        fields = ("items",) if kind == "resume" else ("slides", "pages", "projects")
        rows = [row for field in fields for row in _form_rows(content.get(field))]
        bullets = content.get("bullets_by_source") if kind == "resume" else {}
        bullets = bullets if isinstance(bullets, dict) else {}
        if kind == "resume":
            bullets = {**(output.get("legacy_bullets_by_source") or {}), **bullets}
        linked = content.get("linked_source_ids", output.get("linked_source_ids"))
        if linked is None and kind == "resume":
            linked = output.get("resume_linked_source_ids", target.get("linked_source_ids"))
        direct = set(_ids(linked))
        excluded = set(_ids(content.get("excluded_source_ids")))
        links = (direct | set(bullets) | {sid for row in rows for sid in _row_ids(row)}) - excluded
        for row in rows:
            row_sources = set(_row_ids(row))
            if row_sources and row_sources <= excluded:
                continue
            if row.get("kind") in ("cover", "closing") and not row_sources:
                continue
            text = " ".join(_texts(row))
            add(text, _claimed_source(text, (row_sources or links) - excluded, source_for))
        for sid, parts in bullets.items():
            if sid not in excluded:
                for part in _texts(parts):
                    add(part, sid)
        if kind == "resume":
            company = visible_company(target.get("company"))
            auto_headline = " ".join(part for part in (company, target.get("role"), "지원") if part) if company else ""
            for field in ("headline", "summary"):
                for part in _texts(content.get(field)):
                    if field == "headline" and part == auto_headline:
                        continue
                    add(part, _claimed_source(part, links, source_for))
    text = "\n".join(paragraphs).strip()
    return _Document(output["id"], kind, output.get("title") or _LABELS[kind], text, dict(mapped), links, lead)


def _clauses(text):
    return [clause.strip() for clause in _CLAUSES.split(text) if clause.strip()]


def _own_role(clause):
    other = list(_OTHER_ACTOR.finditer(clause))
    own = list(_OWN_ACTOR.finditer(clause))
    for tier, pattern in _ROLE:
        for match in pattern.finditer(clause):
            if _NEGATED_ROLE.match(clause, match.end()):
                continue
            if match[0] == "지원" and re.search(r"(?:에|로)\s+$", clause[:match.start()]):
                continue
            other_at = max((m.start() for m in other if m.start() < match.start()), default=-1)
            own_at = max((m.start() for m in own if m.start() < match.start()), default=-1)
            if other_at <= own_at:
                return _Claim(clause, match[0], tier)
    return None


def _role_claims(paragraphs):
    return [claim for paragraph in paragraphs for clause in _clauses(paragraph) if (claim := _own_role(clause))]


def _record_role(source):
    blocks = source.get("blocks") or {}
    parts = [source.get("role"), *(blocks.get(k) for k in ("role", "task", "context", "summary", "action", "decision", "raw_text"))]
    clauses = [clause for paragraph in _texts(parts) for clause in _clauses(paragraph)]
    claims = [claim for clause in clauses if (claim := _own_role(clause))]
    if any(claim.value == 4 for claim in claims):
        return False
    return any(_OTHER_DECISION.search(clause) for clause in clauses) or any(claim.value <= 2 for claim in claims)


def _distance(match, start, end):
    return max(start - match.end(), match.start() - end, 0)


def _nearest(pattern, clause, start, end, limit=40):
    return min((match for match in pattern.finditer(clause) if _distance(match, start, end) <= limit),
               key=lambda match: _distance(match, start, end), default=None)


def _period_scope(clause, match):
    task = _nearest(_TASK_SCOPE, clause, *match.span())
    whole = _nearest(_WHOLE_SCOPE, clause, *match.span())
    if task and (not whole or _distance(task, *match.span()) < _distance(whole, *match.span())):
        scope = task.lastgroup
    else:
        scope = "project"
    team = _nearest(_TEAM, clause, *match.span())
    person = _nearest(_PERSON, clause, *match.span())
    if team and (not person or _distance(team, *match.span()) < _distance(person, *match.span())):
        actor = "team"
    elif person:
        actor = "person"
    else:
        actor = "team" if scope == "project" else "person"
    return scope, actor


def _period_claims(paragraphs):
    for paragraph in paragraphs:
        for clause in _clauses(paragraph):
            for match in _RANGE.finditer(clause):
                value = tuple(int(match[k]) for k in ("ay", "am", "by", "bm"))
                yield _Claim(clause, match[0], value, (*_period_scope(clause, match), "range"))
            for match in _DURATION.finditer(clause):
                # 네 자리 '2024년'은 기간이 아니라 연도 표기다.
                if match["years"] and len(match["years"]) >= 4:
                    continue
                months = 12 * int(match["years"] or 0) + int(match["months"] or match["only_months"] or 0)
                yield _Claim(clause, match[0], months, (*_period_scope(clause, match), "duration"))


def _number_claims(paragraphs):
    for paragraph in paragraphs:
        for clause in _clauses(paragraph):
            matches = list(_NUMBER.finditer(clause))
            previous_metric = ""
            for index, match in enumerate(matches):
                at, end = match.span()
                left_edge = matches[index - 1].end() if index else 0
                right_edge = matches[index + 1].start() if index + 1 < len(matches) else len(clause)
                before = clause[left_edge:at]
                after = clause[end:right_edge]
                window = before + match[0] + after
                metric = _nearest(_METRIC, window, len(before), len(before) + len(match[0]), limit=24)
                change = _nearest(_CHANGE, window, len(before), len(before) + len(match[0]), limit=12)
                transition = bool(re.search(r"(?:[→↗↘]|에서)\s*$", before))
                metric_key = (metric.lastgroup if metric else previous_metric if transition else
                              change.lastgroup if change else "")
                if not metric_key:
                    previous_metric = ""
                    continue
                if re.match(r"\s*(?:[→↗↘]|에서)", after):
                    phase = "baseline"
                elif transition or re.match(r"(?:로|으로)\s", after):
                    phase = "result"
                elif _DELTA.match(after):
                    phase = "change"
                else:
                    phase = ""
                yield _Claim(
                    clause, match[0], Decimal(match["value"].replace(",", "")),
                    (match["unit"], metric_key, phase),
                )
                previous_metric = metric_key


def _same_period(left, right):
    return left.scope == right.scope


def _same_number(left, right):
    unit, metric, phase = left.scope
    other_unit, other_metric, other_phase = right.scope
    return unit == other_unit and metric == other_metric and (phase == other_phase or not (phase and other_phase))


def _first_disagreement(left, right, comparable):
    for claim in left:
        matching = [other for other in right if comparable(claim, other)]
        if matching and all(claim.value != other.value for other in matching):
            for other in matching:
                if not any(item.value == other.value and comparable(item, other) for item in left):
                    return claim, other
    return None


def _scene_similarity(left, right):
    a, b = ([word for word in _WORD.findall(text.casefold()) if word not in _STOP] for text in (left, right))

    def jaccard(first, second):
        return len(first & second) / len(first | second) if len(first & second) >= 2 else 0

    return max(jaccard(set(a), set(b)), jaccard(set(zip(a, a[1:])), set(zip(b, b[1:]))))


def _doc_ref(doc, claim):
    return {"output_id": doc.id, "doc_kind": doc.kind, "doc_label": doc.label,
            "excerpt": " ".join(claim.excerpt.split())[:240], "claim": claim.label}


def _conflict(kind, source, refs, detail, jump):
    severity, title = _FINDINGS[kind]
    sid = source["id"]
    docs = [_doc_ref(doc, claim) for doc, claim in refs]
    stable_key = "|".join([kind, sid, *sorted(doc["output_id"] for doc in docs)])
    return {
        "id": kind + ":" + sha256(stable_key.encode()).hexdigest()[:16],
        "severity": severity, "kind": kind, "title": title, "detail": detail,
        "source_id": sid, "source_title": source.get("title") or "",
        "docs": docs, "jump_tab": jump.kind, "jump_output_id": jump.id,
    }


def _source_conflicts(source, docs):
    source_id = source["id"]
    paragraphs = {doc.id: doc.by_source[source_id] for doc in docs if source_id in doc.by_source}
    bound_docs = [doc for doc in docs if doc.id in paragraphs]
    roles = {doc.id: max(_role_claims(paragraphs[doc.id]), key=lambda claim: claim.value, default=None)
             for doc in bound_docs}
    record_limited = _record_role(source)
    for high in bound_docs:
        claim = roles[high.id]
        if not claim:
            continue
        contrast = [(doc, lower) for doc in bound_docs if doc.id != high.id and (lower := roles[doc.id])
                    and claim.value - lower.value >= 2]
        contradicts_record = record_limited and claim.value == 4
        if contradicts_record or contrast:
            refs = [(high, claim)]
            if contrast:
                refs.append(min(contrast, key=lambda pair: pair[1].value))
            details = ("경험 기록의 보조·협업 범위 또는 다른 사람의 결정이 서류에서 주도 역할로 바뀌었어요."
                       if contradicts_record else "같은 경험을 두 서류가 서로 다른 범위의 역할로 설명해요.")
            yield _conflict("role_escalation", source, refs, details, high)

    for extractor, comparable, kind, detail in (
        (_period_claims, _same_period, "period_mismatch", "같은 업무 범위로 적힌 기간이 서류마다 달라요."),
        (_number_claims, _same_number, "number_mismatch", "같은 단위와 맥락의 수치가 서류마다 달라요."),
    ):
        values = {doc.id: list(extractor(paragraphs[doc.id])) for doc in bound_docs}
        for left, right in combinations(bound_docs, 2):
            if pair := _first_disagreement(values[left.id], values[right.id], comparable):
                jump = left if left.kind == "cover" and right.kind != "cover" else right
                yield _conflict(kind, source, [(left, pair[0]), (right, pair[1])], detail, jump)


def check_target(db, tid: str) -> dict:
    """지원처의 문서에서 같은 경험의 주장을 대조하고 고칠 문서의 주소를 반환한다."""
    target = db.get_target_detail(tid)
    if not target:
        raise KeyError("지원할 곳을 찾을 수 없어요.")
    @cache
    def source_for(sid):
        source = db.get_source(sid)
        return source if source and source.get("kind") == "experience" else None

    docs = [_read_document(target, output, source_for) for output in target.get("outputs") or []
            if output.get("kind") in _LABELS]
    docs = [doc for doc in docs if doc.text]
    referenced = {sid for doc in docs for sid in doc.links}
    sources = {sid: source for sid in sorted(referenced) if (source := source_for(sid))}
    conflicts = [conflict for sid in sources
                 for conflict in _source_conflicts(sources[sid], docs)]
    resumes = [doc for doc in docs if doc.kind == "resume"]
    resume_links = set().union(*(doc.links for doc in resumes))
    covers = [doc for doc in docs if doc.kind == "cover"]

    for left, right in combinations(covers, 2):
        sid = left.lead
        if sid and sid == right.lead and sid in sources and _scene_similarity(left.text, right.text) >= 0.38:
            refs = [(doc, _Claim(doc.text, "같은 경험을 인용", None)) for doc in (left, right)]
            conflicts.append(_conflict("duplicate_scene", sources[sid], refs,
                                       "두 문항 모두 같은 경험을 인용하고 본문의 주요 표현도 겹쳐요.", right))
    if resumes:
        for cover in covers:
            for sid in sorted(cover.links & sources.keys() - resume_links):
                ref = (cover, _Claim(cover.text, "자소서에 인용한 경험", None))
                conflicts.append(_conflict("unanchored_cover", sources[sid], [ref],
                                           "이 경험을 인용한 문항은 있지만 이력서에는 연결되어 있지 않아요.", cover))

    counts = {severity: sum(row["severity"] == severity for row in conflicts)
              for severity in ("blocker", "warning", "info")}
    return {
        "target_id": tid, "checked_at": now_iso(),
        "summary": {**{severity + "_count": count for severity, count in counts.items()},
                    "docs_checked": list(dict.fromkeys(doc.kind for doc in docs)), "passed": not counts["blocker"]},
        "conflicts": sorted(conflicts, key=lambda row: row["severity"] != "blocker"),
    }
