"""합격 글과 견주며 직접 적은 경험 한 가지를 기존 카드 끝에 덧붙이거나 새로 만든다."""
import conflict
import experience_choice
import number_check
from http_base import ApiError


def _required(value):
    return isinstance(value, str) and value.strip()


def save(db, tid, oid, body):
    if not isinstance(body, dict):
        raise ValueError("작성한 내용을 확인해 주세요.")
    stamp, target_stamp = body.get("expected_updated_at"), body.get("target_updated_at")
    if not _required(stamp) or not _required(target_stamp):
        raise ValueError("문항을 새로 열고 다시 시도해 주세요.")
    field, text = body.get("field"), _required(body.get("text"))
    sid = body.get("source_id", "")
    if (field not in ("context", "decision", "action", "result_qual", "insight", "summary")
            or not text or len(text) > 2200 or not isinstance(sid, str)):
        raise ValueError("경험을 적을 칸을 고르고 2,200자 안으로 써 주세요.")
    with db._write_transaction():
        output = db.get_output(oid)
        if not output or output.get("target_id") != tid or output.get("kind") != "cover":
            raise ValueError("이 지원서에서 자소서 문항을 골라 주세요.")
        target = db.get_target_detail(tid)
        if not target:
            raise ValueError("지원서를 찾을 수 없어요.")
        conflict.check_document_version(output, stamp)
        conflict.check_expected_updated_at(target, {"expected_updated_at": target_stamp})
        data = output["content"]
        if not data.get("reference_pick") or body.get("reference_pick") != data["reference_pick"]:
            raise ApiError(409, "reference_changed", "합격 글 선택이 바뀌었어요. 지금 문단을 다시 확인해 주세요.")
        ids = list(dict.fromkeys(data.get("cited_source_ids") or []))
        source = None
        if sid:
            source = db.get_source(sid) if sid in ids else None
            if not source or source["kind"] != "experience" or not _required(body.get("source_updated_at")):
                raise ValueError("이 문항에서 고른 경험을 확인해 주세요.")
            conflict.check_expected_updated_at(source, {"expected_updated_at": body["source_updated_at"]})
        title = "" if source else _required(body.get("title"))
        if not source and (not title or len(title) > 120):
            raise ValueError("새 경험의 제목을 120자 안으로 적어 주세요.")

        # 기존 숫자의 확인 상태를 바꾸지 않는다. 새로 쓴 부분만 검사한다.
        numbers, count = number_check.append_unrecorded_card_numbers(
            (source or {}).get("numbers") or [], {"title": title, "blocks": {field: text}})
        if count:
            for row in numbers[-count:]:
                row["meaning"] = "문단 근거로 적은 수치"
        if source:
            before = source["blocks"].get(field) or ""
            if not isinstance(before, str):
                raise ValueError("내 경험에서 이 칸의 내용을 먼저 확인해 주세요.")
            if not (before == text or before.endswith("\n" + text)):
                db.update_source(sid, {"blocks": {field: before + ("\n" if before else "") + text},
                                       "numbers": numbers, "expected_updated_at": body["source_updated_at"]})
        else:
            source = db.create_source(kind="experience", title=title, blocks={field: text}, numbers=numbers)
            sid = source["id"]
            ids.append(sid)
            output = experience_choice.save(db, oid, {
                "target_id": tid, "expected_updated_at": stamp, "target_updated_at": target_stamp,
                "source_ids": ids, "lead_source_id": data.get("lead_source_id") or (sid if len(ids) == 1 else ""),
                "focus_line": data.get("focus_line") or "",
            })
        return {"output": output, "source_id": sid, "pending_numbers": count}
