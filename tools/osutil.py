#!/usr/bin/env python3
"""Mac(macOS)과 윈도우(Windows) 둘 다에서 안전하게 도는 운영체제 공통 도우미(표준 라이브러리 전용)."""
import contextlib
import datetime
import os
import pathlib
import re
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


def is_pid_alive(pid: int) -> bool:
    """주어진 PID의 프로세스가 지금 살아 있는지 운영체제에 맞게 확인한다."""
    if not isinstance(pid, int) or pid <= 0:
        return False
    if IS_WIN:
        try:
            import ctypes
            PROCESS_QUERY_LIMITED_INFORMATION = 0x1000
            STILL_ACTIVE = 259
            kernel32 = ctypes.windll.kernel32
            handle = kernel32.OpenProcess(PROCESS_QUERY_LIMITED_INFORMATION, False, pid)
            if not handle:
                err = kernel32.GetLastError()
                return err == 5  # ERROR_ACCESS_DENIED -> process exists
            try:
                code = ctypes.c_ulong(0)
                if kernel32.GetExitCodeProcess(handle, ctypes.byref(code)):
                    return code.value == STILL_ACTIVE
                return False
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
