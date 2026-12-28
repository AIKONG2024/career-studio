#!/usr/bin/env python3
"""CI 스모크용 흉내 Claude CLI (외부 AI 호출 없음, Windows .cmd 및 Mac/Linux 실행 파일 생성 지원)."""
import json
import os
import pathlib
import stat
import sys


def create_fake_claude_bin(bin_dir: pathlib.Path) -> pathlib.Path:
    """bin_dir 안에 현재 운영체제에서 PATH로 찾을 수 있는 흉내 claude 명령을 만든다."""
    bin_dir = pathlib.Path(bin_dir)
    bin_dir.mkdir(parents=True, exist_ok=True)
    script_path = pathlib.Path(__file__).resolve()
    if os.name == "nt":
        cmd_path = bin_dir / "claude.cmd"
        cmd_path.write_text(
            f'@echo off\r\nset PYTHONUTF8=1\r\nset PYTHONIOENCODING=utf-8\r\n"{sys.executable}" "{script_path}" %*\r\n',
            encoding="utf-8",
        )
        return cmd_path
    exe_path = bin_dir / "claude"
    exe_path.write_text(
        f'#!/bin/sh\nexport PYTHONUTF8=1\nexport PYTHONIOENCODING=utf-8\nexec "{sys.executable}" "{script_path}" "$@"\n',
        encoding="utf-8",
    )
    exe_path.chmod(exe_path.stat().st_mode | stat.S_IEXEC)
    return exe_path


def main() -> int:
    for stream in (sys.stdin, sys.stdout, sys.stderr):
        if stream is not None and hasattr(stream, "reconfigure"):
            try:
                stream.reconfigure(encoding="utf-8", errors="replace")
            except (OSError, ValueError, AttributeError):
                pass

    _ = sys.stdin.read()

    draft_text = (
        "현장 데이터 품질 기준을 먼저 맞추고 운영 안정성을 높이는 일에 관심이 커 가상정밀 AI 엔지니어 직무에 지원했습니다.\n\n"
        "프로젝트를 진행하며 센서 데이터 이상치 때문에 모델 정확도가 정체된 문제를 겪었습니다. "
        "원인을 찾기 위해 원본 로그와 현장 판정 기준을 직접 대조했고, 기준이 어긋난 항목을 정리해 전처리 규칙을 다시 세웠습니다. "
        "그 결과 팀 전체가 같은 기준으로 데이터를 검증할 수 있었고 반복 작업을 줄였습니다.\n\n"
        "입사 후에도 현장의 기준을 먼저 확인하고 검증 가능한 자동화 파이프라인을 만들어 가상정밀 공정 운영에 기여하겠습니다."
    )
    payload = {
        "note": "CI 흉내 AI 자소서 초안",
        "text": draft_text,
    }
    full_reply = (
        "연습 경험을 바탕으로 지원 동기 초안을 정리해 보았습니다.\n\n"
        "```v3-cover-draft\n"
        + json.dumps(payload, ensure_ascii=False)
        + "\n```"
    )
    session_id = "ci-fake-session-001"
    print(json.dumps({"type": "system", "subtype": "init", "session_id": session_id}, ensure_ascii=False), flush=True)
    print(
        json.dumps(
            {
                "type": "stream_event",
                "event": {"type": "content_block_delta", "delta": {"type": "text_delta", "text": full_reply}},
            },
            ensure_ascii=False,
        ),
        flush=True,
    )
    print(
        json.dumps(
            {"type": "result", "subtype": "success", "result": full_reply, "session_id": session_id},
            ensure_ascii=False,
        ),
        flush=True,
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
