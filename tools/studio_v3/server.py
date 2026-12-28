#!/usr/bin/env python3
"""커리어 스튜디오 v5 로컬 서버 (단일 SQLite DB career_db + 실시간 SSE 스트리밍 + 네이티브 Mac 앱)."""
import argparse
import http.server
import os
import pathlib
import secrets
import shutil
import signal
import sqlite3
import subprocess
import sys
import threading
import time

HERE = pathlib.Path(__file__).resolve().parent
ROOT = HERE.parents[1]
for _p in (ROOT / "tools", ROOT / "tools" / "exp", ROOT / "tools" / "studio", HERE):
    if str(_p) not in sys.path:
        sys.path.insert(0, str(_p))

import ai as v3_ai  # noqa: E402
from ai_run import prompt as ai_prompt  # noqa: E402
from ai_run import request as ai_request  # noqa: E402
from ai_run import sse as ai_sse  # noqa: E402
from ai_run import worker as ai_worker  # noqa: E402
from autobackup import StudioAutoBackup  # noqa: E402
import backup  # noqa: E402  되돌리다 꺼진 자료를 켤 때 되살린다
import bg_runs as v3_bg_runs  # noqa: E402
import db as v3_db  # noqa: E402
import damaged as v3_damaged  # noqa: E402
from extract import _extract_source_attachments_text, _extract_uploaded_text  # noqa: E402,F401  (시험·outbound 가 server 이름으로 부른다)
from http_base import HOST, SERVER_NAME, BaseStudioHandler  # noqa: E402
import localweb  # noqa: E402
import prose_bank  # noqa: E402
import outbound as v3_outbound  # noqa: E402
import style_corpus  # noqa: E402
import routes  # noqa: E402
import number_check as v3_numbers  # noqa: E402,F401  (시험이 server 이름으로 본다)
import log_util as v3_log  # noqa: E402
import vault  # noqa: E402


class StorageError(RuntimeError):
    """자료 폴더(career_db/)를 만들거나 열지 못했을 때. 포트 오류와 가른다."""

    def __init__(self, message, permission: bool = True):
        super().__init__(message)
        self.permission = permission            # 권한 · 자리 문제일 때만 폴더 권한을 보라고 한다

    def explain(self) -> str:
        if not self.permission:
            return str(self)
        return "자료 폴더에 쓸 수 없어요: %s. 쓰기 가능한 폴더를 --root 로 주거나 폴더 권한을 확인해 주세요." % self


def _check_storage_writable(root: pathlib.Path) -> None:
    """서버를 띄우기 전에 자료 폴더와 PID 자리에 쓸 수 있는지 미리 확인한다(--bg 오안내 방지)."""
    root_p = pathlib.Path(root).resolve()
    try:
        db_dir = root_p / "career_db"
        db_dir.mkdir(parents=True, exist_ok=True)
        probe = db_dir / (".write_probe_%s" % secrets.token_hex(4))
        probe.write_bytes(b"ok")
        probe.unlink(missing_ok=True)
    except OSError as e:
        raise StorageError("%s (%s)" % (root_p, getattr(e, "strerror", None) or e)) from e


def default_data_root(env=None, create: bool = True) -> pathlib.Path:
    """스튜디오 자료를 둘 기본 자리(tools/studio_v3/db.py 의 default_root 와 한곳에서 맞춘다)."""
    if vault.is_installed(ROOT) and create:
        vault.ensure(ROOT, env=env)
    return v3_db.default_root(ROOT, env=env)


def _overlap_root(db: v3_db.CareerDB) -> pathlib.Path:
    """겹침 검사가 읽을 합격 글과 색인 캐시의 자리.

    - 자료 폴더(db.root) 안에 모범/정리/ 가 있으면 그대로 쓴다(주인 폴더 · 연습 폴더).
    - 나눠 준 묶음처럼 모범/정리/ 는 엔진 폴더(ROOT)에만 있고 자료 폴더는 금고일 때는,
      금고 안 캐시 폴더(db.cache_dir/overlap_stage)를 거점으로 삼아 엔진 폴더에는 아무것도 쓰지 않는다.
    """
    import style_pack
    installed = style_pack.installed_root(db)
    if installed is not None and style_corpus._resolve_corpus_paths(db)[0] == installed / style_pack.LK_MEMBER:
        return installed
    if (db.root / "모범" / "정리").is_dir():
        return db.root
    src_corpus = pathlib.Path(os.environ.get("JASO_STUDIO_BASE") or ROOT) / "모범" / "정리"
    if not src_corpus.is_dir():
        return db.root
    stage = db.cache_dir / "overlap_stage"
    dst_parent = stage / "모범"
    dst_corpus = dst_parent / "정리"
    try:
        dst_parent.mkdir(parents=True, exist_ok=True)
        if dst_corpus.is_symlink():
            if dst_corpus.resolve() != src_corpus.resolve():
                dst_corpus.unlink()
        elif not dst_corpus.exists():
            try:
                os.symlink(str(src_corpus.resolve()), str(dst_corpus), target_is_directory=True)
            except OSError:
                dst_corpus.mkdir(parents=True, exist_ok=True)
                for fp in src_corpus.glob("*.jsonl"):
                    if fp.is_file():
                        dst_fp = dst_corpus / fp.name
                        if not dst_fp.exists() or dst_fp.stat().st_size != fp.stat().st_size:
                            shutil.copy2(str(fp), str(dst_fp))
        elif dst_corpus.is_dir():
            for fp in src_corpus.glob("*.jsonl"):
                if fp.is_file():
                    dst_fp = dst_corpus / fp.name
                    if not dst_fp.exists() or dst_fp.stat().st_size != fp.stat().st_size:
                        shutil.copy2(str(fp), str(dst_fp))
        return stage
    except OSError:
        return db.root

PORT = 4176
WEB_DIST = HERE / "web" / "dist"
PID_FILE_NAME = ".studio_v3.pid"
MARKS = ("studio_v3", "server.py")
TITLE = "커리어 스튜디오 v5"
STOP_HINT = "python3 tools/jaso.py studio --stop"
MAC_APP_BUILD = ROOT / "tools" / "studio" / "macos" / "build_mac_app.py"
MAC_APP_BUNDLE = ROOT / "tools" / "studio" / "macos" / "커리어 스튜디오.app"


class StudioV3Handler(BaseStudioHandler):
    def _handle_api(self, method: str, segs: list, query: dict):
        fn = routes.find(method, segs)
        if not fn:
            raise routes.not_found()
        return fn(self, method, segs, query)

    # 아래 다섯은 ai_run/prompt.py 로 넘긴다(시험과 routes 가 이 이름으로 부른다)
    def _research_planner(self, tid, preview):
        return ai_prompt.research_planner(self, tid, preview)

    def _ai_web_researcher(self, tid, preview):
        return ai_prompt.ai_web_researcher(self, tid, preview)

    def _require_outbound_approval(
        self,
        scope: str,
        scope_id: str = "",
        agent: str = None,
        url: str = "",
        company: str = "",
        role: str = "",
        posting_text: str = "",
        collect_intel: bool = True,
        message: str = "",
        imported_text: str = "",
        request_body: dict = None,
        *, user_research_notes: str = "", ai_choice=None,
    ) -> dict:
        return ai_prompt.require_outbound_approval(self, scope, scope_id, agent, url, company, role, posting_text,
                                                   collect_intel, message, imported_text, request_body,
                                                   user_research_notes=user_research_notes, ai_choice=ai_choice)

    def _request_material_preview(self, body: dict) -> dict:
        return ai_prompt.request_material_preview(self, body)

    def _measure_request_prompt(self, mode, body, tail):
        return ai_prompt.measure_request_prompt(self, mode, body, tail)

    def _build_prompt(self, mode: str, body: dict, history_tail: list, is_resume: bool, materials=None) -> str:
        return ai_prompt.build_prompt(self, mode, body, history_tail, is_resume, materials)

    def _handle_ai_stream(self, body: dict):
        job = ai_request.prepare(self, body)          # 검사 · 승인 · 실행 잡기
        try:
            ai_sse.send_headers(self)
        except OSError:
            # 화면이 바로 닫혀도 잡아 둔 실행은 뒤에서 끝까지 한다. 여기서 빠져나가면 그 칸이 '답하는 중'으로 남는다
            self.close_connection = True
        job.req, job.body = self, dict(body)
        job.emit = ai_sse.emitter(job.bg_runs, job.run_id, job.run_log)
        threading.Thread(target=ai_worker.run, args=(job, ROOT), name="ai-run-%s" % job.run_id[:6], daemon=True).start()
        ai_sse.pump(self, job)


class StudioV3Server(http.server.ThreadingHTTPServer):
    daemon_threads = True
    # Windows 의 SO_REUSEADDR 은 쓰고 있는 포트를 또 잡게 해 서버 둘이 같은 주소에 뜬다
    allow_reuse_address = os.name != "nt"

    def overlap_root(self, db):
        """겹침 검사가 읽을 자리(_overlap_root). routes 가 server 모듈을 들이지 않고 부르게 한다."""
        return _overlap_root(db)

    def __init__(self, port=PORT, root=None, verbose=False, practice=None):
        import osutil
        osutil.configure_utf8_stdio()
        try:
            backup.recover(root or v3_db.default_root())          # 되돌리다 꺼졌으면 DB 를 열기 전에 원래대로 돌린다
            v3_damaged.prepare(root or v3_db.default_root(), v3_db.SCHEMA_VERSION)   # 깨진 DB 는 따로 옮기고 연다
            self.db = v3_db.CareerDB(root)
        except (OSError, sqlite3.Error, backup.BackupError, vault.VaultError) as e:
            target = pathlib.Path(root).resolve() if root else v3_db.default_root()
            raise StorageError(*v3_damaged.open_error(e, target)) from e
        self.approvals = v3_outbound.ApprovalStore()
        self.bg_runs = v3_bg_runs.BackgroundRunRegistry()
        self.web_dist = WEB_DIST
        self.verbose = verbose
        self.started = "%d-%d" % (os.getpid(), int(time.time() * 1000))
        self.logger = v3_log.make_server_logger(self.db.db_dir / "logs", logger_id=self.started)
        # 연습 자리에서는 스스로 백업하지 않는다. 연습 자리인지는 --root 를 줬는지가 아니라 자리로 가린다(is_practice):
        # 뒤로 띄우기(localweb.start_bg)는 실제 자리로 띄울 때에도 늘 --root 를 넘긴다
        practice = is_practice(self.db.root) if practice is None else bool(practice)
        self.db.persist_borrowed_corpus_cache = not practice
        self.backup = StudioAutoBackup(
            self.db.root,
            practice=practice,
            data_lock=self.db._lock,
        )
        from release import upgrade
        installed_for_update = upgrade.eligible(ROOT, upgrade.installation_base(ROOT))
        self.updates = upgrade.UpdateState(root=ROOT, practice=practice or (
            installed_for_update and is_practice(self.db.root)
        ))
        self.update_lock = threading.Lock()
        self.update_requests = 0
        self.request_threads = set()      # 끄기가 AI 만 기다리는 요청을 가려낸다
        self.update_tabs = set()
        self.update_pages = 0
        self.restart_allowed = False  # 설치본 launch.py만 켠다.
        self.restart_target = None
        self.restart_scheduled = False
        # 연습 서버는 실제 자료로 임시 색인을 만들지 않는다. 종료 뒤 캐시 쓰기도 막는다.
        if not practice:
            style_corpus.warm_corpus_cache_async(self.db, then=prose_bank.warm)
        super().__init__(("127.0.0.1", port), StudioV3Handler)

    def begin_update_request(self):
        with self.update_lock:
            if self.restart_target:
                return False
            self.update_requests += 1
            self.request_threads.add(threading.get_ident())
            return True

    def end_update_request(self):
        with self.update_lock:
            self.update_requests -= 1
            self.request_threads.discard(threading.get_ident())
            if self.restart_target and not self.restart_scheduled and self.update_requests == 0:
                self.restart_scheduled = True
                threading.Thread(target=self.shutdown, name="업데이트 재시작", daemon=True).start()

    def note_update_page(self):
        with self.update_lock:
            self.update_pages += 1

    def note_update_tab(self, tab):
        from release import upgrade
        if not isinstance(tab, str) or len(tab) != 32 or any(c not in "0123456789abcdef" for c in tab):
            raise upgrade.UpdateError("브라우저 창을 확인할 수 없어요.")
        with self.update_lock:
            # 닫혔거나 잠든 창도 서버가 그 안전을 확인할 수 없으므로 기억한다.
            if len(self.update_tabs) < 2:
                self.update_tabs.add(tab)

    def prepare_update_restart(self, tab):
        import style_pack
        from release import upgrade
        info = self.updates.status()
        def defer(reason):
            return dict(info, restart=False, reason=reason)
        if not self.restart_allowed or not self.updates.enabled:
            return defer("설치 실행기로 다시 열 때 적용할 수 있어요.")
        if info.get("busy") or not info.get("pending"):
            return defer("받은 새 판을 확인하지 못했어요.")
        with self.update_lock:
            if not isinstance(tab, str) or self.update_tabs != {tab} or self.update_pages != 1:
                return defer("다른 창이 있거나 창 상태를 확인할 수 없어요.")
            if self.update_requests != 1:
                return defer("다른 요청을 처리 중이에요.")
            if style_pack.status(self.db)["phase"] in style_pack.ACTIVE_PHASES:
                return defer("문체 예시를 준비하고 있어요.")
            if self.bg_runs.list_runs()["active"] or v3_ai.RUNS.active_count(owner=self.bg_runs):
                return defer("AI 작업이 진행 중이에요.")
            if not self.backup.lock.acquire(blocking=False):
                return defer("자료 백업이 진행 중이에요.")
            try:
                meta = upgrade._pointer(self.updates.base)
                if not meta or meta["version"] != info["pending"] or meta["sha256"] != info.get("pending_digest"):
                    return defer("받은 새 판이 달라졌어요.")
                upgrade._checked_dir(self.updates.base, meta)
                self.restart_target = meta
                return dict(info, restart=True)
            except (OSError, ValueError, RuntimeError, upgrade.zipfile.BadZipFile):
                return defer("받은 새 판의 파일을 확인하지 못했어요.")
            finally:
                if not self.restart_target:
                    self.backup.lock.release()

    def handle_error(self, request, client_address):
        exc = sys.exc_info()[1]
        if exc is not None and v3_log.is_client_disconnect(exc):
            return
        v3_log.log_exception(
            getattr(self, "logger", None),
            "socket request error",
            exc,
            extra_roots=(ROOT, self.db.root),
        )

    def server_close(self):
        try:
            try:
                self.bg_runs.cancel_all(v3_ai.RUNS)
                v3_ai.RUNS.cancel_all(owner=self.bg_runs)
            except Exception:
                pass
            super().server_close()
            v3_damaged.remember_use(self.db.root)
        finally:
            v3_log.close_server_logger(getattr(self, "logger", None))


def is_practice(root) -> bool:
    """연습 자리인가: 실제 자료를 두는 기본 자리(git 폴더면 ROOT, 설치본·묶음이면 금고)가 아닌 곳. 연습 자리에서는 스스로 백업하지 않는다."""
    try:
        real_root = v3_db.default_root().resolve()
    except vault.VaultError:
        real_root = ROOT.resolve()
    return pathlib.Path(root).resolve() != real_root


def pid_path(root) -> pathlib.Path:
    return pathlib.Path(root) / PID_FILE_NAME


def running(root):
    """띄워 둔 서버가 살아 있으면 (번호, 포트), 아니면 None."""
    return localweb.running(root, PID_FILE_NAME, MARKS)


def is_ours(port) -> bool:
    """그 포트에서 이 서버가 답하는가."""
    return localweb.is_ours(port, SERVER_NAME, "/api/studio/health")


def start_bg(root, port) -> int:
    return localweb.start_bg(root, port, __file__, PID_FILE_NAME, MARKS, SERVER_NAME, STOP_HINT, probe="/api/studio/health")


def stop_bg(root) -> int:
    return localweb.stop_bg(root, PID_FILE_NAME, MARKS, TITLE)


def _stop_cleanly_on_signals(srv) -> None:
    """끄기(SIGTERM)와 터미널 창 닫기(SIGHUP)에도 Ctrl+C 때처럼 정리하고 끝낸다. 바로 죽으면 띄워 둔 AI 도구가 남아 돈다."""
    asked = threading.Event()

    def stop(signum, frame):
        if not asked.is_set():
            asked.set()
            threading.Thread(target=srv.shutdown, name="스튜디오 종료", daemon=True).start()

    for name in ("SIGTERM", "SIGHUP"):
        sig = getattr(signal, name, None)
        try:
            if sig is not None and signal.getsignal(sig) != signal.SIG_IGN:     # nohup 으로 띄웠으면 창을 닫아도 둔다
                signal.signal(sig, stop)
        except (ValueError, OSError):
            pass


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="커리어 스튜디오 v5 로컬 서버")
    ap.add_argument("--port", type=int, default=PORT)
    ap.add_argument("--root", default=None)
    ap.add_argument("--bg", action="store_true")
    ap.add_argument("--from-bg", action="store_true", help=argparse.SUPPRESS)
    ap.add_argument("--stop", action="store_true")
    ap.add_argument("--app", action="store_true")
    ap.add_argument("--build-app", action="store_true")
    ap.add_argument("--verbose", action="store_true")
    args = ap.parse_args(argv)
    try:
        root = pathlib.Path(args.root).resolve() if args.root else default_data_root(create=not args.stop)
    except (vault.VaultError, OSError) as e:
        msg = getattr(e, "message", None) or str(e)
        print("내 자료 폴더를 준비하지 못했어요: %s" % msg)
        return 1

    if args.stop:
        return stop_bg(root)

    if args.build_app:
        subprocess.run([sys.executable, str(MAC_APP_BUILD), "--force"], check=True)
        return 0

    if args.app:
        if not MAC_APP_BUNDLE.is_dir():
            subprocess.run([sys.executable, str(MAC_APP_BUILD), "--force"], check=True)
        res = subprocess.run(["open", str(MAC_APP_BUNDLE)], capture_output=True, text=True)
        if res.returncode != 0:
            subprocess.run([sys.executable, str(MAC_APP_BUILD), "--force"], check=True)
            subprocess.run(["open", str(MAC_APP_BUNDLE)], check=True)
        return 0

    if args.bg:
        try:
            _check_storage_writable(root)
        except StorageError as e:
            print(e.explain())
            return 1
        return start_bg(root, args.port)

    got = running(root)
    if got and got[0] != os.getpid():
        print("이미 떠 있어요: http://%s:%d/ (끄려면 %s)" % (HOST, got[1], STOP_HINT))
        return 1
    try:
        srv = StudioV3Server(port=args.port, root=str(root), verbose=args.verbose, practice=is_practice(root))
    except StorageError as e:
        print(e.explain())
        return 1
    except OSError as e:
        print("띄우지 못했어요: 포트 %d 을 쓸 수 없어요(%s). 다른 포트는 --port 로 주세요." % (args.port, e.strerror or e))
        return 1
    _stop_cleanly_on_signals(srv)
    srv.updates.start()
    srv.backup.start()          # 떠 있는 동안 한 시간마다 보고, 백업이 밀렸으면 스스로 백업한다(연습 자리에서는 하지 않는다)
    return localweb.serve_forever(srv, pid_file=pid_path(root))


if __name__ == "__main__":
    sys.exit(main())
