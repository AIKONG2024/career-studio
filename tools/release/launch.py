#!/usr/bin/env python3
"""나눠 준 묶음(Mac · Windows)의 커리어 스튜디오 실행기.

지키는 것:
- 묶음 안의 엔진 폴더에는 아무것도 쓰지 않는다(자료 · DB · 올린 파일 · 캐시 · 휴지통 · 번호 파일은 모두 내 자료 폴더에 둔다).
- 이미 떠 있으면 새로 띄우지 않고 그 주소를 브라우저로 연다.
- 포트가 막혔거나 내 자료 폴더를 만들지 못할 때는 까닭과 해결 방법을 쉬운 말로 알린다(윈도우 GUI 모드에서는 안내 창도 띄운다).
- Mac 터미널 창을 닫거나(SIGHUP) Ctrl+C(SIGINT) · 끄기 파일(SIGTERM)을 받으면 서버를 깔끔하게 끄고 번호 파일을 지운다.
"""
import argparse
import datetime
import hashlib
import json
import os
import pathlib
import signal
import socket
import subprocess
import sys
import threading
import time
import traceback
import webbrowser

ENGINE = pathlib.Path(__file__).resolve().parents[2]
sys.dont_write_bytecode = True
# 뒤에 적은 것이 먼저 찾힌다. server.py 는 studio 에도 있어 studio_v3 를 맨 뒤에 둔다
for _p in (ENGINE / "tools", ENGINE / "tools" / "studio", ENGINE / "tools" / "exp", ENGINE / "tools" / "studio_v3"):
    _s = str(_p)
    if _s not in sys.path:
        sys.path.insert(0, _s)

def _step_back(engine: pathlib.Path) -> bool:
    """받아 둔 새 판(engine)이 아직 골라져 있으면 이전 판(없으면 묶음)으로 돌리고 다시 고르지 않는다.

    새 판의 어느 모듈이 깨졌을지 모르므로 아무것도 불러오지 않고 표준 라이브러리만 쓴다.
    """
    folder = engine.parent.parent
    try:
        meta = json.loads((folder / "next.json").read_text(encoding="utf-8"))
        if meta["sha256"] != engine.parent.name:
            return False
        try:
            (folder / "next.json").write_text((folder / "previous.json").read_text(encoding="utf-8"), encoding="utf-8")
            (folder / "previous.json").unlink()
        except OSError:
            (folder / "next.json").unlink()
        (folder / "failed.json").write_text(json.dumps({"version": meta["version"]}), encoding="utf-8")
    except (OSError, ValueError, KeyError, TypeError):
        return False
    return True


def _reopen_previous():
    """이전 판으로 돌린 뒤 설치 실행기를 다시 돌린다. 다시 시작 중이면 띄운 쪽이 하므로 None."""
    base = os.environ.get("JASO_STUDIO_BASE")
    if not base or os.environ.get("JASO_STUDIO_RESTART_CHILD"):
        return None
    return subprocess.call([sys.executable, "-X", "utf8", "-B", "-s",
                            str(pathlib.Path(base) / "tools/release/launch.py"), *sys.argv[1:]])


def _give_up(engine: pathlib.Path) -> None:
    """새 판이 깨졌을 때. 이전 판을 열 수 있으면 열고 그 끝난 코드로 끝낸다."""
    traceback.print_exc()
    if _step_back(engine):
        code = _reopen_previous()
        if code is not None:
            raise SystemExit(code)


def _forget_base_engine() -> None:
    """설치 폴더의 옛 실행기가 띄웠을 때, 옛 폴더의 경로와 거기서 들인 모듈을 버린다.

    남겨 두면 새 판에서 옮기거나 지운 모듈을 옛 파일이 대신 채워 조용히 옛 코드가 돈다.
    """
    base = os.environ.get("JASO_STUDIO_BASE")
    if not base:
        return
    base = pathlib.Path(base).resolve()
    if base == ENGINE:
        return

    def is_old(path) -> bool:
        try:
            p = pathlib.Path(path).resolve()
        except (OSError, TypeError, ValueError):
            return False
        return (p == base or base in p.parents) and not (p == ENGINE or ENGINE in p.parents)

    sys.path[:] = [p for p in sys.path if not (p and is_old(p))]
    for name, mod in list(sys.modules.items()):
        if name not in ("__main__", "__mp_main__") and getattr(mod, "__file__", None) and is_old(mod.__file__):
            del sys.modules[name]


if globals().get("_STUDIO_UPDATED"):
    _forget_base_engine()

if __name__ == "__main__" and not globals().get("_STUDIO_UPDATED"):
    # 실행 중인 서버의 코드를 바꾸지 않는다. 다음 실행에서 검사한 새 폴더를 선택한다.
    import runpy
    from release import upgrade
    os.environ["JASO_STUDIO_BASE"] = str(ENGINE)
    _new = upgrade.active_engine(ENGINE)
    if _new != ENGINE:
        for _key in ("release.upgrade", "release", "vault"):
            sys.modules.pop(_key, None)
        try:
            runpy.run_path(str(_new / "tools/release/launch.py"),
                           init_globals={"_STUDIO_UPDATED": True}, run_name="__main__")
        except Exception:
            _give_up(_new)
            raise
        raise SystemExit(0)

# 새 판의 모듈은 여기서 한꺼번에 불러 본다. 하나라도 깨졌으면 같은 누름에서 이전 판을 연다
try:
    import localweb  # noqa: E402
    import osutil  # noqa: E402
    import vault  # noqa: E402
    if globals().get("_STUDIO_UPDATED"):
        import server  # noqa: E402,F401
except Exception:
    if globals().get("_STUDIO_UPDATED"):
        _give_up(ENGINE)
    raise

PORT_TRIES = 10
OPEN_WAIT = 15.0
STOP_WAIT = 6.0
# 먼저 누른 쪽이 뜨기를 기다리는 시간. Windows 는 처음 열 때 백신 검사로 오래 걸린다
OTHER_WAIT = 90.0
# 끄기: 먼저 스스로 닫으라고 알리고, 이 시간이 지나면 강제로 끈다. 닫는 쪽은 하던 일을 DRAIN_WAIT 까지 기다린다
GRACE_WAIT = 30.0
DRAIN_WAIT = 20.0
DEBRIS_AGE = 600


def _studio_server():
    import server as v3_server
    return v3_server


def _log_path(env=None) -> pathlib.Path:
    return vault.config_dir(env) / "studio_launcher.log"


def _write_log(level: str, message: str, env=None) -> pathlib.Path:
    lp = _log_path(env)
    try:
        lp.parent.mkdir(parents=True, exist_ok=True)
        stamp = datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        with lp.open("a", encoding="utf-8") as f:
            f.write("[%s] [%s] %s\n" % (stamp, level, message))
    except OSError:
        pass
    return lp


def _box_flags(is_error: bool) -> int:
    """알림 창의 표시값. bat 이 띄운 pythonw 는 앞 창이 될 권한이 없어, 앞에 세우지 않으면 탐색기 뒤에 뜬다."""
    icon = 0x10 if is_error else 0x40       # MB_ICONERROR · MB_ICONINFORMATION
    return icon | 0x10000 | 0x40000         # MB_SETFOREGROUND · MB_TOPMOST


def _say(message: str, is_error: bool = False, gui: bool = False, title: str = "커리어 스튜디오") -> None:
    stream = sys.stderr if is_error else sys.stdout
    if stream is not None:
        try:
            print(message, file=stream, flush=True)
        except OSError:
            pass
    _write_log("ERROR" if is_error else "INFO", message)
    if gui and os.name == "nt" and not os.environ.get("JASO_NO_GUI"):
        try:
            import ctypes
            ctypes.windll.user32.MessageBoxW(0, str(message), str(title), _box_flags(is_error))
        except Exception:
            pass


def open_browser(url: str) -> bool:
    """브라우저로 주소를 연다. 시험 환경에서는 JASO_BROWSER_LOG 에 주소만 적고 창을 띄우지 않는다."""
    log_file = os.environ.get("JASO_BROWSER_LOG", "").strip()
    if log_file:
        p = pathlib.Path(log_file)
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(url, encoding="utf-8")
        return True
    if os.environ.get("JASO_NO_BROWSER", "").strip() in ("1", "true", "TRUE", "yes"):
        return True
    try:
        return bool(webbrowser.open(url))
    except (webbrowser.Error, OSError):
        return False


def _port_available(host: str, port: int) -> bool:
    s = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    try:
        if os.name != "nt":
            s.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        s.bind((host, port))
        return True
    except (OSError, OverflowError):
        return False
    finally:
        s.close()


def choose_port(start: int, host: str = "127.0.0.1", tries: int = PORT_TRIES, explicit: bool = False):
    """비어 있는 포트를 고른다. explicit=True 이면 지정한 포트 하나만 본다."""
    if explicit:
        return start if _port_available(host, start) else None
    for port in range(start, min(start + tries, 65536)):
        if _port_available(host, port):
            return port
    return None


def _run_base(root: pathlib.Path) -> pathlib.Path:
    """이 자료 폴더의 실행 잠금 자리. 동기화되는 자료 폴더가 아니라 이 컴퓨터의 설정 폴더에 둔다."""
    key = hashlib.sha256(os.path.normcase(str(root.resolve())).encode("utf-8", "surrogatepass")).hexdigest()[:20]
    return vault.config_dir() / "run" / key


def _lock(root: pathlib.Path):
    return osutil.try_lock(_run_base(root).with_suffix(".lock"))


def _record(root: pathlib.Path, S):
    try:
        words = S.pid_path(root).read_text(encoding="utf-8").split()
        return int(words[0]), int(words[1])
    except (OSError, ValueError, IndexError):
        return None


def _unresponsive(root: pathlib.Path, S):
    """번호 파일의 프로세스가 살아 있고 실행기가 맞는데 답이 없는 서버. 잠금이 없던 옛 판도 잡는다."""
    got = _record(root, S)
    if got and osutil.is_pid_alive(got[0]) and "launch.py" in (osutil.pid_cmdline(got[0]) or ""):
        return got
    return None


def _stop_file(root: pathlib.Path) -> pathlib.Path:
    """끄라고 알리는 파일. 웹 페이지는 이 컴퓨터에 파일을 만들 수 없어 주소(API)를 새로 열지 않는다."""
    return _run_base(root).with_suffix(".stop")


def _ask_to_close(root: pathlib.Path, pid: int, port: int, S) -> bool:
    """잠금을 쥔 서버(이 파일을 지켜보는 판)라면 스스로 닫으라고 알리고 끝나기를 기다린다."""
    lock = _lock(root)
    if lock is not None:
        lock.release()      # 잠금을 안 쓰는 옛 판이다
        return False
    request = _stop_file(root)
    try:
        request.write_text("stop", encoding="utf-8")
    except OSError:
        return False
    answering = localweb.is_ours(port, S.SERVER_NAME, "/api/studio/health", pid=pid)
    closed = osutil.wait_pid_exit(pid, GRACE_WAIT if answering else STOP_WAIT)
    request.unlink(missing_ok=True)
    return closed


def _drain(srv, timeout: float = DRAIN_WAIT, ai_waiting=None) -> None:
    """닫기 전에 처리 중인 요청 · 백업 · 저장이 끝나기를 기다린다. AI 의 답만 기다리는 요청은 끊어도 잃는 것이
    없어 기다리지 않는다(ai_waiting: 지금 그렇게 멈춰 있는 스레드들)."""
    deadline = time.monotonic() + timeout

    def busy():
        waiting = len(srv.request_threads & ai_waiting()) if ai_waiting else 0
        return srv.update_requests > waiting

    while busy() and time.monotonic() < deadline:
        time.sleep(0.05)
    for lock in (srv.backup.lock, srv.db._lock):
        if lock.acquire(timeout=max(0.1, deadline - time.monotonic())):
            lock.release()


def sweep_debris(trash: pathlib.Path, places, store) -> None:
    """도중에 꺼져 남은 찌꺼기를 치운다. 이 프로그램이 만드는 이름만, 그리고 오래된 것만."""
    found = list(pathlib.Path(trash).glob("*.part"))
    for place in places:
        found += (pathlib.Path(place) / "자소서 백업").glob("자소서-백업-*.zip.part")
    if store is not None:
        found += pathlib.Path(store).glob("tmp*")
    for path in found:
        try:
            if time.time() - path.stat().st_mtime < DEBRIS_AGE:
                continue
            if path.is_dir():
                osutil.rmtree(path)
            else:
                path.unlink()
        except OSError:
            pass


def _sweep(srv, S, root: pathlib.Path) -> None:
    import backup
    from release import upgrade
    places, store = [], None
    if not S.is_practice(root):     # 백업 자리와 받은 판은 실제 자료로 열었을 때만
        try:
            places = backup.load_conf()["places"]
        except backup.BackupError:
            pass
        base = upgrade.installation_base(ENGINE)
        if upgrade.installed(base):
            store = upgrade.store(base)
    sweep_debris(srv.db.trash_dir, places, store)


def find_running(root: pathlib.Path, S) -> tuple:
    """이 자료 폴더로 떠 있는 커리어 스튜디오 서버를 찾는다(Mac · Windows 공통, ps 없이 HTTP 로 확인)."""
    got = _record(root, S)
    if got is None:
        return None
    pid, port = got
    if localweb.is_ours(port, S.SERVER_NAME, "/api/studio/health", pid=pid):
        return got
    # 죽은 서버의 기록만 치운다. 살아 있는데 잠깐 답이 늦은 것을 지우면 다시는 찾지도 끄지도 못한다
    if not osutil.is_pid_alive(pid):
        try:
            S.pid_path(root).unlink()
        except OSError:
            pass
    return None


def _terminate_pid(pid: int) -> None:
    if os.name == "nt":
        creationflags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
        try:
            subprocess.run(
                ["taskkill", "/PID", str(pid), "/T", "/F"],
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                timeout=10,
                creationflags=creationflags,
            )
            return
        except (OSError, subprocess.SubprocessError):
            pass
    try:
        os.kill(pid, signal.SIGTERM)
    except OSError:
        pass


def stop_running(root: pathlib.Path, S, gui: bool = False) -> int:
    got = find_running(root, S) or _unresponsive(root, S)
    if got is None:
        # 뜨는 중이면 번호가 적힐 때까지 기다렸다가 끈다
        deadline = time.monotonic() + OPEN_WAIT
        while got is None and time.monotonic() < deadline:
            lock = _lock(root)
            if lock is not None:
                lock.release()
                break
            time.sleep(0.15)
            got = find_running(root, S)
    pf = S.pid_path(root)
    if got is None:
        _say("지금 켜져 있는 커리어 스튜디오가 없어요.", is_error=False, gui=gui)
        return 0
    pid = got[0]
    if not _ask_to_close(root, pid, got[1], S):
        _terminate_pid(pid)
    if not osutil.wait_pid_exit(pid, STOP_WAIT):
        if os.name == "nt":
            _terminate_pid(pid)
        else:
            try:
                os.kill(pid, signal.SIGKILL)
            except OSError:
                pass
        if not osutil.wait_pid_exit(pid, STOP_WAIT):
            _say("커리어 스튜디오를 끄지 못했어요. 잠시 뒤 다시 눌러 주세요.", is_error=True, gui=gui)
            return 1
    try:
        pf.unlink()
    except OSError:
        pass
    _say("커리어 스튜디오를 껐어요.", is_error=False, gui=gui)
    return 0


def resolve_root(root_arg, S, create: bool = True) -> pathlib.Path:
    if root_arg:
        p = pathlib.Path(os.path.expanduser(str(root_arg))).resolve()
        if create:
            p.mkdir(parents=True, exist_ok=True)
        return p
    return S.default_data_root(create=create)


def run_studio(args) -> int:
    S = _studio_server()
    gui = bool(args.gui)
    log_file = _log_path()

    try:
        # 처음 열 때 자료 폴더를 둘이 함께 만들지 않게, 만드는 동안은 한 실행만 들어간다
        deadline = time.monotonic() + OTHER_WAIT
        start = osutil.try_lock(vault.config_dir() / "run" / "start.lock")
        while start is None and time.monotonic() < deadline:
            time.sleep(0.1)
            start = osutil.try_lock(vault.config_dir() / "run" / "start.lock")
        try:
            root = resolve_root(args.root, S, create=True)
        finally:
            if start is not None:
                start.release()
    except (vault.VaultError, OSError) as e:
        reason = getattr(e, "message", None) or str(e)
        msg = (
            "내 자료 폴더를 만들거나 열지 못했어요.\n"
            "까닭: %s\n"
            "문서 폴더의 쓰기 권한과 저장 공간을 확인하거나, 다른 폴더를 JASO_VAULT 로 지정해 주세요.\n"
            "자세한 기록: %s"
        ) % (reason, log_file)
        _say(msg, is_error=True, gui=gui)
        return 1

    # 같은 자료 폴더에는 서버가 하나만 뜬다. 뜨는 중에 또 누르면 먼저 것을 기다렸다가 그 화면을 연다
    lock = _lock(root)
    got = find_running(root, S)
    deadline = time.monotonic() + OTHER_WAIT
    while got is None and time.monotonic() < deadline and (lock is None or _unresponsive(root, S)):
        time.sleep(0.2)
        lock = lock or _lock(root)
        got = find_running(root, S)
    if got is None and (lock is None or _unresponsive(root, S)):
        if lock is not None:
            lock.release()
        _say("커리어 스튜디오가 켜져 있는데 답이 없어요. '커리어 스튜디오 끄기'를 누른 뒤 다시 열어 주세요.\n자세한 기록: %s"
             % log_file, is_error=True, gui=gui)
        return 1
    if got is not None:
        if lock is not None:
            lock.release()
        url = "http://%s:%d/" % (S.HOST, got[1])
        _say("커리어 스튜디오가 이미 켜져 있어요. 브라우저로 바로 열게요: %s" % url, is_error=False, gui=False)
        if not args.no_open:
            if not open_browser(url):
                _say("브라우저를 자동으로 열지 못했어요. 아래 주소를 브라우저에 붙여 넣어 주세요.\n%s" % url, is_error=False, gui=gui)
        return 0

    try:
        return _serve(args, S, root, lock)
    finally:
        lock.release()


def _serve(args, S, root, lock) -> int:
    """잠금을 쥔 채 서버를 띄운다."""
    gui = bool(args.gui)
    log_file = _log_path()

    def fail(message, code=1):
        lock.release()      # 안내 창이 떠 있는 동안 다른 누름이 기다리지 않게 먼저 푼다
        _say(message, is_error=True, gui=gui)
        return code

    raw_port = args.port or os.environ.get("JASO_PORT", "").strip()
    if raw_port:
        try:
            req_port = int(raw_port)
            if not (1 <= req_port <= 65535):
                raise ValueError("out of range")
        except ValueError:
            return fail("포트 번호가 올바르지 않아요(%s). 1~65535 사이의 숫자를 적어 주세요." % raw_port, 2)
        port = choose_port(req_port, S.HOST, tries=1, explicit=True)
        if port is None:
            msg = (
                "포트 %d 을 다른 프로그램이 쓰고 있어 커리어 스튜디오를 열지 못했어요.\n"
                "그 프로그램을 끄거나 잠시 뒤 다시 열어 주세요.\n"
                "자세한 기록: %s"
            ) % (req_port, log_file)
            return fail(msg)
    else:
        port = choose_port(S.PORT, S.HOST, tries=PORT_TRIES, explicit=False)
        if port is None:
            msg = (
                "포트 %d~%d 을 모두 다른 프로그램이 쓰고 있어 커리어 스튜디오를 열지 못했어요.\n"
                "안 쓰는 프로그램을 닫거나 컴퓨터를 다시 켠 뒤 시도해 주세요.\n"
                "자세한 기록: %s"
            ) % (S.PORT, S.PORT + PORT_TRIES - 1, log_file)
            return fail(msg)

    try:
        srv = S.StudioV3Server(port=port, root=str(root), verbose=bool(args.verbose), practice=S.is_practice(root))
    except S.StorageError as e:
        if e.permission:
            msg = (
                "내 자료 폴더에 쓸 수 없어요.\n"
                "자리: %s\n"
                "폴더 권한이나 디스크 남은 공간을 확인해 주세요.\n"
                "자세한 기록: %s"
            ) % (e, log_file)
        else:
            msg = "%s\n자세한 기록: %s" % (e, log_file)
        return fail(msg)
    except OSError as e:
        msg = (
            "포트 %d 을 쓸 수 없어 커리어 스튜디오를 열지 못했어요(%s).\n"
            "다른 프로그램을 끄거나 잠시 뒤 다시 열어 주세요.\n"
            "자세한 기록: %s"
        ) % (port, e.strerror or e, log_file)
        return fail(msg)

    pf = S.pid_path(root)
    try:
        pf.write_text("%d\n%d\n" % (os.getpid(), port), encoding="utf-8")
    except OSError as e:
        srv.server_close()
        msg = (
            "내 자료 폴더에 실행 표시 파일을 쓰지 못했어요: %s (%s)\n"
            "자세한 기록: %s"
        ) % (pf, e.strerror or e, log_file)
        return fail(msg)

    url = "http://%s:%d/" % (S.HOST, port)
    srv.restart_allowed = srv.updates.enabled and not S.is_practice(root)
    srv.updates.start()
    srv.backup.start()

    shutting_down = threading.Event()

    def _trigger_shutdown(signum=None, frame=None):
        if shutting_down.is_set():
            return
        shutting_down.set()
        threading.Thread(target=srv.shutdown, name="스튜디오 종료", daemon=True).start()

    prev_handlers = {}
    for sig_name in ("SIGTERM", "SIGHUP"):
        sig = getattr(signal, sig_name, None)
        if sig is not None:
            try:
                prev_handlers[sig] = signal.getsignal(sig)
                signal.signal(sig, _trigger_shutdown)
            except (ValueError, OSError):
                pass

    request = _stop_file(root)
    request.unlink(missing_ok=True)     # 지난번에 남은 것

    def _watch_stop_request():
        while not shutting_down.is_set():
            if request.exists():
                _trigger_shutdown()
                return
            time.sleep(0.25)
    threading.Thread(target=_watch_stop_request, name="끄기 지켜보기", daemon=True).start()
    threading.Thread(target=_sweep, args=(srv, S, root), name="찌꺼기 치우기", daemon=True).start()

    if not args.no_open:
        def _wait_and_open():
            deadline = time.time() + OPEN_WAIT
            while not shutting_down.is_set() and time.time() < deadline:
                if localweb.is_ours(port, S.SERVER_NAME, "/api/studio/health", pid=os.getpid()):
                    if not open_browser(url):
                        _say("브라우저를 자동으로 열지 못했어요. 아래 주소를 브라우저에 붙여 넣어 주세요.\n%s" % url, is_error=False, gui=gui)
                    return
                time.sleep(0.15)
        threading.Thread(target=_wait_and_open, name="브라우저 열기", daemon=True).start()

    if not S.is_practice(root):
        def _prune_when_up():
            deadline = time.time() + OPEN_WAIT
            while not shutting_down.is_set() and time.time() < deadline:
                if localweb.is_ours(port, S.SERVER_NAME, "/api/studio/health", pid=os.getpid()):
                    from release import upgrade
                    base = upgrade.installation_base(ENGINE)
                    if upgrade.installed(base):
                        upgrade.prune(base, ENGINE)
                    return
                time.sleep(0.2)
        threading.Thread(target=_prune_when_up, name="옛 판 치우기", daemon=True).start()

    _say("커리어 스튜디오가 열렸어요: %s" % url, is_error=False, gui=False)
    _say("내 자료 폴더: %s" % root, is_error=False, gui=False)
    if not gui:
        _say("끄려면 이 창을 닫거나 Ctrl+C 를 누르세요(또는 '커리어 스튜디오 끄기' 파일을 두 번 누르세요).", is_error=False, gui=False)

    try:
        srv.serve_forever(poll_interval=0.25)
    except KeyboardInterrupt:
        pass
    finally:
        shutting_down.set()
        S.v3_ai.RUNS.close()
        srv.server_close()
        _drain(srv, ai_waiting=S.v3_ai.RUNS.waiting_threads)
        for sig, prev in prev_handlers.items():
            try:
                signal.signal(sig, prev)
            except (ValueError, OSError):
                pass
        try:
            words = pf.read_text(encoding="utf-8").split()
            if words and int(words[0]) == os.getpid():
                pf.unlink()
        except (OSError, ValueError):
            pass
    if srv.restart_target:
        lock.release()      # 다시 띄운 서버가 잠글 수 있게
        return _restart_installed(srv.updates.base, root, port, srv.restart_target, args, S)
    return 0


def _restart_installed(base, root, port, target, args, S):
    """현재 서버가 닫힌 뒤 같은 설치 실행기만 실행하고 시작 실패 시 이전 판을 연다."""
    from release import upgrade
    if not upgrade.installed(base) or S.is_practice(root):
        return 1
    command = [sys.executable, "-X", "utf8", "-B", "-s",
               str(base / "tools/release/launch.py"),
               "--root", str(root), "--port", str(port), "--no-open"]
    if args.gui:
        command.append("--gui")
    if args.verbose:
        command.append("--verbose")
    env = dict(os.environ, JASO_STUDIO_BASE=str(base), JASO_STUDIO_RESTART_CHILD="1")

    def start_and_wait():
        # 프로그램 경로, 금고, 포트 모두 앞서 열린 서버에서 가져온다.
        try:
            child = subprocess.Popen(command, env=env)
        except OSError:
            return None, False
        deadline = time.monotonic() + OPEN_WAIT
        warned = False
        while child.poll() is None:
            if not warned and time.monotonic() >= deadline:
                warned = True
                _say("다시 여는 데 시간이 걸려요. 같은 설치 폴더에서 실행 상태를 확인해 주세요.", is_error=True)
            if localweb.is_ours(port, S.SERVER_NAME, "/api/studio/health", pid=child.pid):
                return child, True
            time.sleep(0.15)
        return child, False

    try:
        child, ready = start_and_wait()
        if not ready and (child is None or child.poll() is not None):
            _say("새 판을 시작하지 못했어요. 이전 판을 다시 열어요.", is_error=True)
            upgrade.rollback(base, target["sha256"])
            child, ready = start_and_wait()
        if child is None:
            return 1
        # 아직 시작 중인 프로세스에 손대지 않는다. 원래 실행 창을 유지한다.
        return child.wait()
    except KeyboardInterrupt:
        return 0
    except (OSError, ValueError, RuntimeError):
        _say("자동으로 다시 열지 못했어요. 같은 설치 폴더에서 열어 주세요.", is_error=True, gui=bool(args.gui))
        return 1


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="커리어 스튜디오 묶음 실행기")
    ap.add_argument("--open", action="store_true", help="스튜디오를 띄우고 브라우저로 연다(기본 동작)")
    ap.add_argument("--no-open", action="store_true", help="브라우저를 열지 않고 서버만 띄운다")
    ap.add_argument("--stop", action="store_true", help="떠 있는 커리어 스튜디오를 끈다")
    ap.add_argument("--status", action="store_true", help="실행 상태와 내 자료 폴더 자리를 본다")
    ap.add_argument("--port", default=None, help="쓸 포트 번호(비우면 4176 부터 빈 포트를 찾는다)")
    ap.add_argument("--root", default=None, help="내 자료 폴더(비우면 기본 자소서 금고)")
    ap.add_argument("--gui", action="store_true", help="윈도우에서 오류와 끄기 알림을 창으로 보여 준다")
    ap.add_argument("--verbose", action="store_true", help="요청 기록을 출력한다")
    args = ap.parse_args(argv)

    try:
        if not args.stop and not args.status and sys.stdout is not None:
            # 막 푼 폴더의 첫 실행은 수십 초 걸리기도 한다. 말이 없으면 다시 누르게 된다
            print("커리어 스튜디오를 여는 중이에요. 처음 열 때는 조금 걸릴 수 있어요.", flush=True)
        S = _studio_server()
        if args.stop:
            try:
                root = resolve_root(args.root, S, create=False)
            except (vault.VaultError, OSError):
                _say("지금 켜져 있는 커리어 스튜디오가 없어요.", is_error=False, gui=bool(args.gui))
                return 0
            return stop_running(root, S, gui=bool(args.gui))

        if args.status:
            try:
                root = resolve_root(args.root, S, create=False)
            except (vault.VaultError, OSError) as e:
                print("내 자료 폴더가 아직 없어요(%s)" % (getattr(e, "message", None) or str(e)))
                return 0
            got = find_running(root, S)
            if got:
                print("켜져 있어요: http://%s:%d/ (PID %d, 자료 폴더: %s)" % (S.HOST, got[1], got[0], root))
            else:
                print("꺼져 있어요 (자료 폴더: %s)" % root)
            return 0

        # 포트 충돌·금고 권한 오류 등 명시된 환경 오류 때문에 새 판을 제외하지 않는다.
        return run_studio(args)
    except Exception as e:
        tb = traceback.format_exc()
        lp = _write_log("ERROR", tb)
        if globals().get("_STUDIO_UPDATED") and not os.environ.get("JASO_STUDIO_RESTART_CHILD") \
                and _step_back(ENGINE):
            code = _reopen_previous()
            if code is not None:
                return code
        _say("커리어 스튜디오를 여는 중 예상치 못한 문제가 생겼어요: %s\n자세한 기록: %s" % (e, lp), is_error=True, gui=bool(args.gui))
        return 1


if __name__ == "__main__":
    sys.exit(main())
