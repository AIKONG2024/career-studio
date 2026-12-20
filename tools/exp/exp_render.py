#!/usr/bin/env python3
"""읽는 문서 만들기: 경험과 조립본의 원본(json)에서 사람이 읽는 md 를 만든다. 양식 문서도 양식 json 에서 만든다.

경험 도구(tools/exp/exp.py)가 부른다. 여기의 함수는 받은 것으로 글만 만들고, 파일을 읽거나 쓰지 않는다.
  project_md    경험/P01.md      한눈에, 에피소드마다 내 말 · 기록 · 숫자와 근거 · 조각 · 더 물어볼 것
  me_md         경험/나.md       이력의 뼈대
  views_md      경험/생각.md     내 생각
  draft_md      작성/<폴더>/Q1.md  문항, 주장, 칸마다 어디서 온 글인지, 완성 글과 글자 수, 판, 점검 기록
  posting_md    작성/<폴더>/공고.md  공고(회사, 마감, 원문)와 AI 분석(판단표, AI 의견)
  company_md    대상/<회사>/회사.md   회사 한 장(갈래마다 사실, 출처, 날짜, 확인)
  form_exp_md   방법/양식/경험카드.md   경험 DB에 무엇을 적는지(칸마다, 그리고 무엇에 쓰이나별로)
  form_draft_md 방법/양식/문항파일.md   조립본의 칸과 문항 유형마다의 조립 틀

지키는 것:
  - 같은 원본이면 글도 같다(만든 때를 적지 않는다). 검사기가 "원본으로 만든 그대로인가"를 볼 수 있다.
  - 사용자가 쓴 글은 인용 줄(>)이나 표의 칸에 넣는다. 줄 맨 앞에 그대로 두지 않는다(md 의 제목이나 코드 구역으로 읽히지 않게).
    닫는 대괄호 바로 뒤의 여는 괄호 앞에는 역빗금을 넣어 링크로 읽히지 않게 한다(검사기가 md 의 링크를 따라가 보기 때문이다).
  - 칸의 이름은 양식에서 읽는다.
"""

MADE = "도구가 만든다. 손으로 고치지 않는다(원본은 같은 이름의 .json)."
EMPTY = "(비어 있음)"
NONE = "없음"
NO_NAME = "(이름 없음)"
NO_ID = "(번호 없음)"
TICK = chr(96)             # 정규식처럼 글자 그대로 보여야 하는 것을 감싸는 표시
# 양식에 이름 없이 key 만 있는 줄(내 생각의 근거)의 칸 이름. 양식에 이름이 생기면 거기서 읽는다
ROW_LABELS = {"fact": "사실", "source": "출처", "checked": "확인"}


# ---------------------------------------------------------------- 글 다루기

def flat(v) -> str:
    """한 줄로 줄인다."""
    return " ".join(str(v).split()) if v is not None else ""


def safe(s) -> str:
    return str(s).replace("](", "]\\(")


def line(v) -> str:
    return safe(flat(v))


def cell(v) -> str:
    if isinstance(v, bool):
        return "예" if v else "아니오"
    if isinstance(v, list):
        v = ", ".join(flat(x) for x in v)
    t = line(v).replace("|", "\\|")
    return t if t else "-"


def shown(v) -> str:
    """값 하나를 한 줄로 보인다."""
    if isinstance(v, bool):
        return "예" if v else "아니오"
    if isinstance(v, list):
        return ", ".join(line(x) for x in v) if v else EMPTY
    t = line(v)
    return t if t else EMPTY


def quote(text, indent="") -> list:
    """글을 인용 줄로 만든다. 줄바꿈은 그대로 둔다."""
    rows = safe(text if text is not None else "").replace("\r\n", "\n").replace("\r", "\n").strip("\n").split("\n")
    return [indent + ("> " + r if r.strip() else ">") for r in rows]


def table(head, rows) -> list:
    out = ["| " + " | ".join(head) + " |", "|" + "---|" * len(head)]
    return out + ["| " + " | ".join(cell(c) for c in row) + " |" for row in rows]


def front(title, state_key, state, updated, summary, more=()) -> list:
    out = ["---", "title: " + flat(title), "%s: %s" % (state_key, state), "updated: %s" % (updated or "")]
    out += ["%s: %s" % (k, v) for k, v in more]
    return out + ["summary: " + flat(summary), "---", ""]


def put(L, label, value, need=None) -> None:
    """목록 한 줄. 여러 줄짜리 글은 아래에 인용 줄로 단다."""
    name = "%s (%s)" % (label, need) if need else label
    if isinstance(value, str) and "\n" in value.strip():
        L.extend(["- %s:" % name, ""] + quote(value, "  ") + [""])
    else:
        L.append("- %s: %s" % (name, shown(value)))


def fill_text(forms, fill) -> str:
    return "%s 칸 %d/%d · %s 칸 %d/%d" % (forms.must, fill["must"][0], fill["must"][1], forms.should, fill["should"][0], fill["should"][1])


def missing_labels(forms, keys) -> str:
    """모자란 칸의 key 들을 양식의 이름으로 바꿔 한 줄로."""
    e, p = forms.exp["episode"], forms.exp["project"]
    names = {f["key"]: f["label"] for f in p["fields"]}
    names.update({f["key"]: f["label"] for f in e["fields"]})
    names.update({f["key"]: f["label"] for f in e["record"]})
    rows = {f["key"]: f["label"] for f in e["number"]["fields"]}
    out = []
    for k in keys:
        head, dot, tail = k.partition(".")
        out.append("%s %s" % (head, rows.get(tail, tail)) if dot else names.get(k, k))
    return ", ".join(out)


def done(L) -> str:
    while L and L[-1] == "":
        L.pop()
    out = []
    for ln in L:                       # 빈 줄이 겹치지 않게
        if ln == "" and out and out[-1] == "":
            continue
        out.append(ln)
    return "\n".join(out) + "\n"


# ---------------------------------------------------------------- 경험

def episode_lines(forms, ep, info) -> list:
    """에피소드 하나. info 는 fill · missing · used_pieces · used_episodes(번호마다)."""
    e, piece_form = forms.exp["episode"], forms.exp["piece"]
    eid = ep.get("id")
    ai = ep.get("ai_made") or {}
    ai_mark = " (%s)" % e["ai_made"]["label"]

    def by_ai(k):                    # AI가 붙인 값이 그대로 남아 있는가(값이 바뀌면 표시가 없어진다. 결정 Q42 C)
        return k in ai and ai[k] == ep.get(k)

    L = ["## %s %s%s" % (eid or NO_ID, line(ep.get("title")) or NO_NAME, ai_mark if by_ai("title") else ""), ""]
    fill, miss = (info.get("fill") or {}).get(eid), (info.get("missing") or {}).get(eid) or []
    if fill:
        L.append("- 채움 정도: " + fill_text(forms, fill))
    L.append("- 비어 있는 %s 칸: %s" % (forms.must, missing_labels(forms, miss) if miss else NONE))
    for f in e["fields"]:
        if f["kind"] == "id" or f["key"] == "title":
            continue
        put(L, f["label"] + (ai_mark if by_ai(f["key"]) else ""), ep.get(f["key"]))
    used = (info.get("used_episodes") or {}).get(eid) or []
    L.append("- 쓰인 조립본: " + (", ".join(used) if used else NONE))
    if ep.get("seed"):
        L += ["", "### " + e["seed"]["label"], ""]
        for row in ep["seed"]:
            L += ["- %s:" % (line(row.get("from")) or EMPTY), ""] + quote(row.get("text"), "  ") + [""]
    L += ["", "### " + e["memo"]["label"], ""]
    memos = [m for m in ep.get("memos") or [] if (m.get("text") or "").strip()]
    if not memos:
        L.append(EMPTY)
    for m in memos:
        L += ["**%s**" % (m.get("at") or "날짜 없음"), ""] + quote(m["text"]) + [""]
    answers = ep.get("answers") or {}
    froms = ep.get("answers_from") or {}
    if any((answers.get(f["key"]) or "").strip() for f in e["answers"]["fields"]):
        L += ["", "### " + e["answers"]["label"], ""]
        for f in e["answers"]["fields"]:
            v = answers.get(f["key"]) or ""
            L += ["**%s**" % (f.get("ask") or f["label"]), ""] + (quote(v) if v.strip() else [EMPTY]) + [""]
            src = froms.get(f["key"])
            if src:                  # 예전 글에서 옮긴 답(결정 Q41 A): 그대로인가, 고쳤나, 비웠나
                state = e["answers_from"]["label"] if v == src.get("text") else (e["answers_from"]["edited"] if v.strip() else "비운 물음(다시 넣지 않는다)")
                L += ["- %s · %s" % (state, " / ".join(line(x) for x in src.get("from") or [])), ""]
    arrange = ep.get("arrange") or {}
    if arrange.get("state") and arrange["state"] != e["arrange"]["states"][0]:
        bits = [arrange["state"]] + ["%s %s" % (f["label"], arrange[f["key"]]) for f in e["arrange"]["fields"][1:] if arrange.get(f["key"])]
        L += ["", "### " + e["arrange"]["label"], "", "- " + " · ".join(bits)]
        arranged = ep.get("arranged") or {}
        if any(v for v in arranged.values()):
            L += ["", "#### " + e["arranged"]["label"], ""]
            for f in e["arranged"]["fields"]:
                v = arranged.get(f["key"])
                if isinstance(v, list):
                    put(L, f["label"], v)
                elif (v or "").strip():
                    L += ["**%s**" % f["label"], ""] + quote(v) + [""]
    L += ["", "### 기록", ""]
    for f in e["record"]:
        v = (ep.get("record") or {}).get(f["key"]) or ""
        L += ["**%s** (%s)" % (f["label"], f["need"]), ""] + (quote(v) if v.strip() else [EMPTY]) + [""]
    L += ["### 숫자와 근거", ""]
    fields = e["number"]["fields"]
    if ep.get("numbers"):
        L += table([f["label"] for f in fields], [[row.get(f["key"]) for f in fields] for row in ep["numbers"]])
    else:
        L.append(NONE)
    L += ["", "### " + piece_form["label"], ""]
    slot_label = {s["key"]: s["label"] for s in piece_form["slots"]}
    if not ep.get("pieces"):
        L.append(NONE)
    for pc in ep.get("pieces") or []:
        text = pc.get("text") or ""
        bits = [slot_label.get(pc.get("slot"), str(pc.get("slot"))), str(pc.get("len")), str(pc.get("state")), "%d자" % len(text.strip())]
        if (pc.get("angle") or "").strip():
            bits.append("강조점: " + line(pc["angle"]))
        if pc.get("numbers"):
            bits.append("쓴 숫자: " + ", ".join(pc["numbers"]))
        if pc.get("ai_draft"):
            bits.append("AI 초안에서 시작")
        if pc.get("updated"):
            bits.append("고친 날 " + pc["updated"])
        used = (info.get("used_pieces") or {}).get(pc.get("id")) or []
        bits.append("쓰인 곳: " + (", ".join(used) if used else NONE))
        L += ["**%s** %s" % (pc.get("id") or NO_ID, " · ".join(bits)), ""] + (quote(text) if text.strip() else [EMPTY]) + [""]
    L += ["", "### " + e["ask"]["label"], ""]
    if not ep.get("asks"):
        L.append(NONE)
    for a in ep.get("asks") or []:
        when = " (물은 날 %s)" % a["at"] if a.get("at") else ""
        L.append("- [%s] %s%s" % ("x" if a.get("done") else " ", line(a.get("q")) or EMPTY, when))
        if (a.get("a") or "").strip():
            L += [""] + quote(a["a"], "  ") + [""]
    if ep.get("followups"):
        L += ["", "### " + e["followup"]["label"], ""]
        for row in ep["followups"]:
            L.append("- " + (line(row.get("q")) or EMPTY))
            if (row.get("a") or "").strip():
                L += [""] + quote(row["a"], "  ") + [""]
    return L


def project_md(forms, doc, info) -> str:
    """프로젝트 카드의 읽는 문서(경험/P01.md)."""
    p = forms.exp["project"]
    pid = doc.get("id") or NO_ID
    title = "%s %s" % (pid, flat(doc.get("title")) or NO_NAME)
    eps = doc.get("episodes") or []
    L = front(title, "state", doc.get("state"), doc.get("updated"),
              "프로젝트 카드. 에피소드 %d개, 조각 %d개. 도구가 만든 읽는 문서다(원본은 %s.json)."
              % (len(eps), sum(len(e.get("pieces") or []) for e in eps), pid))
    L += ["# " + line(title), "", "> " + MADE, "", "## 한눈에", ""]
    fill, miss = (info.get("fill") or {}).get(doc.get("id")), (info.get("missing") or {}).get(doc.get("id")) or []
    if fill:
        L.append("- 채움 정도: " + fill_text(forms, fill))
    L.append("- 비어 있는 %s 칸: %s" % (forms.must, missing_labels(forms, miss) if miss else NONE))
    for f in p["fields"]:
        if f["kind"] == "id" or f["key"] == "title":
            continue
        put(L, f["label"], doc.get(f["key"]))
    L += ["", "### 경력기술서에 쓰는 줄", ""]
    for f in p["summary"]:
        put(L, f["label"], (doc.get("summary") or {}).get(f["key"]))
    for key, part, name in (("artifacts", "artifact", "남은 것(산출물)"), ("sources", "source", "옮겨 온 기존 문서")):
        if doc.get(key):
            fields = p[part]["fields"]
            L += ["", "### " + name, ""] + table([f["label"] for f in fields], [[row.get(f["key"]) for f in fields] for row in doc[key]])
    if not eps:
        L += ["", "에피소드가 아직 없다."]
    for ep in eps:
        L += [""] + episode_lines(forms, ep, info)
    return done(L)


def me_state(forms, doc) -> str:
    """이력의 뼈대에는 상태 칸이 없어서 줄의 확인 표시로 정한다: 줄이 없으면 첫 상태, 확인 안 된 줄이 있으면 가운데, 모두 확인됐으면 끝 상태."""
    rows = [r for lst in forms.exp["me"]["lists"] for r in doc.get(lst["key"]) or []]
    if not rows:
        return forms.states[0]
    return forms.states[-1] if all(r.get("checked") == forms.checks[0] for r in rows) else forms.states[len(forms.states) // 2]


def me_md(forms, doc) -> str:
    """이력의 뼈대의 읽는 문서(경험/나.md)."""
    me = forms.exp["me"]
    by_key = {f["key"]: f for f in me["fields"]}
    rows = [r for lst in me["lists"] for r in doc.get(lst["key"]) or []]
    loose = sum(1 for r in rows if r.get("checked") != forms.checks[0])
    L = front(me["label"], "state", me_state(forms, doc), doc.get("updated"),
              "%s. 줄 %d개 가운데 확인이 안 된 줄 %d개. 도구가 만든 읽는 문서다(원본은 같은 이름의 .json)." % (me["label"], len(rows), loose))
    L += ["# " + me["label"], "", "> " + MADE, ""]
    for lst in me["lists"]:
        fields = [by_key[k] for k in lst["fields"]]
        L += ["## " + lst["label"], ""]
        if doc.get(lst["key"]):
            L += table([f["label"] for f in fields], [[row.get(f["key"]) for f in fields] for row in doc[lst["key"]]])
        else:
            L.append(NONE)
        L.append("")
    return done(L)


def views_state(forms, doc) -> str:
    """내 생각 문서의 상태는 그 안의 주장 가운데 가장 덜 된 것의 상태다."""
    order = forms.states
    states = [v.get("state") for v in doc.get("views") or [] if v.get("state") in order]
    return min(states, key=order.index) if states else order[0]


def views_md(forms, doc) -> str:
    """내 생각의 읽는 문서(경험/생각.md)."""
    vf = forms.exp["view"]
    views = doc.get("views") or []
    L = front(vf["label"], "state", views_state(forms, doc), doc.get("updated"),
              "%s. 주장 %d개. 도구가 만든 읽는 문서다(원본은 같은 이름의 .json)." % (vf["label"], len(views)))
    L += ["# " + vf["label"], "", "> " + MADE, ""]
    if not views:
        L.append("아직 적은 것이 없다.")
    for v in views:
        L += ["## %s %s" % (v.get("id") or NO_ID, line(v.get("title")) or NO_NAME), ""]
        for f in vf["fields"]:
            key, kind = f["key"], f["kind"]
            if kind == "id" or key == "title":
                continue
            if kind == "memos":
                memos = [m for m in v.get(key) or [] if (m.get("text") or "").strip()]
                L += ["", "### " + f["label"], ""] + ([] if memos else [EMPTY])
                for m in memos:
                    L += ["**%s**" % (m.get("at") or "날짜 없음"), ""] + quote(m["text"]) + [""]
            elif kind == "rows":
                cols = f.get("row") or []
                L += ["", "### " + f["label"], ""]
                L += table([ROW_LABELS.get(c, c) for c in cols], [[row.get(c) for c in cols] for row in v[key]]) if v.get(key) else [NONE]
                L.append("")
            else:
                put(L, f["label"], v.get(key))
        L.append("")
    return done(L)


# ---------------------------------------------------------------- 조립본

def draft_md(forms, doc, info) -> str:
    """조립본의 읽는 문서(작성/<폴더>/Q1.md).

    info: final(text, chars) · stale(오래된 칸의 key) · frame(그 틀) · pieces{조각 번호: 조각} · episodes{에피소드 번호: 에피소드}
    · numbers(unknown, unchecked, barred) · overlap{에피소드 번호: [같은 공고의 다른 문항]} · used(제한과 견줄 글자 수)
    """
    d = forms.draft
    label = {f["key"]: f["label"] for f in d["fields"]}
    title = "%s %s Q%s" % (flat(doc.get("company")), flat(doc.get("posting")), doc.get("q_no"))
    final, frame = info["final"], info.get("frame") or {}
    chars = final["chars"]
    frame_slots = {s["key"]: s for s in frame.get("slots") or []}
    slots = doc.get("slots") or []
    empty = [s for s in slots if not (s.get("text") or "").strip()]
    L = front(title, "state", doc.get("state"), (doc.get("updated") or "")[:10],
              "조립본. 조립 틀 %s, 칸 %d개 가운데 빈 칸 %d개, 완성 글 %d자(공백 포함). 도구가 만든 읽는 문서다(원본은 같은 이름의 .json)."
              % (doc.get("frame"), len(slots), len(empty), chars["with_space"]))
    L += ["# " + line(title), "", "> " + MADE, "", "## 문항", ""]
    question = (doc.get("question") or "").strip()
    L += ["- %s:" % label["question"], ""] + (quote(question, "  ") if question else ["  " + EMPTY]) + [""]
    if doc.get("limit"):
        L.append("- %s: %s%s (%s: %s)" % (label["limit"], doc["limit"], doc.get("limit_unit") or "", label["count_rule"], doc.get("count_rule")))
    else:
        L.append("- %s: %s" % (label["limit"], NONE))
    put(L, label["types"], doc.get("types"))
    if doc.get("sub_questions"):
        L.append("- %s:" % label["sub_questions"])
        L += ["  %d. %s" % (i, line(q)) for i, q in enumerate(doc["sub_questions"], 1)]
    L += ["", "## 소재와 주장", ""]
    if not doc.get("episodes"):
        L.append("- %s: %s" % (label["episodes"], EMPTY))
    for eid in doc.get("episodes") or []:
        ep = (info.get("episodes") or {}).get(eid)
        L.append("- %s: %s %s" % (label["episodes"], eid, "%s (%s)" % (line(ep.get("title")) or NO_NAME, ep.get("state")) if ep else "(경험 DB에 없는 번호)"))
    for eid, others in sorted((info.get("overlap") or {}).items()):
        L.append("- 같은 공고의 다른 문항과 겹치는 에피소드: %s (%s)" % (eid, ", ".join(others)))
    put(L, label["why_episode"], doc.get("why_episode"))
    put(L, label["claim"], doc.get("claim"))
    L += ["", "## %s (%s: %s)" % (label["slots"], label["frame"], doc.get("frame")), ""]
    rows, notes = [], {}
    for s in slots:
        key, text = s.get("key"), (s.get("text") or "").strip()
        fs = frame_slots.get(key) or {}
        if s.get("source") == forms.src_piece:
            origin = "써 둔 조각 %s" % s.get("piece")
            if s.get("piece_updated"):
                origin += " (넣을 때의 고친 날 %s)" % s["piece_updated"]
        else:
            origin = "이 문항에서 새로 쓴 글"
        marks = []
        if not text:
            marks.append("비어 있음" + (", 쓰지 않아도 됨" if fs.get("optional") else ""))
        if s.get("source") == forms.src_piece and s.get("piece") not in (info.get("pieces") or {}):
            marks.append("경험 DB에 없는 조각")
        if key in info.get("stale", []):
            marks.append("오래됨(넣은 뒤에 조각이 고쳐졌다)")
        if s.get("edited"):
            marks.append("넣은 뒤 손으로 고침")
        if s.get("ai_draft"):
            marks.append("AI 초안에서 시작")
        if s.get("para"):
            marks.append("새 문단")
        rows.append(["%s %s" % (key, s.get("label") or fs.get("label") or ""), origin if text or s.get("piece") else "-", "%d" % len(text), ", ".join(marks)])
        notes[key] = (origin, marks)
    L += table(["칸", "어디서 온 글", "글자 수", "표시"], rows) + [""]
    for s in slots:
        text = (s.get("text") or "").strip()
        if text:
            L += ["### %s %s" % (s.get("key"), s.get("label") or ""), ""] + quote(text) + [""]
    L += ["## 완성 글", ""] + (quote(final["text"]) if final["text"].strip() else [EMPTY]) + [""]
    L.append("- 글자 수: 공백 포함 %d · 공백 제외 %d · 바이트 %d(한글을 2바이트로 세면 %d) · 줄바꿈 %d번"
             % (chars["with_space"], chars["no_space"], chars["bytes"], chars["bytes2"], chars["newlines"]))
    if doc.get("limit"):
        used = info.get("used", chars["with_space"])
        L.append("- 제한과 견주기: %s%s 가운데 %d (%d%%), 남은 양 %d. 세는 법은 %s"
                 % (doc["limit"], doc.get("limit_unit") or "", used, round(100.0 * used / doc["limit"]), doc["limit"] - used, doc.get("count_rule")))
    nums = info.get("numbers") or {}
    L.append("- 기록에 없는 숫자: " + (", ".join(nums.get("unknown") or []) or NONE))
    if nums.get("unchecked"):
        L.append("- 확인이 안 된 숫자(확인하기 전에는 쓰지 않는다): " + ", ".join(nums["unchecked"]))
    if nums.get("barred"):
        L.append("- 쓰지 않기로 한 숫자: " + ", ".join(nums["barred"]))
    versions = doc.get("versions") or []
    L += ["", "## " + label["versions"], ""]
    if not versions:
        L.append(NONE)
    for i, v in enumerate(versions, 1):
        note = " · " + line(v.get("note")) if (v.get("note") or "").strip() else ""
        L += ["### %d판 (%s · %s자%s)" % (i, v.get("at") or "때 모름", v.get("chars"), note), ""] + quote(v.get("text") or "") + [""]
    L += ["", "## " + label["checks"], ""]
    cols = d["check_row"]
    L += table(cols, [[row.get(c) for c in cols] for row in doc["checks"]]) if doc.get("checks") else [NONE]
    L += ["", "## " + label["followups"], ""]
    if not doc.get("followups"):
        L.append(NONE)
    for row in doc.get("followups") or []:
        L.append("- " + (line(row.get("q")) or EMPTY))
        if (row.get("a") or "").strip():
            L += [""] + quote(row["a"], "  ") + [""]
    L += ["", "## 낸 뒤", "", "- %s: %s" % (label["submitted_at"], doc.get("submitted_at") or "아직"),
          "- %s: %s" % (label["result"], doc.get("result") or "-")]
    return done(L)


# ---------------------------------------------------------------- 양식 문서

# ---------------------------------------------------------------- 공고와 회사 한 장 (결정 Q79 A, Q80 B, Q83 A)

def posting_md(forms, doc, info) -> str:
    """공고의 읽는 문서(작성/<폴더>/공고.md)."""
    P = forms.posting
    A = P["analysis"]
    R, O = A["requirement"], A["opinion"]
    a = doc.get("analysis") or None
    counts = info.get("counts") or {}
    state = "분석함" if info.get("analyzed") else "분석 전"
    head = "%s · %s" % (line(doc.get("company")) or NO_NAME, line(doc.get("title")) or NO_NAME)
    summary = "%s 공고. 마감 %s. %s(%s). 도구가 만든 읽는 문서다(원본은 같은 이름의 .json)." % (
        head, doc.get("deadline") or "미정", state, " · ".join("%s %d" % (k, counts.get(k, 0)) for k in R["states"]))
    L = front(head, "state", state, doc.get("updated"), summary)
    L += ["# " + head, "", "> " + MADE, ""]
    by = {f["key"]: f for f in P["fields"]}
    for k in ("company", "title", "deadline", "url"):
        if k in by:
            put(L, by[k]["label"], doc.get(k))
    L += ["", "## " + by["text"]["label"], ""]
    L += (quote(doc["text"]) if (doc.get("text") or "").strip() else [EMPTY]) + [""]
    L += ["## " + A["label"], ""]
    if not a:
        L += ["아직 분석하지 않았다. 대화에서 '공고 분석해 줘'라고 하면 AI가 넣는다.", ""]
        return done(L)
    af = {f["key"]: f for f in A["fields"]}
    put(L, af["by"]["label"], a.get("by"))
    put(L, af["at"]["label"], a.get("at"))
    if a.get("org"):
        put(L, af["org"]["label"], a.get("org"))
    L.append("")
    rf = R["fields"]
    if a.get("requirements"):
        L += table([f["label"] for f in rf], [[r.get(f["key"]) for f in rf] for r in a["requirements"]]) + [""]
    else:
        L += [NONE, ""]
    op = a.get("opinion")
    L += ["## " + O["label"], ""]
    if op:
        for f in O["fields"]:
            put(L, f["label"], op.get(f["key"]))
    else:
        L.append(NONE)
    L.append("")
    return done(L)


def company_md(forms, doc) -> str:
    """회사 한 장의 읽는 문서(대상/<회사>/회사.md)."""
    C = forms.company
    facts = doc.get("facts") or []
    ok = forms.fact_checks[0]
    took = sum(1 for f in facts if f.get("checked") == ok)
    name = line(doc.get("name")) or NO_NAME
    L = front("%s %s" % (name, C["label"]), "state", "받음 %d/%d" % (took, len(facts)), doc.get("updated"),
              "%s의 %s. 사실 %d개 가운데 %s %d개. 받기 전의 사실은 글에 쓰지 않는다. 도구가 만든 읽는 문서다(원본은 같은 이름의 .json)."
              % (name, C["label"], len(facts), ok, took))
    L += ["# %s %s" % (name, C["label"]), "", "> " + MADE, ""]
    cols = [f for f in C["fact"]["fields"] if f["key"] != "part"]
    for part in C["parts"]:
        rows = [f for f in facts if f.get("part") == part]
        L += ["## " + part, ""]
        L += (table([f["label"] for f in cols], [[r.get(f["key"]) for f in cols] for r in rows]) if rows else [NONE]) + [""]
    return done(L)


def _need_who_use(forms, f):
    uses = {u["key"]: u["label"] for u in forms.exp["uses"]}
    return f.get("need") or "-", f.get("who") or "-", ", ".join(uses.get(u, u) for u in f.get("use") or []) or "-"


def _field_rows(forms, fields):
    out = []
    for f in fields:
        need, who, use = _need_who_use(forms, f)
        out.append([f["label"], f["key"], need, who, use, f.get("ask") or f.get("hint") or "-"])
    return out


FIELD_HEAD = ["칸", "키", "필요", "누가 채우나", "어디에 쓰이나", "물음 또는 설명"]


def exp_units(forms) -> list:
    """경험 DB의 칸을 단위마다 묶은 것. [(단위 이름, 칸 목록, 덧붙임)]"""
    x = forms.exp
    p, e, pc, v, me = x["project"], x["episode"], x["piece"], x["view"], x["me"]

    def said(part):
        return " ".join(t for t in (part.get("hint", ""), "쓸 때의 물음: " + part["ask"] if part.get("ask") else "") if t)
    return [
        ("프로젝트", p["fields"], "파일 하나가 프로젝트 하나다(경험/P01.json)"),
        ("프로젝트의 한눈에", p["summary"], "경력기술서에 쓰는 줄. 문서에서는 summary 아래에 있다"),
        ("프로젝트에 남은 것(산출물)", p["artifact"]["fields"], "포트폴리오의 재료. 문서에서는 artifacts 의 한 줄이다"),
        ("프로젝트의 기존 문서", p["source"]["fields"], "어느 문서의 어디서 옮겼는지. 문서에서는 sources 의 한 줄이다"),
        ("에피소드", e["fields"], "프로젝트 안의 일화 하나. 자소서 문항 하나에 에피소드 하나를 깊게 쓴다"),
        (e["seed"]["label"], e["seed"]["fields"], said(e["seed"])),
        (e["memo"]["label"], e["memo"]["fields"], said(e["memo"])),
        ("기록", e["record"], "메모를 칸으로 옮긴 것. 문서에서는 record 아래에 있다"),
        ("숫자와 근거", e["number"]["fields"], said(e["number"])),
        (e["ask"]["label"], e["ask"]["fields"], said(e["ask"])),
        (e["followup"]["label"], e["followup"]["fields"], said(e["followup"])),
        (pc["label"], pc["fields"], said(pc)),
        (v["label"], v["fields"], said(v)),
        (me["label"], me["fields"], said(me)),
    ]


def form_exp_md(forms) -> str:
    """방법/양식/경험카드.md: 경험 DB에 무엇을 적는지. 방법/양식/경험.json 에서 만든다."""
    x = forms.exp
    p, e, pc, v, me = x["project"], x["episode"], x["piece"], x["view"], x["me"]
    units = exp_units(forms)
    L = front("경험 카드 양식", "status", "기준", x.get("updated"),
              "경험 DB에 무엇을 적는지 칸마다 적은 문서. 칸의 이름, 꼭·권장·선택, 누가 채우나, 어디에 쓰이나, 물음. "
              "방법/양식/경험.json 에서 도구가 만든다. 손으로 고치지 않는다.", more=[("version", '"%s"' % x.get("version"))])
    L += ["# 경험 카드 양식", "",
          "> 도구가 만든다. 손으로 고치지 않는다. 원본은 [경험.json](경험.json)이다. 양식을 고치려면 그 파일을 고치고 "
          "python3 tools/jaso.py exp form 으로 이 문서를 다시 만든다.", "",
          "이 문서는 \"AI 에이전트 팀이 필요로 하는 데이터가 무엇인가\"에 대한 답이다. 경험 DB의 원본은 경험/P01.json 처럼 "
          "프로젝트마다 파일 하나이고, 글 쓰는 프로그램과 에이전트가 같은 파일을 읽고 쓴다. 경험/P01.md 는 도구가 만드는 읽는 문서다.", "",
          "양식의 판: %s (%s)" % (x.get("version"), x.get("updated")), "",
          "## 한눈에", "",
          "- 단위: 프로젝트(파일 하나) 안에 에피소드가 여럿 있다. 에피소드마다 적는 것은 넷이다: %s · 기록 · 숫자와 근거 · %s. 그 밖의 파일은 둘이다: %s(%s), %s(%s)."
          % (e["memo"]["label"], pc["label"], me["label"], me["file"], v["label"], v["file"]),
          "- 번호: 프로젝트 P01, 에피소드 P01-E1, 숫자 %s1, 남은 것 %s1, 조각 P01-E1-A1, 생각 V01. 도구가 붙이고, 한 번 붙으면 바뀌지 않는다."
          % (e["number"]["id_prefix"], p["artifact"]["id_prefix"]),
          "- 상태: %s. 끝 상태는 사용자만 누른다." % " → ".join(x["states"]),
          "- 끝 상태(%s)가 되려면: %s." % (x["states"][-1], e.get("confirm", "")), ""]
    L += table(["필요", "뜻"], [[n["name"], n.get("meaning", "")] for n in x["needs"]]) + [""]
    whos = []
    for _, fields, _ in units:
        for f in fields:
            if f.get("who") and f["who"] not in whos:
                whos.append(f["who"])
    count = {(w, n): 0 for w in whos for n in forms.needs}
    for _, fields, _ in units:
        for f in fields:
            if (f.get("who"), f.get("need")) in count:
                count[(f["who"], f["need"])] += 1
    L += ["칸의 수(누가 채우나와 필요마다. '%s' 묶음은 누가 채우는지가 양식에 없어 여기서 뺐다)" % me["label"], ""]
    L += table(["누가 채우나"] + forms.needs, [[w] + [str(count[(w, n)]) for n in forms.needs] for w in whos]) + [""]
    L += ["양식 파일의 설명(그대로 옮김)", "", "> " + line(x.get("note")), ""]
    L += ["## 무엇에 쓰이나", "", "칸마다 어디에 쓰이는지를 적어 두었다. 아래는 쓰임마다 그 일에 필요한 칸을 모은 것이다.", ""]
    for u in x["uses"]:
        rows = [[name, f["label"], f.get("need") or "-", f.get("who") or "-"]
                for name, fields, _ in units for f in fields if u["key"] in (f.get("use") or [])]
        L += ["### %s" % u["label"], "", u.get("meaning", ""), ""]
        L += (table(["단위", "칸", "필요", "누가 채우나"], rows) if rows else ["이 쓰임을 적은 칸이 아직 없다."]) + [""]
    mine = [[name, f["label"], f.get("need") or "-", f.get("ask") or f.get("hint") or "-"]
            for name, fields, _ in units for f in fields if f.get("who") == "나"]
    L += ["## 내가 직접 채우는 칸", "", "누가 채우나가 '나'인 칸이다. 나머지는 AI가 메모와 기존 문서에서 옮기거나 도구가 채우고, 사용자는 확인만 한다.", ""]
    L += table(["단위", "칸", "필요", "물음 또는 설명"], mine) + [""]
    L += ["## 칸 (단위마다)", ""]
    for name, fields, hint in units:
        L += ["### " + name, ""] + ([line(hint), ""] if hint else []) + table(FIELD_HEAD, _field_rows(forms, fields)) + [""]
    L += ["### %s의 묶음" % me["label"], "", "묶음마다 쓰는 칸이 조금 다르다.", ""]
    names = {f["key"]: f["label"] for f in me["fields"]}
    L += table(["묶음", "키", "쓰는 칸"], [[lst["label"], lst["key"], ", ".join(names.get(k, k) for k in lst["fields"])] for lst in me["lists"]]) + [""]
    L += ["## 고르는 값", ""]
    L += table(["무엇", "값"], [
        ["상태", " · ".join(x["states"])],
        ["숫자의 확인", " · ".join(e["number"]["checks"])],
        ["숫자를 써도 되나", " · ".join(e["number"]["publics"])],
        ["남은 것을 보여 줘도 되나", " · ".join(p["artifact"]["publics"])],
        ["조각의 칸", " · ".join("%s(%s)" % (s["key"], s["label"]) for s in pc["slots"])],
        ["조각의 길이", " · ".join(pc["lens"])],
        ["조각의 상태", " · ".join(pc["states"])],
        ["문항 유형", "방법/사전/문항유형.json 의 값: " + " · ".join(forms.type_names)],
    ]) + [""]
    L += ["## 조각의 칸과 기록의 칸", "", "조각은 기록을 보면서 사용자가 쓴다. 어느 칸의 조각이 기록의 어느 칸에서 나오는지다.", ""]
    rec = {f["key"]: f["label"] for f in e["record"]}
    L += table(["조각의 칸", "이름", "재료가 되는 기록", "분량"],
               [[s["key"], s["label"], ", ".join(rec.get(k, k) for k in s.get("from") or []), s.get("amount", "")] for s in pc["slots"]]) + [""]
    L += ["## 번호의 무늬", ""]
    L += table(["무엇", "무늬(정규식)"], [[name, TICK + pat + TICK] for name, pat in (
        ("프로젝트", p["id_pattern"]), ("에피소드", e["id_pattern"]), ("조각", pc["id_pattern"]), ("생각", v["id_pattern"]))])
    return done(L)


def form_draft_md(forms) -> str:
    """방법/양식/문항파일.md: 조립본의 칸과 조립 틀. 방법/양식/조립본.json · 조립틀.json 에서 만든다."""
    d, fr = forms.draft, forms.frames
    L = front("문항 파일 양식", "status", "기준", max(str(d.get("updated")), str(fr.get("updated"))),
              "조립본(자소서 문항 하나를 쓰는 파일)의 칸과, 문항 유형마다의 조립 틀. 방법/양식/조립본.json 과 조립틀.json 에서 "
              "도구가 만든다. 손으로 고치지 않는다.", more=[("version", '"%s"' % d.get("version"))])
    L += ["# 문항 파일 양식 (조립본)", "",
          "> 도구가 만든다. 손으로 고치지 않는다. 원본은 [조립본.json](조립본.json)과 [조립틀.json](조립틀.json)이다. "
          "고치려면 그 파일을 고치고 python3 tools/jaso.py exp form 으로 이 문서를 다시 만든다.", "",
          "문항 하나에 파일 하나다. 원본은 작성/<회사>_<공고>/Q1.json 이고, 같은 자리의 Q1.md 는 도구가 만드는 읽는 문서다. "
          "조립본은 칸마다 글이 어디서 왔는지(써 둔 조각인지, 이 문항에서 새로 쓴 글인지)를 남긴다.", "",
          "양식의 판: 조립본 %s (%s), 조립 틀 %s (%s)" % (d.get("version"), d.get("updated"), fr.get("version"), fr.get("updated")), "",
          "양식 파일의 설명(그대로 옮김)", "", "> " + line(d.get("note")), "",
          "## 조립본의 칸", ""]
    L += table(["칸", "키", "필요", "누가 채우나", "설명"], [[f["label"], f["key"], f.get("need") or "-", f.get("who") or "-", f.get("hint") or "-"] for f in d["fields"]]) + [""]
    L += ["## 칸 하나 (slots 의 한 줄)", ""]
    L += table(["칸", "키", "필요", "누가 채우나", "설명"], [[f["label"], f["key"], f.get("need") or "-", f.get("who") or "-", f.get("hint") or "-"] for f in d["slot"]["fields"]]) + [""]
    L += ["## 그 밖의 줄", ""]
    L += table(["무엇", "한 줄에 적는 것"], [["판(versions)", ", ".join(d["version_row"])], ["점검 기록(checks)", ", ".join(d["check_row"])],
                                        ["꼬리질문(followups)", ", ".join(d["followup_row"])]]) + [""]
    L += ["## 완성 글을 잇는 법", "", line(d.get("join")), ""]
    if d.get("confirm"):
        L += ["## 끝 상태(%s)가 되려면" % d["states"][-1], "", line(d.get("confirm")) + ".", ""]
    L += ["## 고르는 값과 이름", ""]
    L += table(["무엇", "값"], [["상태", " · ".join(d["states"])], ["글자 수를 세는 법", " · ".join(d["count_rules"])],
                              ["제한의 단위", " · ".join(d["limit_units"])], ["서류 결과", " · ".join(d["results"])],
                              ["글이 온 곳", " · ".join(d["slot"]["sources"])],
                              ["폴더 이름의 무늬(정규식)", TICK + d["folder_pattern"] + TICK],
                              ["파일 이름의 무늬(정규식)", TICK + d["file_pattern"] + TICK]]) + [""]
    if forms.posting:
        P = d["posting"]
        A = P["analysis"]
        L += ["## %s (작성/<회사>_<공고>/%s)" % (P["label"], P["file"]), "", line(P.get("note")), ""]
        L += table(["칸", "키", "필요", "누가 채우나", "설명"], [[f["label"], f["key"], f.get("need") or "-", f.get("who") or "-", f.get("ask") or f.get("hint") or "-"] for f in P["fields"]]) + [""]
        L += ["### %s의 요건 한 줄" % A["label"], ""]
        L += table(["칸", "키", "필요", "누가 채우나", "설명"], [[f["label"], f["key"], f.get("need") or "-", f.get("who") or "-", f.get("hint") or "-"] for f in A["requirement"]["fields"]]) + [""]
        L += ["- 갈래: " + " · ".join(A["requirement"]["kinds"]), "- 상태: " + " · ".join(A["requirement"]["states"]),
              "- %s: %s, 확신은 %s" % (A["opinion"]["label"], ", ".join(f["label"] for f in A["opinion"]["fields"]), " · ".join(A["opinion"]["confidences"])), ""]
        cx = P.get("context") or {}
        if cx.get("by_role"):
            L += ["### 쓰는 칸 옆에 보이는 것", "", line(cx.get("note")), ""]
            L += table(["칸의 역할", "보이는 것"], [[k, ", ".join(v)] for k, v in cx["by_role"].items()]) + ["", "- 한 칸에 %s줄까지" % cx.get("max"), ""]
    if forms.company:
        C = d["company"]
        L += ["## %s (%s/<회사>/%s)" % (C["label"], C["dir"], C["file"]), "", line(C.get("note")), ""]
        L += table(["칸", "키", "필요", "누가 채우나", "설명"], [[f["label"], f["key"], f.get("need") or "-", f.get("who") or "-", f.get("hint") or "-"] for f in C["fact"]["fields"]]) + [""]
        L += ["- 갈래: " + " · ".join(C["parts"]), "- 확인: " + " · ".join(C["checks"]), ""]
    L += ["## 조립 틀", "", "문항 유형마다 답변의 칸을 어떤 차례와 분량으로 놓는가다. 새 조립본은 문항 유형의 첫 값에 맞는 틀로 빈 칸을 만든다.", "",
          "양식 파일의 설명(그대로 옮김)", "", "> " + line(fr.get("note")), ""]
    source_name = {forms.src_new: "새로 쓴다", forms.src_piece: "써 둔 조각"}
    for f in fr["frames"]:
        L += ["### %s: %s%s" % (f["name"], f.get("label", ""), " (임시 틀)" if f.get("provisional") else ""), "",
              "- 쓰는 문항 유형: " + ", ".join(f.get("types") or []), "- 근거: " + line(f.get("basis")), ""]
        rows = []
        for s in f["slots"]:
            share = s.get("share") or []
            origin = source_name.get(s.get("source"), str(s.get("source"))) + (" %s" % s["piece"] if s.get("piece") else "")
            rows.append(["%s %s" % (s["key"], s.get("label", "")), origin, (s.get("strength") or "-") + (", 안 써도 됨" if s.get("optional") else ""),
                         "%s (%s%%)" % (s.get("amount", "-"), "~".join(str(n) for n in share)) if share else s.get("amount", "-"),
                         s.get("do", "-"), s.get("ask", "-")])
        L += table(["칸", "글이 오는 곳", "얼마나 필요한가", "분량(글자 수에서 차지하는 비율)", "이 칸이 할 일", "쓸 때의 물음"], rows) + [""]
    if fr.get("type_notes"):
        L += ["## 문항 유형마다 덧붙이는 말", ""]
        L += table(["문항 유형", "쓸 때 볼 것", "근거"], [[n.get("type"), n.get("note"), n.get("source")] for n in fr["type_notes"]])
    return done(L)
