#!/usr/bin/env python3
"""Check relative Markdown links and heading anchors in repository docs.

This is a lightweight checker for repository documentation, not a full
CommonMark parser. It supports inline links, fenced code blocks, inline code
spans, and HTML comments. Setext headings, multiline link labels, and code
fences nested in blockquotes or list items are not parsed specially.
"""

from __future__ import annotations

import os
import re
import subprocess
import sys
from pathlib import Path
from urllib.parse import unquote

ROOT = Path(__file__).resolve().parents[1]
SKIP_DIRS = {
    ".git",
    ".hypothesis",
    ".mypy_cache",
    ".opencode",
    ".pytest_cache",
    ".ruff_cache",
    ".tox",
    ".venv",
    "__pycache__",
    "build",
    "dist",
    "htmlcov",
    "node_modules",
    "venv",
}
SCHEME_RE = re.compile(r"^[A-Za-z][A-Za-z0-9+.-]*:")
HEADING_RE = re.compile(r"^(#{1,6})\s+(.*)$")
OPEN_FENCE_RE = re.compile(r"^ {0,3}(`{3,}|~{3,})(.*)$")
CLOSE_FENCE_RE = re.compile(r"^ {0,3}(`{3,}|~{3,})\s*$")
ESCAPE_RE = re.compile(r'\\([!"#$%&\'()*+,\-./:;<=>?@\[\\\]^_`{|}~])')
MARKDOWN_LINK_RE = re.compile(r"!?\[([^\]]*)\]\([^)]*\)")
CLOSING_HASHES_RE = re.compile(r"\s+#+\s*$")


def _markdown_files(args: list[str]) -> list[Path]:
    if args:
        files = []
        invalid = []
        for arg in args:
            path = Path(arg).resolve()
            if path.suffix.lower() != ".md" or not path.is_file():
                invalid.append(arg)
            else:
                files.append(path)
        if invalid:
            raise ValueError(
                "invalid Markdown path(s): " + ", ".join(repr(arg) for arg in invalid)
            )
        return sorted(files)

    try:
        result = subprocess.run(
            [
                "git",
                "-C",
                str(ROOT),
                "ls-files",
                "-z",
                "--cached",
                "--others",
                "--exclude-standard",
                "--",
                "*.md",
            ],
            check=True,
            capture_output=True,
        )
    except (OSError, subprocess.CalledProcessError):
        files = []
        for path in ROOT.rglob("*.md"):
            parts = path.relative_to(ROOT).parts
            if any(part in SKIP_DIRS or part.endswith(".egg-info") for part in parts):
                continue
            files.append(path.resolve())
        return sorted(files)

    files = []
    for name in result.stdout.split(b"\0"):
        if not name:
            continue
        path = (ROOT / os.fsdecode(name)).resolve()
        if path.is_file():
            files.append(path)
    return sorted(files)


def _strip_html_comments(line: str, in_comment: bool) -> tuple[str, bool]:
    result: list[str] = []
    index = 0
    while index < len(line):
        if in_comment:
            end = line.find("-->", index)
            if end == -1:
                return "".join(result), True
            index = end + 3
            in_comment = False
            continue
        start = line.find("<!--", index)
        if start == -1:
            result.append(line[index:])
            break
        result.append(line[index:start])
        end = line.find("-->", start + 4)
        if end == -1:
            return "".join(result), True
        index = end + 3
    return "".join(result), in_comment


def _iter_visible_lines(text: str):
    fence_char = None
    fence_len = 0
    in_comment = False
    for line_no, line in enumerate(text.splitlines(), start=1):
        if fence_char is None:
            match = OPEN_FENCE_RE.match(line)
            if match:
                marker, info = match.group(1), match.group(2)
                if marker[0] == "`" and "`" in info:
                    line, in_comment = _strip_html_comments(line, in_comment)
                    yield line_no, line
                    continue
                fence_char = marker[0]
                fence_len = len(marker)
                continue
        else:
            match = CLOSE_FENCE_RE.match(line)
            if match and match.group(1)[0] == fence_char and len(match.group(1)) >= fence_len:
                fence_char = None
                fence_len = 0
                continue
        if fence_char is None:
            line, in_comment = _strip_html_comments(line, in_comment)
            yield line_no, line


def _strip_inline_code(line: str) -> str:
    chars = list(line)
    index = 0
    length = len(line)
    while index < length:
        if line[index] != "`" or _is_escaped(line, index):
            index += 1
            continue
        start = index
        while index < length and line[index] == "`":
            index += 1
        run = index - start
        search = index
        while search < length:
            if line[search] != "`" or _is_escaped(line, search):
                search += 1
                continue
            end = search
            while end < length and line[end] == "`":
                end += 1
            if end - search == run:
                for pos in range(start, end):
                    chars[pos] = " "
                index = end
                break
            search = end
        else:
            index = search
    return "".join(chars)


def _is_escaped(line: str, index: int) -> bool:
    backslashes = 0
    index -= 1
    while index >= 0 and line[index] == "\\":
        backslashes += 1
        index -= 1
    return backslashes % 2 == 1


def _find_label_start(line: str, marker: int) -> int | None:
    depth = 0
    index = marker - 1
    while index >= 0:
        if _is_escaped(line, index):
            index -= 1
            continue
        if line[index] == "]":
            depth += 1
        elif line[index] == "[":
            if depth == 0:
                return index
            depth -= 1
        index -= 1
    return None


def _consume_link_end(line: str, index: int) -> int | None:
    n = len(line)
    while index < n and line[index].isspace():
        index += 1
    if index < n and line[index] == ")":
        return index + 1
    if index < n and line[index] in "\"'":
        quote = line[index]
        index += 1
        while index < n:
            if line[index] == "\\" and index + 1 < n:
                index += 2
                continue
            if line[index] == quote:
                index += 1
                break
            index += 1
        else:
            return None
        while index < n and line[index].isspace():
            index += 1
        if index < n and line[index] == ")":
            return index + 1
    return None


def _iter_link_targets(line: str):
    index = 0
    n = len(line)
    while True:
        marker = line.find("](", index)
        if marker == -1:
            return
        if _is_escaped(line, marker) or _find_label_start(line, marker) is None:
            index = marker + 2
            continue

        pos = marker + 2
        while pos < n and line[pos].isspace():
            pos += 1
        if pos >= n:
            return

        if line[pos] == "<":
            end = pos + 1
            while end < n and line[end] != ">":
                if line[end] == "\\" and end + 1 < n:
                    end += 2
                else:
                    end += 1
            if end >= n:
                index = marker + 2
                continue
            target = line[pos + 1 : end]
            after = _consume_link_end(line, end + 1)
            if after is None:
                index = marker + 2
                continue
            yield target
            index = after
            continue

        end = pos
        depth = 0
        while end < n:
            char = line[end]
            if char == "\\" and end + 1 < n:
                end += 2
                continue
            if char == "(":
                depth += 1
            elif char == ")":
                if depth == 0:
                    break
                depth -= 1
            elif char.isspace() and depth == 0:
                break
            end += 1

        if end >= n:
            index = marker + 2
            continue
        after = _consume_link_end(line, end)
        if after is None:
            index = marker + 2
            continue
        yield line[pos:end]
        index = after


def _heading_slugs(text: str) -> set[str]:
    slugs: set[str] = set()
    counts: dict[str, int] = {}
    for _, line in _iter_visible_lines(text):
        match = HEADING_RE.match(line)
        if not match:
            continue
        heading = CLOSING_HASHES_RE.sub("", match.group(2).strip())
        heading = MARKDOWN_LINK_RE.sub(r"\1", heading).lower()
        base = re.sub(r"[^\w\s-]", "", heading)
        base = re.sub(r"\s", "-", base)
        count = counts.get(base, 0)
        counts[base] = count + 1
        slugs.add(base if count == 0 else f"{base}-{count}")
    return slugs


def _check_file(path: Path, errors: list[str]) -> None:
    try:
        rel = path.relative_to(ROOT)
    except ValueError:
        rel = path
    try:
        text = path.read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError) as exc:
        errors.append(f"{rel}: cannot read file: {exc}")
        return
    slug_cache: dict[Path, set[str]] = {}

    for line_no, line in _iter_visible_lines(text):
        for raw_target in _iter_link_targets(_strip_inline_code(line)):
            target = ESCAPE_RE.sub(r"\1", raw_target.strip())
            if target.startswith("<") and target.endswith(">"):
                target = target[1:-1].strip()
            if not target or target.startswith("//") or SCHEME_RE.match(target):
                continue

            path_part, _, anchor = target.partition("#")
            path_part = path_part.partition("?")[0]
            if path_part.startswith("/"):
                errors.append(f"{rel}:{line_no}: {target}: use a relative link, not a root path")
                continue

            target_path = path if not path_part else path.parent / unquote(path_part)
            target_path = target_path.resolve()
            if not target_path.exists():
                errors.append(f"{rel}:{line_no}: {target}: target does not exist")
                continue
            if not anchor or not target_path.is_file():
                continue
            if target_path.suffix.lower() != ".md":
                continue
            slugs = slug_cache.get(target_path)
            if slugs is None:
                try:
                    target_text = target_path.read_text(encoding="utf-8")
                except (OSError, UnicodeDecodeError) as exc:
                    errors.append(f"{rel}:{line_no}: {target}: cannot read target: {exc}")
                    continue
                slugs = _heading_slugs(target_text)
                slug_cache[target_path] = slugs
            if unquote(anchor).lower() not in slugs:
                errors.append(f"{rel}:{line_no}: {target}: heading anchor does not exist")


def main(argv: list[str]) -> int:
    try:
        files = _markdown_files(argv)
    except ValueError as exc:
        print(exc, file=sys.stderr)
        return 1
    errors: list[str] = []
    for path in files:
        _check_file(path, errors)
    for error in errors:
        print(error, file=sys.stderr)
    if errors:
        print(f"{len(errors)} broken Markdown link(s) found", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
