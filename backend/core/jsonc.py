"""A small, correct JSONC (JSON-with-comments) parser.

Why this module exists
----------------------
The legacy loader stripped comments with ``re.sub(r"//.*$", "", s, flags=re.M)``.
That regex is *string-unaware*: it happily deletes the second half of any value
that contains ``//`` -- for example ``"https://example.com"`` becomes
``"https:`` and the whole config then fails to parse (or, worse, parses into
something subtly wrong). Windows UNC paths (``\\\\server\\share``) and any URL in
a config were landmines.

This parser is a single-pass character scanner that tracks whether it is inside
a string literal, so ``//`` and ``/* */`` are only treated as comments when they
appear in structural (non-string) positions. It also tolerates trailing commas,
which are common in hand-edited config files.

The output is standard JSON text, handed to :func:`json.loads`.
"""

from __future__ import annotations

import json
from typing import Any


def strip_json_comments(text: str) -> str:
    """Remove ``//`` line comments and ``/* */`` block comments from JSONC text.

    String literals (including escaped quotes) are preserved verbatim, so a
    ``//`` inside a string -- e.g. a URL -- is never mistaken for a comment.

    :param text: JSONC source text.
    :return: Equivalent JSON text with comments replaced by nothing.
    """
    out: list[str] = []
    i = 0
    n = len(text)
    in_string = False
    string_quote = ""

    while i < n:
        ch = text[i]

        if in_string:
            out.append(ch)
            if ch == "\\" and i + 1 < n:
                # Preserve the escaped character verbatim (e.g. \" or \\).
                out.append(text[i + 1])
                i += 2
                continue
            if ch == string_quote:
                in_string = False
            i += 1
            continue

        # Not inside a string.
        if ch in ('"', "'"):
            in_string = True
            string_quote = ch
            out.append(ch)
            i += 1
            continue

        # Line comment: // ... end-of-line
        if ch == "/" and i + 1 < n and text[i + 1] == "/":
            i += 2
            while i < n and text[i] not in ("\n", "\r"):
                i += 1
            continue

        # Block comment: /* ... */
        if ch == "/" and i + 1 < n and text[i + 1] == "*":
            i += 2
            while i + 1 < n and not (text[i] == "*" and text[i + 1] == "/"):
                i += 1
            i += 2  # Skip closing */
            continue

        out.append(ch)
        i += 1

    return "".join(out)


def strip_trailing_commas(text: str) -> str:
    """Remove trailing commas that precede a closing ``}`` or ``]``.

    Runs after comment stripping and is likewise string-aware.

    :param text: JSON text (comments already removed).
    :return: JSON text with trailing commas removed.
    """
    out: list[str] = []
    i = 0
    n = len(text)
    in_string = False
    string_quote = ""

    while i < n:
        ch = text[i]

        if in_string:
            out.append(ch)
            if ch == "\\" and i + 1 < n:
                out.append(text[i + 1])
                i += 2
                continue
            if ch == string_quote:
                in_string = False
            i += 1
            continue

        if ch in ('"', "'"):
            in_string = True
            string_quote = ch
            out.append(ch)
            i += 1
            continue

        if ch == ",":
            # Look ahead past whitespace for a closing bracket.
            j = i + 1
            while j < n and text[j] in " \t\r\n":
                j += 1
            if j < n and text[j] in ("}", "]"):
                # Drop this comma.
                i += 1
                continue

        out.append(ch)
        i += 1

    return "".join(out)


def loads(text: str) -> Any:
    """Parse JSONC text into a Python object.

    :param text: JSONC source text.
    :return: The decoded Python object (typically a ``dict``).
    :raises json.JSONDecodeError: If the cleaned text is not valid JSON.
    """
    cleaned = strip_trailing_commas(strip_json_comments(text))
    return json.loads(cleaned)
