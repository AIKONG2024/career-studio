#!/usr/bin/env python3
"""Mac(macOS)과 윈도우(Windows) 둘 다에서 안전하게 도는 운영체제 공통 도우미(표준 라이브러리 전용)."""
import contextlib
import datetime
import errno
import os
import pathlib
import re
import shutil
import signal
import subprocess
import sys
import time
import unicodedata

try:
    import fcntl
except ImportError:
    fcntl = None

try:
    import msvcrt
except ImportError:
    msvcrt = None

IS_WIN = os.name == "nt"
IS_MAC = sys.platform == "darwin"
KST = datetime.timezone(datetime.timedelta(hours=9))

_WIN_FORBIDDEN_RE = re.compile(r'[<>:"/\\|?*\x00-\x1f]')
_WIN_RESERVED = frozenset(
    {"CON", "PRN", "AUX", "NUL"}
    | {f"COM{i}" for i in range(1, 10)}
    | {f"LPT{i}" for i in range(1, 10)}
)


def configure_utf8_stdio() -> None:
    """윈도우 기본 인코딩(cp949)에서 한글 입출력·오류가 깨지지 않게 표준 스트림을 UTF-8로 맞춘다."""
    for stream in (sys.stdin, sys.stdout, sys.stderr):
        if stream is not None and hasattr(stream, "reconfigure"):
            try:
                stream.reconfigure(encoding="utf-8", errors="replace")
            except (OSError, ValueError, AttributeError):
                pass


def open_folder(path, env=None) -> None:
    """이 컴퓨터의 파일 창(Finder · 탐색기)에서 폴더를 연다. 안 되면 OSError.

    JASO_BROWSER_LOG 가 있으면(시험 · 검사) 창 대신 자리만 적는다. 실행기의 브라우저 열기와 같은 약속이다.
    """
    log = ((os.environ if env is None else env).get("JASO_BROWSER_LOG") or "").strip()
    if log:
        with open(log, "a", encoding="utf-8") as f:
            f.write("%s\n" % path)
        return
    if IS_WIN:
        os.startfile(str(path))  # type: ignore[attr-defined]
        return
    subprocess.Popen(["open" if IS_MAC else "xdg-open", str(path)],
                     stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)


def kst_today() -> datetime.date:
    """한국 표준시(UTC+9, 고정 오프셋) 기준 오늘 날짜를 돌려준다(윈도우 tzdata 불필요)."""
    return datetime.datetime.now(KST).date()


def safe_filename(name: str, fallback: str = "file", max_len: int = 80) -> str:
    """윈도우·맥 모두에서 안전한 파일 이름(확장자 제외 또는 전체)으로 정리한다."""
    s = unicodedata.normalize("NFC", str(name or "")).strip()
    s = _WIN_FORBIDDEN_RE.sub("_", s)
    s = re.sub(r"\s+", " ", s).strip(" .")
    if not s:
        s = fallback
    stem_upper = s.split(".", 1)[0].upper()
    if stem_upper in _WIN_RESERVED:
        s = "_" + s
    if max_len > 0 and len(s) > max_len:
        s = s[:max_len].rstrip(" .") or fallback
    return s


def safe_filename_with_ext(name: str, fallback: str = "file", max_len: int = 90) -> str:
    """확장자를 보존하면서 윈도우 금지 문자·예약어·길이 제한을 정리한다."""
    raw = unicodedata.normalize("NFC", str(name or "")).strip()
    raw = raw.replace("\\", "/").split("/")[-1]
    p = pathlib.PurePosixPath(raw)
    ext = re.sub(r"[^A-Za-z0-9.]", "", p.suffix)[:12]
    stem = p.stem if ext else raw
    budget = max(12, max_len - len(ext))
    clean_stem = safe_filename(stem, fallback=fallback, max_len=budget)
    return clean_stem + ext


def no_window_kwargs() -> dict:
    """윈도우에서 백그라운드 명령 실행 시 검은 콘솔 창이 깜빡이지 않게 한다."""
    if IS_WIN:
        return {"creationflags": getattr(subprocess, "CREATE_NO_WINDOW", 0x08000000)}
    return {}


def detached_popen_kwargs() -> dict:
    """백그라운드 서버 프로세스를 터미널과 분리해 띄울 때 쓰는 Popen 인자."""
    if IS_WIN:
        flags = (
            getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0x00000200)
            | getattr(subprocess, "DETACHED_PROCESS", 0x00000008)
            | getattr(subprocess, "CREATE_NO_WINDOW", 0x08000000)
        )
        return {"creationflags": flags}
    return {"start_new_session": True}


@contextlib.contextmanager
def file_lock(lock_path, timeout: float = 30.0):
    """POSIX(fcntl)와 Windows(msvcrt) 모두에서 프로세스 간 파일 잠금을 건다."""
    p = pathlib.Path(lock_path)
    p.parent.mkdir(parents=True, exist_ok=True)
    if fcntl is not None:
        with open(p, "a+", encoding="utf-8") as fp:
            fcntl.flock(fp, fcntl.LOCK_EX)
            try:
                yield
            finally:
                fcntl.flock(fp, fcntl.LOCK_UN)
        return
    if msvcrt is not None:
        with open(p, "a+b") as fp:
            try:
                fp.seek(0, os.SEEK_END)
                if fp.tell() == 0:
                    fp.write(b"\x00")
                    fp.flush()
            except OSError:
                pass
            deadline = time.monotonic() + max(0.5, float(timeout))
            locked = False
            while True:
                try:
                    fp.seek(0)
                    msvcrt.locking(fp.fileno(), msvcrt.LK_NBLCK, 1)
                    locked = True
                    break
                except OSError:
                    if time.monotonic() >= deadline:
                        raise TimeoutError("잠금을 기다리다 시간이 지났습니다: %s" % p)
                    time.sleep(0.02)
            try:
                yield
            finally:
                if locked:
                    try:
                        fp.seek(0)
                        msvcrt.locking(fp.fileno(), msvcrt.LK_UNLCK, 1)
                    except OSError:
                        pass
        return
    yield


class HeldLock:
    """try_lock 이 쥔 잠금. 프로세스가 어떻게 끝나든 운영체제가 풀어 준다."""

    def __init__(self, fp):
        self._fp = fp

    def release(self) -> None:
        fp, self._fp = self._fp, None
        if fp is None:
            return
        try:
            if fcntl is None and msvcrt is not None:
                fp.seek(0)
                msvcrt.locking(fp.fileno(), msvcrt.LK_UNLCK, 1)
        except OSError:
            pass
        fp.close()


_LOCK_HELD = (errno.EACCES, errno.EAGAIN, errno.EWOULDBLOCK, errno.EDEADLK)


def try_lock(lock_path):
    """기다리지 않고 잠근다. 다른 프로세스가 쥐고 있으면 None. 띄워 둔 동안 내내 쥐는 데 쓴다.

    잠금을 모르는 자리(일부 네트워크 폴더)에서는 쥔 것으로 친다. '남이 쥐었다'로 읽으면 영영 열리지 않는다.
    """
    p = pathlib.Path(lock_path)
    p.parent.mkdir(parents=True, exist_ok=True)
    fp = open(p, "a+b")
    try:
        if fcntl is not None:
            fcntl.flock(fp, fcntl.LOCK_EX | fcntl.LOCK_NB)
        elif msvcrt is not None:
            fp.seek(0)
            msvcrt.locking(fp.fileno(), msvcrt.LK_NBLCK, 1)
    except OSError as e:
        if e.errno in _LOCK_HELD:
            fp.close()
            return None
    return HeldLock(fp)


def _is_zombie(pid: int) -> bool:
    try:
        out = subprocess.check_output(["ps", "-p", str(pid), "-o", "stat="], stderr=subprocess.DEVNULL, timeout=4)
    except (OSError, subprocess.SubprocessError):
        return False
    return out.strip().startswith(b"Z")


def wait_pid_exit(pid: int, timeout: float = 10.0) -> bool:
    """프로세스가 정말 끝날 때까지 기다린다. 끝나기 전에는 쥐고 있던 파일을 지우지 못한다(Windows)."""
    deadline = time.monotonic() + timeout
    next_look = time.monotonic() + 0.3
    while True:
        if not IS_WIN:
            try:
                os.waitpid(pid, os.WNOHANG)     # 내가 띄운 자식이면 거둬야 '살아 있음'에서 빠진다
            except (OSError, ValueError):
                pass
        if not is_pid_alive(pid):
            return True
        # 남의 자식이 끝났는데 아직 거두지 않은 것(좀비)은 신호 0 에 살아 있다고 답한다
        if not IS_WIN and time.monotonic() >= next_look:
            next_look = time.monotonic() + 0.5
            if _is_zombie(pid):
                return True
        if time.monotonic() >= deadline:
            return False
        time.sleep(0.05)


# Windows 에서는 백신 · 동기화 프로그램이 방금 쓴 파일을 잠깐 쥐어 이름 바꾸기 · 지우기가 실패한다
_BUSY_WINERRORS = (5, 32, 145)      # 접근 거부 · 쓰는 중 · 폴더가 비어 있지 않음
_BUSY_WAITS = (0.05, 0.1, 0.2, 0.4, 0.8)


def _when_free(action, *args):
    for wait in _BUSY_WAITS:
        try:
            return action(*args)
        except OSError as e:
            if not isinstance(e, PermissionError) and getattr(e, "winerror", None) not in _BUSY_WINERRORS:
                raise
            time.sleep(wait)
    return action(*args)


def replace(src, dst) -> None:
    """os.replace 와 같되, 누가 잠깐 쥐고 있으면 쉬었다 다시 한다."""
    _when_free(os.replace, src, dst)


def rename(src, dst) -> None:
    """os.rename 과 같되(있는 것을 덮지 않는 규칙도 같다), 누가 잠깐 쥐고 있으면 다시 한다."""
    _when_free(os.rename, src, dst)


def rmtree(path) -> None:
    _when_free(shutil.rmtree, path)


def is_pid_alive(pid: int) -> bool:
    """주어진 PID의 프로세스가 지금 살아 있는지 운영체제에 맞게 확인한다."""
    if not isinstance(pid, int) or pid <= 0:
        return False
    if IS_WIN:
        try:
            import ctypes
            SYNCHRONIZE, WAIT_TIMEOUT = 0x00100000, 0x102
            kernel32 = ctypes.windll.kernel32
            handle = kernel32.OpenProcess(SYNCHRONIZE, False, pid)
            if not handle:
                err = kernel32.GetLastError()
                return err == 5  # ERROR_ACCESS_DENIED -> process exists
            try:
                # 종료 코드는 끝나기 시작할 때 이미 적힌다. 쥐고 있던 파일까지 놓은 뒤에야 이 신호가 온다
                return kernel32.WaitForSingleObject(handle, 0) == WAIT_TIMEOUT
            finally:
                kernel32.CloseHandle(handle)
        except Exception:
            # 윈도우에서 신호 0 보내기는 '살아 있나' 묻기가 아니라 Ctrl+C 보내기라 쓰지 않는다.
            return False
    try:
        os.kill(pid, 0)
        return True
    except PermissionError:
        return True
    except OSError:
        return False


def pid_cmdline(pid: int):
    """프로세스의 명령줄 문자열을 돌려준다. 얻지 못하면 None."""
    if not isinstance(pid, int) or pid <= 0:
        return None
    if IS_WIN:
        try:
            r = subprocess.run(
                [
                    "powershell",
                    "-NoProfile",
                    "-NonInteractive",
                    "-Command",
                    # 한글 폴더 이름(예: 자소서 금고)이 ?? 로 깨지지 않게 PowerShell 의 출력도 UTF-8 로 맞춘다
                    "[Console]::OutputEncoding = [System.Text.Encoding]::UTF8; "
                    "(Get-CimInstance Win32_Process -Filter \"ProcessId=%d\").CommandLine" % pid,
                ],
                stdin=subprocess.DEVNULL,
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
                timeout=4,
                **no_window_kwargs(),
            )
            out = (r.stdout or "").replace("\ufeff", "").strip()   # UTF-8 로 맞추면 앞에 BOM 이 붙을 수 있다
            if r.returncode == 0 and out:
                return out
        except (OSError, subprocess.SubprocessError):
            pass
        return None
    try:
        out = subprocess.check_output(
            ["ps", "-p", str(pid), "-o", "command="],
            stderr=subprocess.DEVNULL,
            timeout=4,
        )
        return out.decode("utf-8", "replace").strip()
    except (OSError, subprocess.SubprocessError):
        return None


def terminate_pid(pid: int) -> bool:
    """프로세스를 안전하게 종료한다."""
    if not isinstance(pid, int) or pid <= 0:
        return False
    try:
        os.kill(pid, signal.SIGTERM)
        return True
    except OSError:
        if IS_WIN:
            try:
                r = subprocess.run(
                    ["taskkill", "/PID", str(pid), "/F"],
                    stdin=subprocess.DEVNULL,
                    capture_output=True,
                    timeout=5,
                    **no_window_kwargs(),
                )
                return r.returncode == 0
            except (OSError, subprocess.SubprocessError):
                return False
        return False


def reexec_self(close_fn=None) -> None:
    """현재 파이썬 프로세스를 같은 명령으로 다시 띄운다(윈도우는 소켓을 닫고 새 프로세스 기동)."""
    sys.stdout.flush()
    sys.stderr.flush()
    if IS_WIN:
        if callable(close_fn):
            try:
                close_fn()
            except Exception:
                pass
        subprocess.Popen([sys.executable] + sys.argv, **detached_popen_kwargs())
        os._exit(0)
    os.execv(sys.executable, [sys.executable] + sys.argv)
