#!/usr/bin/env python3
"""지어낸 보기 자료: 연습용 작업 폴더를 만든다(화면 개발과 시험용).

여기 나오는 회사, 일, 숫자, 글은 모두 지어낸 것이다. 실제 사람의 경험이나 합격 자소서의 문장이 아니다.
도구가 든 작업 폴더(실제 폴더)와, 이미 경험이나 조립본이 있는 폴더에는 만들지 않는다.
합격 글의 숫자와 쓸 때의 안내가 들어오는 자리를 보려고 지어낸 통계(분석/통계.json)와, 그 통계와 지어낸 낱말로 만든
패턴 카드(분석/패턴카드.jsonl)도 만든다. 이미 통계가 있는 폴더에는 둘 다 만들지 않는다.

쓰는 법:
  python3 tools/exp/exp.py --root /tmp/jaso_보기 sample
  python3 tools/writer/server.py --root /tmp/jaso_보기 --port 4175
"""
import datetime
import json

import exp

COMPANY, POSTING = "가나전자", "생산기술 보기"
POSTING_TEXT = ("[생산기술] 측정 기록 관리 (지어낸 공고)\n조직 소개: 생산 라인의 측정 기록을 모으고 이상을 찾는 일을 합니다.\n"
                "지원자격\n- 측정 기록을 정리하고 기준을 세워 본 경험\n- 표 계산 프로그램이나 Python 활용\n우대사항\n- 통계적 공정 관리(SPC) 경험")
MEMO = ("지어낸 메모다. 처음에는 빠진 값이 있어도 평균을 그냥 냈다. 그러다 빠진 값이 절반 가까운 날의 평균이 보고에 그대로 "
        "들어간 것을 봤다.\n그래서 날마다 빠진 비율을 세고, 기준을 넘는 날은 결과를 내지 않기로 했다. 기준은 팀과 정했다.")
PIECES = {
    "ST": "지어낸 공장에서 하루 측정값을 모아 평균을 보고하는 일을 맡았습니다. 그런데 빠진 값이 많은 날에도 평균이 그대로 보고되고 있었습니다.",
    "A": "먼저 날마다 빠진 값의 비율을 세었습니다. 그 비율이 기준을 넘는 날은 결과를 내지 않고 다시 재도록 했습니다.",
    "R": "그 결과 잘못된 보고가 20% 줄었습니다.",
}
QUESTION = "문제를 해결한 경험을 적어 주십시오. (지어낸 문항)"
CLAIM = "빠진 값을 가려내는 기준을 세워 잘못된 보고를 줄인 경험이 있습니다."
# 물음에 하나씩 답한 글과, 그 글을 정해진 양식으로 다듬은 AI 초안(모두 지어낸 것). 초안의 숫자는 답에 있는 것만 쓴다
ANSWERS = {"what": "지어낸 답이다. 2024년 4월, 세 사람이 측정 양식을 저마다 달리 써서 한 장에 모으기 어려웠다.",
           "part": "양식을 하나로 맞추는 일을 맡았다. 두 사람과 같이 했다.",
           "how": "세 양식의 칸을 나란히 적어 겹치는 칸 7개를 골랐다. 그다음 빠지는 칸을 하나씩 물어 정했다.",
           "why": "누구 양식이 맞는지 다투기보다 칸을 견주면 빨리 모일 것 같았다.",
           "after": "한 장에 모으는 시간이 하루 30분에서 10분으로 줄었다. 시계로 일주일 쟀다.",
           "learn": "먼저 견줄 표를 보여 주면 의견이 빨리 모인다."}
ARRANGED = {"one_line": "세 사람의 측정 양식을 겹치는 칸 7개로 맞춰 모으는 시간을 줄였다",
            "situation": "세 사람이 측정 양식을 저마다 달리 써서 한 장에 모으기 어려웠다.",
            "task": "양식을 하나로 맞추는 일을 두 사람과 함께 맡았다.",
            "action": "① 세 양식의 칸을 나란히 적음 ② 겹치는 칸 7개를 고름 ③ 빠지는 칸을 하나씩 물어 정함",
            "why": "누구 양식이 맞는지 다투기보다 칸을 견주는 편이 빨리 모일 것 같았다.",
            "result": "한 장에 모으는 시간이 하루 30분에서 10분으로 줄었다(일주일 잼).",
            "learned": "견줄 표를 먼저 보여 주면 의견이 빨리 모인다.",
            "skills": ["의견 조율", "기준 세우기"],
            "ST": "세 사람이 측정 양식을 저마다 달리 써서, 하루치 기록을 한 장에 모으기 어려웠습니다.",
            "A": "세 양식의 칸을 나란히 적어 겹치는 칸 7개를 고르고, 빠지는 칸은 한 사람씩 물어 정했습니다.",
            "R": "기록을 모으는 시간이 하루 30분에서 10분으로 줄었습니다.",
            "L": "",
            "unsure": ["함께한 두 사람의 역할은 답에 없어서 넣지 않았어요"]}


def _dist(lo, mid, hi, n) -> dict:
    """지어낸 분포. p90 은 흔한 범위의 위쪽 끝에서 그만큼 더 간 값으로 둔다."""
    return {"n": n, "p25": lo, "p50": mid, "p75": hi, "p90": hi + (hi - mid)}


def _ends(words, records) -> list:
    """지어낸 끝맺는 말의 순위. 뒤로 갈수록 그 말을 쓴 글이 적다."""
    return [{"word": w, "count": records + 5 - 2 * i, "records": records - 2 * i, "per_100_sentences": round(12.5 - 3.5 * i, 1)} for i, w in enumerate(words)]


def _group(records, answers, mid, past=60.0) -> dict:
    """묶음 하나의 지어낸 통계. past 는 과거로 끝난 문장의 비율이다(유형마다 다르게 주면 '전체와 다른 점'이 생긴다)."""
    ending = {"과거": past, "현재": 90.0 - past, "다짐": 10.0}
    will = (1.0, 2.0, 4.0, 8.0, 35.0)          # 다짐으로 끝난 문장이 글의 끝에 몰리게 지어냈다
    patterns = {"V01": 3.2, "V02": 2.1, "V03": 1.4}
    return {"records": records, "questions": answers, "small": records < 30,
            "writing": {"chars": dict(_dist(mid - 120, mid, mid + 240, answers), avg=float(mid)), "fill_pct": _dist(88, 96, 99, answers),
                        "sentences_per_question": _dist(8, 11, 14, answers), "paragraphs": _dist(2, 3, 4, answers),
                        "subtitle_pct": 60.0, "subtitle_forms": {"대괄호": 60, "따옴표": 25, "그 밖": 15},
                        "first_ending_pct": {"과거": past - 15.0, "현재": 100.0 - past, "다짐": 15.0}, "number_sentence_pct": 17.0},
            "context": {"head_pct": 26.0, "heads": [{"word": "지어낸잇는말%d" % i, "count": 40 - 5 * i, "per_100_sentences": 4.0 - i} for i in (1, 2, 3)]},
            "polish": {"first_person_pct": 7.0, "ending_run_max": _dist(5, 8, 10, answers), "sent_len": _dist(44, 60, 77, answers * 11), "ending_pct": ending,
                       "patterns_per_1000_chars": patterns, "patterns_count": dict((k, int(v * mid * answers / 1000)) for k, v in patterns.items())},
            "flow": [{"part": i, "ending_pct": dict(ending, **{"다짐": will[i - 1]}), "number_sentence_pct": 25.0 - 2 * i} for i in range(1, 6)],
            "frames": {"first": {"end2": _ends(["지어낸 끝말입니다", "지어낸 끝말이었습니다", "지어낸 끝말했습니다"], 25)},
                       "last": {"end1": _ends(["지어냈습니다", "지어내겠습니다", "지어낸다고", "지어냅니다"], 30),
                                "end2": _ends(["지어낸 다짐입니다", "지어낸 다짐하겠습니다"], 22)}}}


def stats(forms, made_at) -> dict:
    """합격 글의 숫자가 들어오는 자리를 보려고 지어낸 통계(분석/통계.json 의 모양만 같다). 보기 문항의 유형 하나는 끝맺음이 전체와 다르게 지어냈다."""
    types = dict((t, _group(40 + 3 * i, 44 + 3 * i, 640 + 10 * i, past=82.0 if i == 2 else 60.0)) for i, t in enumerate(forms.type_names))
    return {"meta": {"made_at": made_at, "stat_records": 120, "note": "지어낸 숫자다. 실제 분석 결과가 아니다"},
            "groups": {exp.exp_gauge.ALL: {exp.exp_gauge.ALL: _group(120, 300, 680)}, exp.exp_gauge.SET_TYPES: types},
            "pattern_names": {"V01": "지어낸 표현 하나", "V02": "지어낸 표현 둘", "V03": "지어낸 표현 셋"}}


def words(forms, made_at) -> dict:
    """낱말과 어구의 안내가 들어오는 자리를 보려고 지어낸 낱말 통계(분석/낱말.json 의 모양만 같다). 파일로 쓰지 않고 카드를 만들 때만 쓴다."""
    def one(text, records, times, key="word"):
        return {key: text, "count": records + 10, "records": records, "times": times}
    keys = [one("지어낸낱말%d" % i, 44 - 4 * i, round(2.4 - 0.3 * i, 1)) for i in (1, 2, 3)]
    spots = {"first": {"more_common": keys[:2]}, "last": {"more_common": keys[1:]}}
    phrases = {"open": [one("지어낸 여는 말", 30, None, "text"), one("지어낸 다른 여는 말", 24, None, "text")],
               "close": [one("~지어낸 닫는 말", 33, None, "text")], "more_common": [one("~지어낸 어구", 28, 1.8, "text")]}
    whole, by_type = exp.exp_gauge.ALL, exp.exp_gauge.SET_TYPES
    return {"meta": {"made_at": made_at, "note": "지어낸 낱말이다. 실제 분석 결과가 아니다"},
            "keywords": {by_type: dict((t, {"more_common": keys}) for t in forms.type_names)},
            "positions": {whole: spots, by_type: dict((t, spots) for t in forms.type_names)},
            "phrases": {whole: phrases, by_type: dict((t, phrases) for t in forms.type_names)}}


def cards(ws, made_at):
    """쓸 때의 안내가 들어오는 자리를 보려고, 그 폴더의 통계(지어낸 것)로 패턴 카드를 만든다. 실제 조리법(방법/양식/패턴카드.json)을 쓴다."""
    K = exp.exp_gauge.cards_module()
    form = K.load_form(ws.root if (ws.root / K.FORM).exists() else ws.home)
    return K.OUT, K.dumps(K.make(ws.stats(), words(ws.forms, made_at), form))


def make(ws) -> list:
    """보기 자료를 만든다. 만든 원본 파일의 자리를 돌려준다."""
    F = ws.forms
    if ws.root.resolve() == ws.home.resolve():
        raise exp.ExpError("bad", "실제 작업 폴더에는 보기 자료를 만들지 않는다. --root 로 다른 폴더를 준다")
    if ws.project_ids() or ws.draft_keys():
        raise exp.ExpError("bad", "이미 경험이나 조립본이 있는 폴더다. 빈 폴더를 준다")
    e, p = F.exp["episode"], F.exp["project"]
    ok, not_yet = F.checks[0], F.checks[-1]
    usable = F.number_publics[0]
    type_a, type_b = F.type_names[2 % len(F.type_names)], F.type_names[1 % len(F.type_names)]
    got = ws.new_project("지어낸 측정 기록 정리 도구")
    doc = got["doc"]
    doc.update(org="가나다제작소(지어낸 회사)", period_from="2024-03", period_to="2024-08", role="측정 기록 담당(지어낸 역할)",
               team="3명(지어낸 팀)", tools=["Python", "표 계산 프로그램"], confidential="없음", proof=["지어낸 수료증"])
    doc["summary"].update(background="측정 기록이 손으로 적혀 있어 찾기 어려웠다(지어낸 배경).", role="기록을 모으는 도구를 맡았다.")
    doc["artifacts"].append({"what": "지어낸 발표 자료", "where": "보기/발표.pdf", "public": p["artifact"]["publics"][0], "note": ""})
    doc["sources"].append({"doc": "지어낸 이력서", "where": "2쪽", "what": "기간과 역할"})
    doc["episodes"].append({
        "title": "빠진 측정값이 많은 날을 가려내는 기준", "one_line": "빠진 값이 많은 날은 결과를 내지 않게 기준을 세워 잘못된 보고를 줄였다.",
        "types": [type_a, type_b], "skills": ["원인 분석", "기준 세우기"], "tech": ["Python"], "when": "2024-05",
        "my_part": "기준을 세우고 코드를 짠 것은 나, 측정은 팀이 했다.",
        "seed": [{"from": "지어낸 이력서 2쪽", "text": "측정 기록 정리 도구 개발과 운영"}],
        "memos": [{"text": MEMO}],
        "record": {"situation": "하루 측정값 가운데 빠진 값이 많은 날에도 평균이 그대로 보고됐다(지어낸 상황).",
                   "task": "빠진 값이 많은 날을 가려내는 기준을 맡았다.",
                   "action": "빠진 비율을 날마다 세고, 기준을 넘으면 결과를 내지 않게 했다.",
                   "why": "평균만 보면 빠진 값이 가려지기 때문이다.", "result": "잘못된 보고가 20% 줄었다."},
        "numbers": [{"value": "20%", "meaning": "잘못된 보고가 줄어든 비율", "basis": "석 달치 보고를 앞뒤로 견줬다(지어낸 근거).",
                     "checked": ok, "public": usable},
                    {"value": "3명", "meaning": "함께 한 사람", "basis": "", "checked": not_yet, "public": usable}],
        "asks": [{"q": "빠진 값의 기준을 그 값으로 잡은 까닭은 무엇인가요?", "a": "", "done": False},
                 {"q": "결과를 누구에게 보고했나요?", "a": "팀장에게 보고했다(지어낸 답).", "done": True}],
        "followups": [{"q": "기준을 넘는 날은 어떻게 처리했나요?", "a": ""}],
        "pieces": [{"slot": k, "text": t} for k, t in PIECES.items() if k in F.piece_slots]})
    doc["episodes"][0]["answers"] = {"what": "지어낸 답이다. 2024년 5월, 빠진 측정값이 많은 날에도 평균이 그대로 보고됐다.",
                                     "part": "기준을 세우고 코드를 짜는 일을 맡았다(지어낸 답)."}
    # 둘째 에피소드: 물음에 다 답하고 정리를 요청해, AI 초안이 와 있는 모양(받기 · 고쳐서 받기 · 버리기를 눌러 볼 수 있다)
    doc["episodes"].append({"title": "측정 양식을 하나로 맞춘 일", "types": [type_b], "memos": [{"text": "지어낸 메모다. 양식이 사람마다 달랐다."}],
                            "answers": ANSWERS, "arranged": ARRANGED,
                            "arrange": {"state": F.arrange_states[2], "asked": ws.now_stamp(), "made": ws.now_stamp(), "by": "보기용 AI(지어낸 초안)"}})
    with ws._arranging():
        got = ws.save(doc, got["hash"])
    doc = got["doc"]
    made = [got["file"]]
    first = doc["episodes"][0]
    me_doc, h = ws.load("me")
    lists = [lst["key"] for lst in F.exp["me"]["lists"]]
    me_doc[lists[0]].append({"org": "가나다제작소(지어낸 회사)", "period_from": "2024-03", "period_to": "2024-08", "role": "측정 기록 담당",
                             "note": "", "proof": "지어낸 증명서", "checked": not_yet})
    me_doc[lists[1]].append({"org": "지어낸대학교", "period_from": "2020-03", "period_to": "2024-02", "role": "지어낸공학과", "note": "",
                             "proof": "졸업증명서", "checked": ok})
    made.append(ws.save(me_doc, h, "me")["file"])
    views, h = ws.load("views")
    views["views"].append({"title": "기록이 믿을 만해야 그 위의 분석도 믿을 수 있다(지어낸 주장)", "types": [type_b],
                           "memos": [{"text": "지어낸 메모다. 빠진 값을 숨긴 평균을 본 뒤로 그렇게 생각하게 됐다."}],
                           "basis": [{"fact": "지어낸 사실 한 줄", "source": "지어낸 출처", "checked": not_yet}],
                           "episodes": [first["id"]], "text": ""})
    made.append(ws.save(views, h, "views")["file"])
    got = ws.new_draft(COMPANY, POSTING, 1, QUESTION, 700, None, None, [type_a])
    draft = got["doc"]
    draft.update(episodes=[first["id"]], why_episode="문제를 정하고 기준을 세운 과정이 뚜렷하다(지어낸 까닭).", claim="기준을 세워 잘못된 보고를 줄였다")
    pieces = dict((pc["slot"], pc) for pc in first["pieces"])
    for s in draft["slots"]:
        fs = next(x for x in got["frame"]["slots"] if x["key"] == s["key"])
        pc = pieces.get(fs.get("piece")) if fs.get("source") == F.src_piece else None
        if pc and pc["slot"] != "R":
            s.update(source=F.src_piece, piece=pc["id"], piece_updated=pc["updated"], text=pc["text"])
        elif pc:
            s.update(source=F.src_piece, piece=pc["id"], piece_updated=pc["updated"], text=pc["text"] + " 3번의 회의로 기준을 정했습니다.", edited=True)
        elif fs.get("role") == "K1":
            s.update(text=CLAIM)
    made.append(ws.save(draft, got["hash"])["file"])
    made.append(ws.new_draft(COMPANY, POSTING, 2, "지원한 동기를 적어 주십시오. (지어낸 문항)", 500, None, None, None)["file"])
    if F.posting is not None and F.company is not None:          # 공고와 회사 한 장(양식 0.5부터). 마감은 만든 날에서 나흘 뒤
        folder = "%s_%s" % (COMPANY, POSTING)
        due = (ws.clock() + datetime.timedelta(days=4)).strftime("%Y-%m-%d") + " 17:00"
        post, h = ws.load("%s/%s" % (folder, F.posting_stem))
        post.update(company=COMPANY, title=POSTING, deadline=due, url="", text=POSTING_TEXT)
        made.append(ws.save(post, h, "%s/%s" % (folder, F.posting_stem))["file"])
        S = F.req_states
        ws.posting_put(folder, {"org": "생산 라인의 측정 기록을 모으고 이상을 찾는 일(지어낸 조직)", "requirements": [
            {"kind": "자격", "text": "측정 기록을 정리하고 기준을 세워 본 경험", "mine": "빠진 값이 많은 날을 가려내는 기준을 세움(지어낸 근거)",
             "episodes": [first["id"]], "state": S[0], "gap": ""},
            {"kind": "자격", "text": "표 계산 프로그램이나 Python 활용", "mine": "도구와 기술에 Python이 적혀 있음", "episodes": [], "state": S[1],
             "gap": "Python으로 무엇을 했는지 일화에 적기"},
            {"kind": "우대", "text": "통계적 공정 관리(SPC) 경험", "mine": "", "episodes": [], "state": S[2], "gap": "쓰지 않기"}],
            "opinion": {"text": "기준을 세운 일화를 내세우고, SPC는 쓰지 않는 쪽을 권해요(지어낸 의견).", "basis": "있음 1 · 약함 1 · 빈칸 1",
                        "confidence": F.posting["analysis"]["opinion"]["confidences"][1], "changes": "Python으로 한 일을 일화에 적으면 약함이 있음으로"}},
            "보기 자료")
        got = ws.company_put(COMPANY, [
            {"part": F.company["parts"][0], "fact": "가전 부품을 만드는 회사다(지어낸 사실)", "source": "지어낸 사업보고서", "date": "2026-03-15"},
            {"part": F.company["parts"][1], "fact": "공장의 측정 기록을 한곳에 모으는 일을 시작했다(지어낸 사실)", "source": "지어낸 뉴스룸 보도",
             "date": "2026-10-18", "recheck": (ws.clock() + datetime.timedelta(days=30)).strftime("%Y-%m-%d")}], "보기 자료")
        cdoc = got["doc"]
        cdoc["facts"][0]["checked"] = F.fact_checks[0]
        made.append(ws.save(cdoc, got["hash"], "%s/%s" % (F.company_dir, COMPANY))["file"])
    path = ws.root.joinpath(*exp.STATS_FILE.split("/"))
    made_at = ws.clock().astimezone().isoformat(timespec="seconds")
    if not path.exists():
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(stats(F, made_at), ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
        made.append(exp.STATS_FILE)
        file, text = cards(ws, made_at)          # 지어낸 통계를 쓴 폴더에만 만든다(이미 통계가 있던 폴더의 카드는 건드리지 않는다)
        ws.root.joinpath(*file.split("/")).write_text(text, encoding="utf-8")
        made.append(file)
    return made
