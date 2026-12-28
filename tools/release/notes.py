#!/usr/bin/env python3
"""tools/release/CHANGELOG.md 에서 판의 절을 읽는다. 릴리스 설명과 studio.json 의 짧은 글은 여기서만 나온다.

  python3 tools/release/notes.py body <판>     릴리스 설명(그 판의 절 + release_footer.md)을 찍는다
"""
from pathlib import Path
import re
import sys

ROOT = Path(__file__).resolve().parents[2]
SHORT_LIMIT = 200       # 받는 쪽도 200자를 넘으면 버린다(upgrade.py). 0.2.5 까지는 studio.json 을 4096바이트만 읽는다
_HEAD = re.compile(r"^## +(\d+\.\d+\.\d+)\b.*$", re.M)


class NotesError(ValueError):
    pass


def section(version, root=ROOT):
    path = Path(root) / "tools/release/CHANGELOG.md"
    text = path.read_text(encoding="utf-8")
    for head in _HEAD.finditer(text):
        if head.group(1) == version:
            end = re.compile(r"^## ", re.M).search(text, head.end())
            body = text[head.end():end.start() if end else len(text)].strip()
            if body:
                return body
    raise NotesError("tools/release/CHANGELOG.md 에 %s 판의 바뀐 것이 없어요." % version)


def short(version, root=ROOT):
    """업데이트 단추 옆의 글. '짧게:' 줄이 없으면 빈 글."""
    found = re.search(r"^짧게: *(.+)$", section(version, root), re.M)
    text = found.group(1).strip() if found else ""
    if len(text) > SHORT_LIMIT:
        raise NotesError("'짧게' 는 %d자 안쪽이어야 해요." % SHORT_LIMIT)
    return text


def body(version, root=ROOT):
    changes = re.sub(r"^짧게:.*\n?", "", section(version, root), flags=re.M).strip()
    footer = (Path(root) / "tools/release/release_footer.md").read_text(encoding="utf-8").strip()
    return "## 바뀐 것\n\n%s\n\n%s\n" % (changes, footer)


if __name__ == "__main__":
    if len(sys.argv) != 3 or sys.argv[1] != "body":
        sys.exit(__doc__)
    try:
        sys.stdout.buffer.write(body(sys.argv[2]).encode("utf-8"))
    except (OSError, NotesError) as e:
        sys.exit("멈춤: %s" % e)
