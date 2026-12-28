#!/usr/bin/env python3
"""커리어 스튜디오 v3 서버 로그 도우미: 크기 순환(RotatingFileHandler), 내부 절대 경로 마스킹, 연결 끊김 억제."""
import errno
import logging
import logging.handlers
import pathlib
import re
import traceback

MAX_LOG_BYTES = 1 * 1024 * 1024  # 파일당 1MB
BACKUP_COUNT = 3                 # 최대 3개 순환(총 ~4MB 상한)

_USER_PATH_PATTERNS = (
    (re.compile(r"/Users/[^/\s'\"<>]+"), "<home>"),
    (re.compile(r"/home/[^/\s'\"<>]+"), "<home>"),
    (re.compile(r"[A-Za-z]:\\Users\\[^\\\s'\"<>]+", re.I), "<home>"),
    (re.compile(r"[A-Za-z]:/Users/[^/\s'\"<>]+", re.I), "<home>"),
)

_DISCONNECT_ERRNOS = frozenset(
    x for x in (getattr(errno, "EPIPE", None), getattr(errno, "ECONNRESET", None), getattr(errno, "ECONNABORTED", None)) if x is not None
)


def is_client_disconnect(exc: BaseException) -> bool:
    """브라우저가 응답 도중에 연결을 닫아 생기는 정상적인 끊김 예외인지 판별한다."""
    if isinstance(exc, (BrokenPipeError, ConnectionResetError, ConnectionAbortedError, TimeoutError)):
        return True
    if isinstance(exc, OSError) and getattr(exc, "errno", None) in _DISCONNECT_ERRNOS:
        return True
    return False


def redact_paths(text: str, extra_roots=()) -> str:
    """로그 문자열에서 사용자 홈 경로와 작업 폴더 절대 경로를 가린다."""
    out = str(text or "")
    if not out:
        return ""
    replacements = []
    try:
        # macOS의 /var는 /private/var를 가리킨다. 원래 표기와 실제 경로를 모두 가린다.
        home = pathlib.Path.home()
        if home.parent != home:
            replacements.append((str(home), "<home>"))
        home_p = home.resolve()
        replacements.append((str(home_p), "<home>"))
        replacements.append((home_p.as_posix(), "<home>"))
    except Exception:
        pass
    for root in extra_roots or ():
        if not root:
            continue
        try:
            original = pathlib.Path(root)
            if original.is_absolute() and original.parent != original:
                replacements.append((str(original), "<root>"))
            rp = original.resolve()
            replacements.append((str(rp), "<root>"))
            replacements.append((rp.as_posix(), "<root>"))
        except Exception:
            pass
    # 긴 경로를 먼저 치환해 더 구체적인 경로가 가려지게 한다
    seen = set()
    for raw, token in sorted(replacements, key=lambda kv: len(kv[0]), reverse=True):
        if raw and raw not in seen and len(raw) >= 4:
            seen.add(raw)
            out = out.replace(raw, token)
    for rx, token in _USER_PATH_PATTERNS:
        out = rx.sub(token, out)
    return out


def make_server_logger(log_dir: pathlib.Path, logger_id: str = "") -> logging.Logger:
    """크기 상한이 있는 UTF-8 순환 로그 기록기를 만든다."""
    ldir = pathlib.Path(log_dir)
    ldir.mkdir(parents=True, exist_ok=True)
    log_path = ldir / "server.log"
    name = "jaso.studio_v3.%s" % (logger_id or log_path.as_posix())
    logger = logging.getLogger(name)
    logger.setLevel(logging.INFO)
    logger.propagate = False
    close_server_logger(logger)
    handler = logging.handlers.RotatingFileHandler(
        str(log_path),
        maxBytes=MAX_LOG_BYTES,
        backupCount=BACKUP_COUNT,
        encoding="utf-8",
    )
    handler.setFormatter(logging.Formatter("%(asctime)s [%(levelname)s] %(message)s", "%Y-%m-%d %H:%M:%S"))
    logger.addHandler(handler)
    return logger


def close_server_logger(logger: logging.Logger) -> None:
    if not logger:
        return
    for h in list(logger.handlers):
        try:
            h.flush()
            h.close()
        except Exception:
            pass
        logger.removeHandler(h)


def log_info(logger: logging.Logger, msg: str, extra_roots=()) -> None:
    if not logger:
        return
    try:
        logger.info("%s", redact_paths(msg, extra_roots=extra_roots))
    except Exception:
        pass


def log_exception(logger: logging.Logger, context: str, exc: BaseException = None, extra_roots=()) -> None:
    if not logger:
        return
    if exc is not None and is_client_disconnect(exc):
        return
    try:
        tb = traceback.format_exc() if exc is None else "".join(traceback.format_exception(type(exc), exc, exc.__traceback__))
        safe = redact_paths("%s\n%s" % (context, tb.strip()), extra_roots=extra_roots)
        logger.error("%s", safe)
    except Exception:
        pass
