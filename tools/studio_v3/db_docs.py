"""연결한 소스를 서류에 맞추기와 서류를 읽을 때의 모양(CareerDB 의 메서드 묶음)."""
import copy
import json
import re

import placeholders
import records
import reply_shapes as v3_reply_shapes
import resume_layout
from db_common import _safe_json_loads

def _clean_export_note(text: str) -> str:
    """이관 메모에 섞여 있는 내부 확인 문구를 서류 자동 조립 텍스트에서 걷어낸다."""
    s = str(text or "").strip()
    if not s:
        return ""
    s = re.sub(r"\s*\((?:이쪽은 문서에 숫자가 없다|이 숫자는 이력서에만 있다|확인 필요[^)]*)\)\.?", "", s)
    return s.strip()


def _saved_slide(slide):
    saved = slide.get("unavailable_slide")
    if not isinstance(saved, dict):
        return slide
    return dict(saved, **{k: v for k, v in slide.items() if k not in ("unavailable_slide", "unavailable_link")})


class DocsMixin:
    """서류 맞추기와 읽을 때의 모양."""

    def read_resume_link_scope(self, tid):
        """연결과 연결 경로를 같은 SQLite 스냅샷에서 읽는다."""
        with self._connect() as conn:
            row = conn.execute(
                "SELECT targets.linked_source_ids_json, settings.value_json FROM targets "
                "LEFT JOIN settings ON settings.key = ? WHERE targets.id = ?",
                ("resume_focus_links:" + tid, tid),
            ).fetchone()
        if not row:
            return [], set()
        linked = resume_layout.source_ids(_safe_json_loads(row[0], []))
        scoped = set(resume_layout.source_ids(json.loads(row[1]))) if row[1] else set()
        return linked, scoped

    def save_resume_focus_links(self, tid, ids):
        key = "resume_focus_links:" + tid
        with self._connect() as conn:
            if ids:
                conn.execute("INSERT INTO settings(key, value_json) VALUES(?, ?) "
                             "ON CONFLICT(key) DO UPDATE SET value_json = excluded.value_json",
                             (key, json.dumps(sorted(ids))))
            else:
                conn.execute("DELETE FROM settings WHERE key = ?", (key,))

    def _default_source_slide(self, s: dict) -> dict:
        # 원문에서 자동으로 옮기는 문장에는 사용자가 확인하고 공개한 숫자만 나간다.
        # 인쇄하는 쪽에서 장을 나누므로 원본을 보이지 않게 잘라 두지 않는다.
        clean = records.safe_field(s.get("numbers") or [])
        b = {key: clean(_clean_export_note(value), sentences=True)
             for key, value in s["blocks"].items() if key != "raw_text" and isinstance(value, str)}
        metric = b.get("result_metric") or b.get("result_qual") or ""
        if not metric:
            verified_nums = [
                "%s (%s)" % (n["value"], meaning) if (meaning := clean(n.get("meaning"))) else n["value"]
                for n in (s.get("numbers") or [])
                if n.get("checked") == "확인됨" and n.get("public") == "그대로 써도 됨" and clean(n.get("value"))
            ]
            if verified_nums:
                metric = ", ".join(verified_nums[:3])
        ctx = _clean_export_note(b.get("context") or "")
        act = _clean_export_note(b.get("action") or "")
        dec = _clean_export_note(b.get("decision") or "")
        summ = _clean_export_note(b.get("summary") or "")
        ins = _clean_export_note(b.get("insight") or "")

        # 포트폴리오 슬라이드에서는 상단 metric 박스에 성과를 이미 보여 주므로 불릿 중복을 피한다
        slide_blts = []
        if ctx:
            slide_blts.append("문제: " + ctx)
        if act:
            slide_blts.append("실행: " + act)
        if ins:
            slide_blts.append("인사이트: " + ins)
        if not slide_blts and summ:
            slide_blts.append(summ)

        img_att = next((a for a in s["attachments"] if a.get("is_image")), None)
        slide = {
            "id": "s-" + s["id"],
            "kind": "project",
            "source_id": s["id"],
            "title": placeholders.source_title(s["title"]),
            "subtitle": summ or s["org"] or "",
            "tags": s["tags"][:5],
            "bullets": slide_blts[:3],
            "metric": metric,
            "decision": dec,
            "image_url": img_att["url"] if img_att else "",
            "image_caption": "",  # 첨부 파일명은 설명이나 제출 문구가 아니다.
        }
        if placeholders.is_empty_slide(slide):
            slide["auto_empty"] = True          # 아직 손대지 않은 빈 슬라이드. 경험을 채우면 읽을 때 들어온다
        return slide

    def _shaped(self, kind: str, out: dict) -> dict:
        """내보낼 서류 하나. 틀린 모양의 칸은 비우고 무엇을 비웠는지 shape_notice 에 적는다."""
        content, lost = v3_reply_shapes.stored(kind, out["content"])
        out["content"] = self._present_content(kind, content, out["target_id"])
        if kind == "resume":
            linked, scoped = self.read_resume_link_scope(out["target_id"])
            visible = resume_layout.filter_linked(linked, scoped, content)
            out["resume_linked_source_ids"] = visible
            if "source_link_snapshot" not in content:
                # 구판 인쇄와 같은 공개 조건을 적용한다. 편집을 시작하기 전에는 저장된 칸을 만들지 않는다.
                bullets = content.get("bullets_by_source") or {}
                excluded = set(content.get("excluded_source_ids") or [])
                legacy = {}
                for sid in visible:
                    if sid in bullets or sid in excluded:
                        continue
                    source = self.get_source(sid)
                    if source and source["kind"] != "credential":
                        legacy[sid] = resume_layout.legacy_bullets(source)
                if legacy:
                    out["legacy_bullets_by_source"] = legacy
        if lost:
            out["shape_notice"] = lost
        return out

    def _as_stored(self, table: str, column: str, row_id: str, fallback):
        """저장된 JSON 그대로. 되돌리기 · 휴지통은 맞춰 읽은 것이 아니라 이것을 남긴다."""
        with self._connect() as conn:
            r = conn.execute("SELECT %s FROM %s WHERE id = ?" % (column, table), (row_id,)).fetchone()
        return _safe_json_loads(r[0], fallback) if r else fallback

    def stored_intel(self, tid: str):
        return self._as_stored("targets", "intel_json", tid, None)

    def stored_content(self, oid: str) -> dict:
        return self._as_stored("outputs", "content_json", oid, {})

    def as_stored(self, out: dict) -> dict:
        """서류 하나를 저장된 내용으로 바꿔 돌려준다."""
        rest = {k: v for k, v in out.items() if k != "shape_notice"}
        stored = self.stored_content(out["id"])
        if out["kind"] == "portfolio" and isinstance(stored, dict):
            # 이전 장을 되돌려도 그 뒤에 끊은 연결이 공개 쪽에서 다시 살아나지 않게 한다.
            tid = out["target_id"]
            linked, _ = self.read_resume_link_scope(tid)
            slides = stored.get("slides")
            refs = set()
            if isinstance(slides, list):
                refs = {sid for slide in slides if isinstance(slide, dict)
                        if isinstance(sid := _saved_slide(slide).get("source_id"), str)}
            held = resume_layout.disconnected_sources(stored, tid, linked)
            associated = sorted(refs.intersection(set(linked) | held))
            if associated:
                stored = dict(stored, source_link_snapshot={"target_id": tid, "ids": associated})
        return dict(rest, content=stored)

    def _present_content(self, kind: str, content, tid: str):
        """저장된 서류 내용을 내보낼 모양으로. 저장된 행은 건드리지 않는다(placeholders.py)."""
        if not isinstance(content, dict):
            return content
        if kind == "resume":
            linked, _ = self.read_resume_link_scope(tid)
            removed = resume_layout.disconnected_sources(content, tid, linked)
            resume_layout.retain_unlinked_rows(content, removed)
            placeholders.clean_resume(content)
            if resume_layout.legacy_titles(self, content):
                layout = resume_layout.build(self, {"id": tid, "linked_source_ids": linked}, content)
                content["summary"] = layout.summary
                if layout.auto_skills and "auto_skills" not in content:
                    content["auto_skills"] = layout.auto_skills
            return content
        if kind != "portfolio":
            return content
        excluded = set(resume_layout.source_ids(content.get("excluded_source_ids")))
        slides = content.get("slides") or []
        linked = []
        if "source_link_snapshot" in content or any(isinstance(s, dict) and s.get("unavailable_link") for s in slides):
            linked, _ = self.read_resume_link_scope(tid)
        disconnected = resume_layout.disconnected_sources(content, tid, linked)
        content.pop("source_link_snapshot", None)
        for index, slide in enumerate(slides):
            if not isinstance(slide, dict):
                continue
            saved = _saved_slide(slide)
            sid = saved.get("source_id")
            if (saved.get("kind") or "project") != "project" or not isinstance(sid, str) or not sid:
                continue
            source = self.get_source(sid)
            unlinked = sid in disconnected or (slide.get("unavailable_link") and sid not in linked)
            if unlinked or sid in excluded or not source or source.get("kind") == "credential":
                # 첫인상 읽기는 저장본과 표시본의 같은 위치를 비교한다. 본문 없는 자리만 남겨 비교 순서를 지킨다.
                hidden = {"id": slide.get("id"), "kind": "project", "unavailable_slide": copy.deepcopy(saved)}
                if unlinked:
                    hidden["unavailable_link"] = True
                slides[index] = hidden
            elif saved is not slide:
                slides[index] = dict(saved)
        placeholders.clean_portfolio(content)
        for sl in content.get("slides") or []:
            if not isinstance(sl, dict) or sl.get("kind") != "project":
                continue
            auto = sl.get("auto_empty") and placeholders.is_empty_slide(sl)
            if not auto:
                sl.pop("auto_empty", None)       # 한 번 손댄 슬라이드는 비워도 다시 채우지 않는다
                if sl.get("title"):
                    continue
            source = self.get_source(str(sl.get("source_id") or ""))
            if not source:
                continue
            fresh = self._default_source_slide(source)
            sl["title"] = sl.get("title") or fresh["title"]
            if auto and not placeholders.is_empty_slide(fresh):
                for key in ("bullets", "metric", "decision"):
                    sl[key] = fresh[key]
                if sl.get("subtitle") in ("", None, source["org"]):
                    sl["subtitle"] = fresh["subtitle"]
                sl["image_url"] = sl.get("image_url") or fresh["image_url"]
                sl["image_caption"] = sl.get("image_caption") or fresh["image_caption"]
                sl.pop("auto_empty", None)
        return content

    def _known_resume_titles(self, summary_titles):
        with self._connect() as conn:
            return {r[0] for r in conn.execute(
                "SELECT DISTINCT title FROM sources WHERE instr(?, ' · ' || title || ' · ') > 0",
                (" · " + summary_titles + " · ",),
            )}

    def _sync_resume(self, det, existing, picked, force_reset, previous_ids, backups, *, seed_new=True):
        tid = det["id"]
        stored = self.stored_content(existing["id"]) if existing else {}
        rc = dict(stored) if isinstance(stored, dict) else {}
        linked, scoped = self.read_resume_link_scope(tid)
        snapshot = rc.get("source_link_snapshot")
        if previous_ids is None:
            # 연결 전 목록이 없으면 이 지원처의 마지막 동기화 기록만 쓴다.
            previous_ids = (resume_layout.source_ids(snapshot.get("ids"))
                            if isinstance(snapshot, dict) and snapshot.get("target_id") == tid else linked)
        removed = set(previous_ids) - set(linked)
        removed.update(resume_layout.disconnected_sources(rc, tid, linked))
        previous_rows = rc.get("bullets_by_source")
        order = resume_layout.source_ids(rc.get("source_order"))
        if not seed_new:
            own = set(order) | set(resume_layout.source_ids(rc.get("excluded_source_ids")))
            if isinstance(previous_rows, dict):
                own.update(previous_rows)
            if isinstance(lead := rc.get("lead_source_id"), str):
                own.add(lead)
            removed &= own
        resume_layout.retain_unlinked_rows(rc, removed, missing=seed_new)
        retained = resume_layout.unlinked_bullets(rc)
        previous_or_private = set(previous_ids) | scoped
        restored = {s["id"]: retained.pop(s["id"]) for s in picked
                    if s["id"] in retained and s["id"] not in previous_or_private}
        resume_layout.save_unlinked_bullets(rc, retained)
        available = set(resume_layout.linked_for_resume(self, det, rc))
        picked = [source for source in picked if source["id"] in available]
        picked_ids = [source["id"] for source in picked]
        level = det.get("application_level", "")
        excluded = set(resume_layout.source_ids(rc.get("excluded_source_ids")))
        new_ids = (set(picked_ids) - set(previous_ids)) if seed_new else set(restored)
        next_snapshot = {"target_id": tid, "ids": linked}

        if not existing or force_reset:
            if existing:
                import doc_reset
                backups["resume"] = doc_reset.archive_before_reset(self, tid, "resume", existing)
            co = placeholders.company(det["company"])
            head_base = " ".join(x for x in (co, det["role"], "지원") if x) if co else ""
            # 프로필의 관심 직무가 이번 공고와 다를 수 있다. 사용자가 적은 제목은 경험 재구성에도 보존한다.
            headline = rc.get("headline") if existing else None
            summary = rc.get("summary")
            if not isinstance(summary, str) or resume_layout.legacy_titles(self, rc):
                summary = ""
            tags = list(dict.fromkeys(t for s in picked if s["id"] not in excluded
                                      for t in resume_layout.source_tags(s)))[:14]
            resume_content = {key: rc[key] for key in ("lead_source_id", "source_order", "excluded_source_ids", "focus_line") if key in rc}
            resume_content.update(
                headline=headline if isinstance(headline, str) else head_base,
                summary=summary, skills=tags, auto_skills=tags, source_link_snapshot=next_snapshot,
                bullets_by_source={s["id"]: resume_layout.seed_bullets(s, level) for s in picked},
            )
            resume_layout.save_unlinked_bullets(resume_content, retained)
            if existing:
                self.update_output(existing["id"], {"content": resume_content})
            else:
                self.create_output(tid, "resume", "맞춤 이력서", content=resume_content)
            return

        if not (new_ids or removed):
            return
        legacy = bool(resume_layout.legacy_titles(self, rc))
        if legacy:
            next_snapshot["legacy_summary"] = True
        old_bmap = rc.get("bullets_by_source")
        new_bmap = dict(old_bmap) if isinstance(old_bmap, dict) else {}
        lead = rc.get("lead_source_id")
        previously_linked = resume_layout.source_ids(snapshot.get("ids")) if isinstance(snapshot, dict) else []
        if isinstance(lead, str) and lead in new_ids and (lead in previously_linked or (lead not in new_bmap and lead not in order)):
            rc.pop("lead_source_id", None)
        for sid, lines in restored.items():
            if lines is not None:
                new_bmap[sid] = lines
        resume_layout.save_unlinked_bullets(rc, retained)
        old_skills = rc.get("skills")
        skills = list(old_skills) if isinstance(old_skills, list) else []
        auto_skills = resume_layout.source_ids(rc.get("auto_skills"))
        if legacy and "auto_skills" not in rc:
            previous_sources = (self.get_source(sid) for sid in previous_ids)
            old_tags = list(dict.fromkeys(t for s in previous_sources if s for t in resume_layout.source_tags(s)))[:14]
            if skills == old_tags:
                auto_skills = old_tags
        kept_tags = {t for s in picked if s["id"] not in new_ids for t in resume_layout.source_tags(s)}
        for s in picked:
            sid = s["id"]
            if sid not in new_ids:
                continue
            if sid not in new_bmap and sid not in restored:
                new_bmap[sid] = resume_layout.seed_bullets(s, level)
            if sid not in excluded:
                for tag in resume_layout.source_tags(s):
                    if tag not in skills and tag not in auto_skills and tag not in kept_tags:
                        skills.append(tag)
                        auto_skills.append(tag)
        rc["bullets_by_source"] = new_bmap
        rc["skills"] = skills
        rc["auto_skills"] = auto_skills
        rc["source_link_snapshot"] = next_snapshot
        self.update_output(existing["id"], {"content": rc})

    def _sync_portfolio_links(self, existing, picked, linked, previous, removed, *, seed_new):
        stored = self.stored_content(existing["id"])
        if not isinstance(stored, dict) or not isinstance(stored.get("slides"), list):
            return
        pc = dict(stored)
        tid = existing["target_id"]
        removed = removed | resume_layout.disconnected_sources(pc, tid, linked)
        saved = pc.get("unlinked_slides_by_source")
        retained = dict(saved) if isinstance(saved, dict) else {}
        # 연결해 두고 사용자가 직접 뺀 장은 빈 목록으로 기록해 재연결 시 자동으로 만들지 않는다.
        detached = {sid: [] for sid in sorted(removed)} if seed_new else {}
        active = []
        for slide in pc["slides"]:
            if isinstance(slide, dict):
                source_slide = _saved_slide(slide)
                sid = source_slide.get("source_id")
                if (source_slide.get("kind") or "project") == "project" and isinstance(sid, str) and sid in removed:
                    detached.setdefault(sid, []).append(slide)
                    continue
            active.append(slide)
        retained.update(detached)
        present = {sid for slide in active if isinstance(slide, dict)
                   if isinstance(sid := _saved_slide(slide).get("source_id"), str)}
        additions = []
        for source in picked:
            sid = source["id"]
            if sid in previous:
                continue
            if sid in retained:
                saved_slides = retained.pop(sid)
                if sid not in present and isinstance(saved_slides, list):
                    additions.extend(saved_slides)
            elif seed_new and sid not in present:
                additions.append(self._default_source_slide(source))
        index = len(active)
        while index and isinstance(active[index - 1], dict) and active[index - 1].get("kind") == "closing":
            index -= 1
        pc["slides"] = active[:index] + additions + active[index:]
        if retained:
            pc["unlinked_slides_by_source"] = retained
        else:
            pc.pop("unlinked_slides_by_source", None)
        if pc != stored:
            self.update_output(existing["id"], {"content": pc})

    def _rebuild_auto_resume_and_portfolio(self, tid: str) -> None:
        self.sync_linked_sources_into_docs(tid, force_reset=True)

    def sync_linked_sources_into_docs(self, tid: str, force_reset: bool = False, scope: str = "all", *,
                                      expected_updated_at=None) -> dict:
        """연결된 소스 목록이 바뀌었을 때 사용자가 수정한 이력서·포트폴리오 내용을 보존하면서
        새로 추가된 소스는 보태고 빠진 소스만 정리한다(force_reset=True 일 때만 초기화).
        scope='resume' | 'portfolio' | 'all' 로 범위를 나눌 수 있으며, 초기화 전 사본을 휴지통에 남긴다."""
        with self._write_transaction():
            if expected_updated_at is not None:
                import conflict
                if scope not in ("resume", "portfolio"):
                    raise ValueError("교체할 서류를 하나 골라 주세요.")
                outputs = (self.get_target_detail(tid) or {}).get("outputs", [])
                conflict.check_document_version(next((o for o in outputs if o["kind"] == scope), None),
                                                expected_updated_at)
            return self._sync_linked_sources_into_docs(tid, force_reset, scope)

    def _sync_linked_sources_into_docs(self, tid: str, force_reset: bool, scope: str, *, previous_ids=None) -> dict:
        import doc_reset as v3_doc_reset

        norm_scope = v3_doc_reset.normalize_scope(scope)
        det = self.get_target_detail(tid)
        if not det:
            return {}
        picked_ids = list(dict.fromkeys(sid for sid in (det["linked_source_ids"] or []) if isinstance(sid, str)))
        picked = [self.get_source(sid) for sid in picked_ids]
        picked = [s for s in picked if s and s.get("kind") != "credential"]
        previous = set(picked_ids if previous_ids is None else previous_ids)
        removed = previous - set(picked_ids)
        backups = {}

        if norm_scope in ("all", "resume"):
            resumes = [o for o in det["outputs"] if o["kind"] == "resume"]
            self._sync_resume(det, resumes[0] if resumes else None, picked, force_reset, previous_ids, backups)
            if not force_reset and previous_ids is not None:
                for sibling in resumes[1:]:
                    self._sync_resume(det, sibling, picked, False, previous_ids, backups, seed_new=False)

        if norm_scope in ("all", "portfolio"):
            _, private_links = self.read_resume_link_scope(tid)
            portfolio_sources = [s for s in picked if s["id"] not in private_links]
            portfolios = [o for o in det["outputs"] if o["kind"] == "portfolio"]
            existing_port = portfolios[0] if portfolios else None
            if not existing_port or force_reset:
                if force_reset and existing_port:
                    backups["portfolio"] = v3_doc_reset.archive_before_reset(self, tid, "portfolio", existing_port)
                co = placeholders.company(det["company"])
                cover_title = " ".join(x for x in (co, det["role"] if co else "", "포트폴리오") if x)
                tags = list(dict.fromkeys(t for s in portfolio_sources for t in s["tags"]))
                slides = [
                    {
                        "id": "s-cover",
                        "kind": "cover",
                        "title": cover_title,
                        "subtitle": "",  # 이름은 출력 시 프로필에서 불러온다. 표지에 개인정보를 복제하지 않는다.
                        "tags": tags[:6],
                        "bullets": [],
                        "metric": "",
                        "decision": "",
                        "image_url": "",
                        "image_caption": "",
                    }
                ]
                slides.extend(self._default_source_slide(s) for s in portfolio_sources)
                slides.append({
                    "id": "s-closing",
                    "kind": "closing",
                    "title": "감사합니다",
                    "subtitle": "",             # 마무리 한 줄은 사용자가 쓴다. 프로그램이 다짐을 지어 넣지 않는다
                    "tags": [],
                    "bullets": [],
                    "metric": "",
                    "decision": "",
                    "image_url": "",
                    "image_caption": "",
                })
                port_content = {
                    "title": "%s 지원 포트폴리오" % co if co else "",
                    "subtitle": det["role"],
                    "theme": "accent-navy",
                    "slides": slides,
                }
                if existing_port:
                    self.update_output(existing_port["id"], {"content": port_content})
                else:
                    self.create_output(tid, "portfolio", "16:9 포트폴리오", content=port_content)
            else:
                for i, deck in enumerate(portfolios):
                    self._sync_portfolio_links(deck, portfolio_sources, picked_ids, previous, removed, seed_new=(i == 0))

        return backups
