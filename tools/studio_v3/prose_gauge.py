"""초안이 AI 이전 합격 글의 말투 범위에 드는지 견준다. AI 를 부르지 않고 이 컴퓨터에서 센다.

눈금은 이 컴퓨터의 글 모음(2015~2022년 합격, 모범 글)에서 낸 분포다. 두 쪽 모두로 벗어난 것을 본다: 적게 써도, 많이 써도 멀다.
합격 가능성이나 표절을 말하는 숫자가 아니다.
"""
import re
import statistics

import prose

_PERCENTS = (0, 1, 2.5, 5, 10, 25, 50, 75, 90, 95, 97.5, 99, 100)
PASS = 85  # 사람이 쓴 그때 글은 열에 아홉 넘게 이 위에 있고, 다듬지 않은 AI 글은 대개 이 아래다
_ENOUGH = 200  # 이만큼 있어야 그 문항 유형만의 눈금을 쓴다
_PAST = re.compile(r"[았었했였됐갔왔봤났졌렸꼈혔냈웠켰쳤]습니다[^가-힣]*$")

# (이름, 묶음, 무게, 숫자 모양, 많을 때 할 말, 적을 때 할 말). 할 말이 없으면 그쪽으로 벗어난 것은 알리지 않는다
_ITEMS = (
    ("formal", "words", 3, "%d번", "글말(파악하다, 진행하다, 적극적으로 …)", ""),
    ("ai_total", "words", 3, "%d번", "반복해서 쓴 말(먼저, 다시, 다음 등)", ""),
    ("len_mean", "flow", 2, "%d자", "문장 길이의 평균", "문장 길이의 평균"),
    ("len_spread", "flow", 1, "%d%%", "문장 길이의 들쭉날쭉함", "문장 길이의 들쭉날쭉함"),
    ("link_commas", "marks", 2, "%d개", "이어지는 말 뒤의 쉼표(~하고, ~했지만,)", ""),
    ("commas", "marks", 1, "%d개", "쉼표", "쉼표"),
    ("spaced", "marks", 2, "%d%%", "띄어 쓴 보조용언(해 주었습니다 → 그때는 대개 해주었습니다)", ""),
    ("end_run", "ends", 1, "%d문장", "같은 끝맺음이 이어진 길이", ""),
    ("end_kinds", "ends", 1, "%d%%", "", "끝맺음의 가짓수"),
    ("lessons", "ends", 2, "%d문장", "배운 점을 말하는 문장", ""),
    ("pledges", "ends", 1, "%d문장", "다짐하는 문장", ""),
    ("para", "layout", 1, "%d자", "한 문단의 길이", "한 문단의 길이"),
    ("copy", "layout", 2, "%d곳", "광고 문구 같은 말", ""),
)
_AXES = (("words", "그때 말투"), ("flow", "문장 흐름"), ("marks", "쉼표와 띄어쓰기"), ("ends", "끝맺음"), ("layout", "문단과 표현"))
_PER_1000 = ("formal", "ai_total", "link_commas", "commas")  # 글 길이로 나눠 견주고, 보일 때는 이 글에서 센 수로 말한다

_COPY = re.compile(
    r"앞당기겠|정착시키겠|안착시키겠|책임지겠|선도하겠|온전히|(?:이|두|핵심|바로\s*이)\s*지점|의\s*무게를|의\s*간극|"
    r"(?:문제|핵심|중요한\s*것)는\s*[^.]{2,25}(?:이|가)\s*아니라|단순히\s+[^.]{2,25}(?:이|가)\s*아니라|에\s*머무르지\s*않고|"
    r"(?:순간|끊기면|무너지면|놓치면|흔들리면)[^.?!]{2,45}(?:됩니다|어렵습니다|늦어집니다|없습니다)\.|귀사")

# 글 모음이 없는 설치본에서 쓰는 어림. 재서 낸 값이 아니라 손으로 정한 둥근 값이다
_ROUGH = {
    "ai_total": (0, 0, 0, 0, 0, 1, 2, 4, 6, 7, 8, 10, 30),
    "formal": (0, 2, 3, 4, 6, 10, 15, 20, 25, 28, 31, 35, 60),
    "len_mean": (20, 35, 40, 43, 47, 53, 61, 70, 82, 90, 98, 110, 200), "len_spread": (0, 12, 16, 20, 23, 28, 34, 41, 48, 53, 58, 65, 120),
    "link_commas": (0, 0, 0, 0, 0, 0, 2, 4, 7, 8, 10, 12, 40),
    "commas": (0, 0, 0, 0, 2, 4, 7, 11, 15, 18, 21, 25, 60), "spaced": (0, 0, 0, 0, 0, 0, 0, 20, 70, 100, 100, 100, 100),
    "end_run": (1, 1, 1, 1, 1, 1, 2, 2, 3, 4, 5, 6, 15), "end_kinds": (5, 25, 30, 35, 40, 50, 62, 75, 85, 90, 95, 100, 100),
    "lessons": (0, 0, 0, 0, 0, 0, 0, 1, 2, 3, 3, 4, 10), "pledges": (0, 0, 0, 0, 0, 0, 1, 2, 3, 4, 5, 6, 12),
    "para": (30, 70, 90, 105, 125, 170, 230, 320, 470, 560, 640, 760, 2000), "copy": (0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 1, 1, 10),
}


def measure(text: str, shape: dict = None) -> dict:
    """말투의 수. 셀 문장이 모자라면 빈 것을 돌려준다."""
    shape = shape or prose.shape(text)
    sents = [s for p in shape["paras"] for s in p]
    if len(sents) < 3:
        return {}
    lengths = [s["n"] for s in sents]
    ends = [s["end"] for s in sents]
    total, mean = sum(lengths), statistics.mean(lengths)
    run = longest = 1
    for a, b in zip(ends, ends[1:]):
        run = run + 1 if a == b else 1
        longest = max(longest, run)
    aux = shape["joined"] + shape["spaced"]
    per = 1000 / total
    return {
        "formal": sum(shape["formal"].values()) * per,
        "ai_total": sum(prose.ai_words(text).values()) * per,
        "len_mean": mean,
        "len_spread": statistics.pstdev(lengths) / mean * 100,
        "link_commas": shape["link_commas"] * per,
        "commas": shape["commas"] * per,
        "spaced": shape["spaced"] / aux * 100 if aux >= 2 else None,
        "end_run": longest,
        "end_kinds": len(set(ends)) / len(ends) * 100,
        "lessons": sum(s["role"] == prose.LESSON for s in sents),
        "pledges": sum(s["role"] == prose.PLEDGE for s in sents),
        "para": total / len(shape["paras"]),
        "copy": len(_COPY.findall(text)),
    }


def _table(rows: list) -> dict:
    out = {}
    for name in _ROUGH:
        values = sorted(r[name] for r in rows if r.get(name) is not None)
        if values:
            out[name] = [round(values[min(len(values) - 1, int(p / 100 * len(values)))], 2) for p in _PERCENTS]
    return out


def scale_from(measured: list) -> dict:
    """글 모음의 [(문항 유형들, 말투의 수)] 에서 눈금을 낸다. 유형마다 넉넉하면 그 유형의 눈금도 따로 둔다."""
    rows = [m for _, m in measured if m]
    if len(rows) < _ENOUGH:
        return {}
    by_type = {}
    for qtypes, m in measured:
        if m and qtypes:
            by_type.setdefault(qtypes[0], []).append(m)
    return {"count": len(rows), "all": _table(rows), "types": {q: _table(r) for q, r in by_type.items() if len(r) >= _ENOUGH}}


def _below(table: list, value: float) -> float:
    """이 값 아래에 있는 사람 글의 몫(%)."""
    if value <= table[0]:
        return 0.0
    for (p0, a), (p1, b) in zip(zip(_PERCENTS, table), list(zip(_PERCENTS, table))[1:]):
        if value <= b:
            return p0 if b == a else p0 + (p1 - p0) * (value - a) / (b - a)
    return 100.0


def _position(table: list, value: float) -> tuple:
    """(범위 안이면 1, 끝으로 갈수록 0, 어느 쪽인가). 사람 글 열에 여덟이 드는 범위는 모두 1 이다."""
    low, high = _below(table, value), _below(table, value)
    if value in table:  # 같은 값이 여럿이면(0번, 1문장 …) 그 값까지 넣어 센다
        same = [p for p, v in zip(_PERCENTS, table) if v == value]
        low, high = same[-1], same[0]
    tail, side = min((low, "적음"), (100 - high, "많음"))
    return min(1.0, tail / 10), side


def _shown(name: str, value: float, shape: dict) -> float:
    """글 길이로 나눈 값을 이 글에서 센 수로 되돌린다."""
    return value * sum(s["n"] for p in shape["paras"] for s in p) / 1000 if name in _PER_1000 else value


def report(text: str, qtypes: list = None, scale: dict = None) -> dict:
    """초안 카드에 싣는 견주기. 견줄 만한 글이 아니면 None."""
    shape = prose.shape(text)
    values = measure(text, shape)
    if not values or len(prose.HANGUL.findall(text)) < 100:
        return None
    scale = scale or {}
    table = dict(scale.get("all") or _ROUGH)
    table.update((scale.get("types") or {}).get((qtypes or [""])[0]) or {})
    count = int(scale.get("count") or 0)
    whose = "그때 합격 글은 열에 아홉이" if count else "어림한 보통은"
    got = {a: [0.0, 0.0, []] for a, _ in _AXES}
    gaps = []
    for name, axis, weight, form, many, few in _ITEMS:
        value = values.get(name)
        if value is None or name not in table:
            continue
        inside, side = _position(table[name], value)
        label = many if side == "많음" else few
        if not label:  # 이쪽으로 벗어난 것은 흠이 아니다
            inside = 1.0
        box = got[axis]
        box[0] += weight * inside
        box[1] += weight
        if inside < 0.5:
            low, high = (_shown(name, table[name][i], shape) for i in (4, 8))
            typical = ("%s 안쪽이에요" % (form % high)) if side == "많음" else ("%s보다 많아요" % (form % low))
            gaps.append((weight * (1 - inside), "%s: 이 글은 %s, %s %s." % (label, form % round(_shown(name, value, shape), 1), whose, typical)))
            box[2].append("%s %s" % (label.split("(")[0], side))
    total = sum(b[1] for b in got.values())
    score = round(100 * sum(b[0] for b in got.values()) / total) if total else 0
    return {
        "score": score,
        "passed": score >= PASS,
        "display_label": "AI 이전 합격 글과 말투 견주기" if count else "말투 살펴보기(어림)",
        "status_label": ("그때 글의 범위 안" if count else "보통 범위 안") if score >= PASS else "다듬어 볼 점 있음",
        "disclaimer": ("2015~2022년 합격 글 %s편의 말투와 견준 참고 수치예요." % format(count, ",") if count
                       else "손으로 정한 어림과 견준 참고 수치예요.") + " 합격 가능성이나 표절을 말하는 숫자가 아니에요.",
        "axes": [{"id": a, "label": label, "score": round(got[a][0] * 100 / total), "max": round(got[a][1] * 100 / total),
                  "note": " · ".join(got[a][2]) or "범위 안"} for a, label in _AXES if got[a][1]],
        "gaps": [g for _, g in sorted(gaps, key=lambda g: -g[0])],
    }
