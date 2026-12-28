"""설치된 AI CLI의 모델과 생각하는 세기를 로컬 캐시와 명령에서 읽는다."""
import json
import os
import re
import subprocess
import threading
import time
from copy import deepcopy
from pathlib import Path

import ai as v3_ai
import osutil


_CLAUDE_ALIASES = {"sonnet": "Sonnet", "opus": "Opus", "haiku": "Haiku"}
_GEMINI_FIXED_EFFORT = re.compile(r"-(low|medium|high|xhigh|max)$", re.IGNORECASE)
_GEMINI_TTL = 300
_GEMINI_RETRY = 12
_GEMINI_TIMEOUT = 15
_GEMINI_LOCK = threading.Lock()
_gemini_cache = None


def _read_json(path):
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None


def _dict(value):
    return value if isinstance(value, dict) else {}


def _list(value):
    return value if isinstance(value, list) else []


def _string(value):
    return value if isinstance(value, str) else ""


def _safe_id(value):
    return bool(isinstance(value, str) and v3_ai.base_ai._SAFE_MODEL_RE.fullmatch(value))


def _models(source, models=()):
    return {"installed": source != "not_installed", "source": source, "models": list(models)}


def _model(model_id, label, *, description="", section="main", efforts=(),
           default_effort="", is_default=False, fixed_effort=""):
    return {
        "id": model_id, "label": label or model_id, "description": description,
        "section": section, "efforts": list(efforts), "default_effort": default_effort,
        "is_default": is_default, "fixed_effort": fixed_effort,
    }


def _latest_catalog(directory):
    try:
        paths = [
            path for path in directory.glob("*.json")
            if path.name != "masked-ids.json" and not path.name.endswith(".badges.json") and path.is_file()
        ]
        return max(paths, key=lambda path: (path.stat().st_mtime_ns, path.name), default=None)
    except OSError:
        return None


def discover_claude(installed: bool, catalog_dir: Path) -> dict:
    if not installed:
        return _models("not_installed")
    path = _latest_catalog(catalog_dir)
    data = _dict(_read_json(path)) if path is not None else {}
    catalog = _dict(data.get("catalog"))
    config = _dict(catalog.get("config"))
    state = _dict(catalog.get("state"))
    rows = config.get("models")
    masks = _read_json(catalog_dir / "masked-ids.json")
    masked = {item for item in _list(_dict(masks).get("ids", masks)) if isinstance(item, str)}
    models = {}
    for row in _list(rows):
        row = _dict(row)
        model_id = row.get("id")
        section = row.get("section")
        if not _safe_id(model_id) or model_id in masked:
            continue
        if row.get("disabled") is True or section == "deprecated":
            masked.add(model_id)
            models.pop(model_id, None)
            continue
        runtime = _dict(row.get("runtime"))
        effort_ids = runtime.get("effort_levels")
        if not isinstance(effort_ids, list):
            thinking = _dict(row.get("thinking"))
            effort_ids = [_dict(item).get("id") for item in _list(thinking.get("effort_options"))]
        models[model_id] = _model(
            model_id, _string(row.get("name")), description=_string(row.get("description")),
            section="overflow" if section == "overflow" else "main",
            efforts=[effort for effort in effort_ids if effort in v3_ai.base_ai.CLAUDE_EFFORTS],
            default_effort=_string(runtime.get("default_effort")),
            is_default=row.get("is_default", model_id == state.get("model")) is True,
        )

    alias_targets = _dict(config.get("provider_alias_targets"))
    alias_models = []
    for alias, label in _CLAUDE_ALIASES.items():
        if alias in models or alias in masked:
            continue
        target_id = _string(_dict(alias_targets.get(alias)).get("default"))
        target = models.get(target_id, {})
        alias_models.append(_model(
            alias, label, section="alias", efforts=target.get("efforts", ()),
            default_effort=target.get("default_effort", ""), is_default=alias == state.get("model"),
        ))
    return _models("cache" if isinstance(rows, list) else "aliases", [*models.values(), *alias_models])


def _codex_home(home: Path, configured: str) -> Path:
    path = Path(configured)
    try:
        if path.is_absolute() and path.is_dir():
            return path
    except (OSError, ValueError):
        pass
    return home / ".codex"


def discover_codex(installed: bool, cache_path: Path) -> dict:
    if not installed:
        return _models("not_installed")
    rows = _dict(_read_json(cache_path)).get("models")
    if not isinstance(rows, list):
        return _models("unavailable")
    visible = [row for row in rows if isinstance(row, dict) and row.get("visibility") != "hide"]
    listed = [row for row in visible if row.get("visibility") == "list"]
    models = {}
    for row in listed or visible:
        model_id = row.get("slug")
        if not _safe_id(model_id):
            continue
        efforts = [_dict(level).get("effort") for level in _list(row.get("supported_reasoning_levels"))]
        models[model_id] = _model(
            model_id, _string(row.get("display_name")), description=_string(row.get("description")),
            efforts=[effort for effort in efforts if effort in v3_ai.base_ai.CODEX_EFFORTS],
            default_effort=_string(row.get("default_reasoning_level")),
        )
    return _models("cache", models.values())


def _probe_gemini(agy_bin, runner):
    try:
        result = runner(
            [agy_bin, "models"], stdin=subprocess.DEVNULL, capture_output=True,
            text=True, timeout=_GEMINI_TIMEOUT, **osutil.no_window_kwargs(),
        )
    except (OSError, subprocess.SubprocessError, UnicodeError):
        return _models("unavailable")
    if result.returncode:
        return _models("unavailable")
    models = {}
    for line in result.stdout.splitlines():
        raw_id, separator, label = line.partition("\t")
        model_id = raw_id.strip()
        if not separator or not label.strip() or not _safe_id(model_id):
            continue
        matched = _GEMINI_FIXED_EFFORT.search(model_id)
        fixed = matched.group(1).lower() if matched else ""
        models[model_id] = _model(
            model_id, label.strip(), efforts=[fixed] if fixed else v3_ai.base_ai.GEMINI_EFFORTS,
            fixed_effort=fixed,
        )
    return _models("cli", models.values()) if models else _models("unavailable")


def clear_cache() -> None:
    global _gemini_cache
    with _GEMINI_LOCK:
        _gemini_cache = None


def discover_gemini(agy_bin, *, refresh=False, runner=subprocess.run, clock=time.monotonic) -> dict:
    if not agy_bin:
        return _models("not_installed")
    global _gemini_cache
    with _GEMINI_LOCK:
        if not refresh and _gemini_cache is not None:
            cached_bin, expires, cached_models = _gemini_cache
            if cached_bin == agy_bin and clock() < expires:
                return deepcopy(cached_models)
        models = _probe_gemini(agy_bin, runner)
        # 일시적인 네트워크 오류로 빈 목록을 5분 내내 보여 주지 않는다.
        lifetime = _GEMINI_TTL if models["models"] else _GEMINI_RETRY
        _gemini_cache = agy_bin, clock() + lifetime, models
        return deepcopy(models)


def local_catalog(agent: str, installed: bool) -> dict:
    """요청 검사와 선택기가 같은 로컬 모델 목록을 본다."""
    home = Path.home()
    if agent == "claude":
        return discover_claude(installed, home / ".claude" / "cache" / "model-catalog")
    if agent == "codex":
        root = _codex_home(home, os.environ.get("CODEX_HOME", ""))
        return discover_codex(installed, root / "models_cache.json")
    raise ValueError("unsupported local catalog")


def discover_all(refresh: bool = False, *, agent: str = "") -> dict:
    """한 연결을 열었을 때는 다른 연결의 명령이나 캐시를 읽지 않는다."""
    result = {}
    for name in ([agent] if agent else ("claude", "codex", "gemini")):
        info = v3_ai.AGENTS.get(name) or {}
        if name == "gemini":
            result[name] = discover_gemini(info.get("bin"), refresh=refresh)
        else:
            result[name] = local_catalog(name, bool(info.get("installed")))
    return result
