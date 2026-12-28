"""새 지원서에 직접 고른 글의 구성과 경험을 함께 저장한다."""

from itertools import count, product

import ai_cards
import application_level
import conflict
from db_common import SAFE_ID_RE, nfc
import decisions
import document_examples
import fact_guard
from http_base import ApiError
import number_check
import private_material
import records
import reference_choice


_TEXT_FIELDS = {
    "kind": "서류 종류",
    "company": "지원처",
    "role": "지원 직무",
    "choice": "참고할 구성",
    "question": "문항",
    "memo": "경험 메모",
    "scene": "집중할 장면",
    "claim": "보여 줄 점",
}
_DOC_NAMES = {"cover": "자기소개서", "resume": "이력서", "portfolio": "포트폴리오"}


def _text(body, key):
    value = body.get(key, "")
    if not isinstance(value, str) or any(c == "\x00" or 0xD800 <= ord(c) <= 0xDFFF for c in value):
        raise ValueError(f"{_TEXT_FIELDS[key]} 칸을 다시 확인해 주세요.")
    value = nfc(value)
    return value if key == "memo" and value.strip() else value.strip()


def _selection(body):
    ids = body.get("source_ids", [])
    versions = body.get("versions", {})
    if (not isinstance(ids, list) or
            not all(isinstance(sid, str) and SAFE_ID_RE.fullmatch(sid) for sid in ids)
            or len(set(ids)) != len(ids)):
        raise ValueError("쓸 경험을 목록에서 한 번씩 골라 주세요.")
    if (not isinstance(versions, dict) or set(versions) != set(ids) or
            not all(isinstance(v, str) and v.strip() for v in versions.values())):
        raise ValueError("고른 경험을 다시 열고 내용이 맞는지 확인해 주세요.")
    return ids, versions


def _selected_sources(db, ids, versions):
    sources = []
    for sid in ids:
        source = db.get_source(sid)
        if not source or source["updated_at"] != versions[sid]:
            raise conflict.ConflictError({}, "고른 경험이 바뀌었어요. 경험 목록을 새로 열고 다시 골라 주세요.")
        if source["kind"] != "experience":
            raise ValueError("직접 겪은 일을 적어 둔 경험 카드에서 골라 주세요.")
        sources.append(source)
    return sources


def _memo_title(db, kind):
    # 경험 제목은 다른 문항과 분석에도 쓰이므로 입력 문구를 옮기지 않는다.
    prefix = f"{_DOC_NAMES[kind]} 메모 "
    with db._connect() as conn:
        used = {row[0] for row in conn.execute(
            "SELECT title FROM sources WHERE kind = 'experience' AND title LIKE ?", (prefix + "%",)
        )}
    for width in count(1):
        for letters in product("가나다라마바사아자차카타파하", repeat=width):
            title = prefix + "".join(letters)
            if title not in used:
                return title


def _create_memo(db, kind, memo):
    # 메모는 경험 카드에서 볼 수 있게 보존하고, 메모 속 수치는 확인 전 상태로 남긴다.
    exact, approximate = fact_guard.numbers(number_check.mask_dates_and_periods(memo))
    values = dict.fromkeys(value + unit if unit and value[-1:].isdigit() else value
                           for (_, unit), value in {**exact, **approximate}.items())
    numbers = [{"value": value, "checked": "확인 필요"} for value in values]
    return db.create_source(kind="experience", title=_memo_title(db, kind), status="draft",
                            blocks={"context": memo}, numbers=numbers)


def _cover_plan(db, sources, scene, claim, *, reviewed):
    lead = sources[0] if sources else {}
    title = ai_cards.sanitize_source_ids_in_text(lead.get("title"), {})
    plan = decisions.validate_plan_scene(
        {"scene": scene or (title if reviewed else ""), "scene_source_id": lead.get("id"), "claim": claim},
        sources,
    )
    scope = private_material.Scope(db, ids=[s["id"] for s in sources], sources=sources)
    clean = records.safe_field(lead.get("numbers") or [])
    if ((reviewed and not plan["scene"])
            or any(clean(text) != text or scope.find(text) for text in (plan["scene"], plan["claim"]))):
        raise ValueError("집중할 장면과 보여 줄 점을 공개할 수 있는 기록을 바탕으로 적어 주세요.")
    # 계획 본문에는 공개할 수 있는 출처 제목만 함께 적는다.
    plan["scene_source_title"] = title if clean(title) == title and not scope.find(title) else ""
    return plan


def start(db, body) -> dict:
    if not isinstance(body, dict):
        raise ValueError("새 글에 넣을 내용을 다시 확인해 주세요.")
    fields = {k: _text(body, k) for k in _TEXT_FIELDS}
    kind = fields["kind"]
    if kind not in _DOC_NAMES:
        raise ValueError("자기소개서, 이력서, 포트폴리오 중 쓸 서류를 골라 주세요.")
    level = application_level.validate(body.get("application_level", ""))
    ids, versions = _selection(body)
    reviewed = body.get("reviewed", False)
    if type(reviewed) is not bool:
        raise ValueError("직접 쓰기 또는 구성 확인 후 시작을 골라 주세요.")
    limit = body.get("limit_chars", 0)
    if type(limit) is not int or not 0 <= limit < 2**63:
        raise ValueError("글자 수 제한은 0 이상인 정수로 적어 주세요.")
    if reviewed and kind == "cover" and not fields["question"]:
        raise ValueError("초안에 답할 자기소개서 문항을 적어 주세요.")
    if reviewed and not (ids or fields["memo"]):
        raise ValueError("직접 겪은 일을 적거나 저장한 경험을 하나 이상 골라 주세요.")

    choice = fields["choice"]
    # 서재 색인을 만드는 동안 DB 쓰기 잠금을 잡지 않는다.
    if kind == "cover":
        choice = reference_choice.clean(choice)
        if choice:
            reference_choice.detail(db, choice.split("@", 1)[0], choice)
    else:
        choice = document_examples.checked_choice(db, kind, choice)

    with db._write_transaction():
        sources = _selected_sources(db, ids, versions)
        if fields["memo"]:
            sources.insert(0, _create_memo(db, kind, fields["memo"]))
        source_ids = [s["id"] for s in sources]
        target = db.create_target(company=fields["company"] or "회사 미정", role=fields["role"],
                                  application_level=level)
        tid = target["id"]
        docs = [o for o in target["outputs"] if o["kind"] == kind]
        if len(docs) != 1:
            raise ApiError(409, "document_unavailable", "새 서류를 준비하지 못했어요. 다시 시작해 주세요.")
        oid = docs[0]["id"]
        if source_ids:
            db.update_target(tid, {"linked_source_ids": source_ids})
            if kind != "cover":
                db._sync_linked_sources_into_docs(tid, False, kind, previous_ids=[])

        content = db.stored_content(oid)
        if choice:
            field = "reference_pick" if kind == "cover" else "document_format"
            content[field] = choice
            db.update_output(oid, {"content": content})
        if kind == "cover":
            content["cited_source_ids"] = source_ids
            if source_ids:
                content["lead_source_id"] = source_ids[0]
            patch = {"content": content, "title": fields["question"], "limit_chars": limit}
            if reviewed or fields["scene"] or fields["claim"]:
                content["cover_plan"] = _cover_plan(db, sources, fields["scene"], fields["claim"], reviewed=reviewed)
            if reviewed:
                patch["reviewed_reference"] = choice or reference_choice.REVIEW_WITHOUT_REFERENCE
            db.update_output(oid, patch)

    return {"target_id": tid, "output_id": oid, "source_ids": source_ids}
