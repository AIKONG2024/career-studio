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
for _p in (ENGINE / "tools", ENGINE / "tools" / "studio_v3", ENGINE / "tools" / "studio", ENGINE / "tools" / "exp"):
    _s = str(_p)
    if _s not in sys.path:
        sys.path.insert(0, _s)

if __name__ == "__main__" and not globals().get("_STUDIO_UPDATED"):
    # 실행 중인 서버의 코드를 바꾸지 않는다. 다음 실행에서 검사한 새 폴더를 선택한다.
    import runpy
    from release import upgrade
    os.environ["JASO_STUDIO_BASE"] = str(ENGINE)
    _new = upgrade.active_engine(ENGINE)
    if _new != ENGINE:
        for _key in ("release.upgrade", "release", "vault"):
            sys.modules.pop(_key, None)
        runpy.run_path(str(_new / "tools/release/launch.py"),
                       init_globals={"_STUDIO_UPDATED": True}, run_name="__main__")
        raise SystemExit(0)

import localweb  # noqa: E402
import vault  # noqa: E402

PORT_TRIES = 10
OPEN_WAIT = 15.0
STOP_WAIT = 6.0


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
            flags = 0x10 if is_error else 0x40
            ctypes.windll.user32.MessageBoxW(0, str(message), str(title), flags)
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


def find_running(root: pathlib.Path, S) -> tuple:
    """이 자료 폴더로 떠 있는 커리어 스튜디오 서버를 찾는다(Mac · Windows 공통, ps 없이 HTTP 로 확인)."""
    pf = S.pid_path(root)
    try:
        words = pf.read_text(encoding="utf-8").split()
        pid, port = int(words[0]), int(words[1])
    except (OSError, ValueError, IndexError):
        return None
    if localweb.is_ours(port, S.SERVER_NAME, "/api/studio/health", pid=pid):
        return (pid, port)
    # 번호 파일이 예전 기록(죽은 서버)이면 조용히 치운다
    try:
        pf.unlink()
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
    got = find_running(root, S)
    pf = S.pid_path(root)
    if got is None:
        _say("지금 켜져 있는 커리어 스튜디오가 없어요.", is_error=False, gui=gui)
        return 0
    pid, port = got
    _terminate_pid(pid)
    deadline = time.time() + STOP_WAIT
    while time.time() < deadline:
        if not localweb.is_ours(port, S.SERVER_NAME, "/api/studio/health", pid=pid):
            break
        time.sleep(0.15)
    if os.name != "nt" and localweb.is_ours(port, S.SERVER_NAME, "/api/studio/health", pid=pid):
        try:
            os.kill(pid, signal.SIGKILL)
        except OSError:
            pass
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
        root = resolve_root(args.root, S, create=True)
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

    got = find_running(root, S)
    if got is not None:
        url = "http://%s:%d/" % (S.HOST, got[1])
        _say("커리어 스튜디오가 이미 켜져 있어요. 브라우저로 바로 열게요: %s" % url, is_error=False, gui=False)
        if not args.no_open:
            if not open_browser(url):
                _say("브라우저를 자동으로 열지 못했어요. 아래 주소를 브라우저에 붙여 넣어 주세요.\n%s" % url, is_error=False, gui=gui)
        return 0

    raw_port = args.port or os.environ.get("JASO_PORT", "").strip()
    if raw_port:
        try:
            req_port = int(raw_port)
            if not (1 <= req_port <= 65535):
                raise ValueError("out of range")
        except ValueError:
            _say("포트 번호가 올바르지 않아요(%s). 1~65535 사이의 숫자를 적어 주세요." % raw_port, is_error=True, gui=gui)
            return 2
        port = choose_port(req_port, S.HOST, tries=1, explicit=True)
        if port is None:
            msg = (
                "포트 %d 을 다른 프로그램이 쓰고 있어 커리어 스튜디오를 열지 못했어요.\n"
                "그 프로그램을 끄거나 잠시 뒤 다시 열어 주세요.\n"
                "자세한 기록: %s"
            ) % (req_port, log_file)
            _say(msg, is_error=True, gui=gui)
            return 1
    else:
        port = choose_port(S.PORT, S.HOST, tries=PORT_TRIES, explicit=False)
        if port is None:
            msg = (
                "포트 %d~%d 을 모두 다른 프로그램이 쓰고 있어 커리어 스튜디오를 열지 못했어요.\n"
                "안 쓰는 프로그램을 닫거나 컴퓨터를 다시 켠 뒤 시도해 주세요.\n"
                "자세한 기록: %s"
            ) % (S.PORT, S.PORT + PORT_TRIES - 1, log_file)
            _say(msg, is_error=True, gui=gui)
            return 1

    try:
        srv = S.StudioV3Server(port=port, root=str(root), verbose=bool(args.verbose), practice=S.is_practice(root))
    except S.StorageError as e:
        msg = (
            "내 자료 폴더에 쓸 수 없어요.\n"
            "자리: %s\n"
            "폴더 권한이나 디스크 남은 공간을 확인해 주세요.\n"
            "자세한 기록: %s"
        ) % (e, log_file)
        _say(msg, is_error=True, gui=gui)
        return 1
    except OSError as e:
        msg = (
            "포트 %d 을 쓸 수 없어 커리어 스튜디오를 열지 못했어요(%s).\n"
            "다른 프로그램을 끄거나 잠시 뒤 다시 열어 주세요.\n"
            "자세한 기록: %s"
        ) % (port, e.strerror or e, log_file)
        _say(msg, is_error=True, gui=gui)
        return 1

    pf = S.pid_path(root)
    try:
        pf.write_text("%d\n%d\n" % (os.getpid(), port), encoding="utf-8")
    except OSError as e:
        srv.server_close()
        msg = (
            "내 자료 폴더에 실행 표시 파일을 쓰지 못했어요: %s (%s)\n"
            "자세한 기록: %s"
        ) % (pf, e.strerror or e, log_file)
        _say(msg, is_error=True, gui=gui)
        return 1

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
        srv.server_close()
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
        if globals().get("_STUDIO_UPDATED") and not os.environ.get("JASO_STUDIO_RESTART_CHILD"):
            _rollback_current()
        _say("커리어 스튜디오를 여는 중 예상치 못한 문제가 생겼어요: %s\n자세한 기록: %s" % (e, lp), is_error=True, gui=bool(args.gui))
        return 1


def _rollback_current():
    from release import upgrade
    base = upgrade.installation_base(ENGINE)
    if not upgrade.installed(base):
        return
    try:
        meta = upgrade._pointer(base)
        if meta and (upgrade.store(base) / meta["sha256"] / "engine").resolve() == ENGINE:
            upgrade.rollback(base, meta["sha256"])
    except (OSError, ValueError, RuntimeError):
        pass


if __name__ == "__main__":
    sys.exit(main())
