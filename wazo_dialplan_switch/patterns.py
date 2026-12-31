# Copyright 2026 The Wazo Authors  (see the AUTHORS file)
# SPDX-License-Identifier: GPL-3.0+

"""Asterisk extension patterns (``_NXX.``), enough to detect a collision."""

import re

_CLASSES = {"X": "[0-9]", "Z": "[1-9]", "N": "[2-9]"}
_BRACKET = re.compile(r"\[([0-9A-Za-z*#-]+)\]")


def _to_regex(pattern: str) -> re.Pattern[str]:
    body = pattern[1:]
    out = []
    i = 0
    while i < len(body):
        char = body[i]
        if char in _CLASSES:
            out.append(_CLASSES[char])
        elif char == ".":
            out.append(".+")
        elif char == "!":
            out.append(".*")
        elif char == "-":
            pass  # ignored by Asterisk
        elif char == "[":
            match = _BRACKET.match(body, i)
            if match is None:
                raise ValueError(f"invalid pattern: {pattern!r}")
            out.append(match.group(0))
            i = match.end()
            continue
        else:
            out.append(re.escape(char))
        i += 1
    return re.compile("".join(out))


def matches(pattern: str, exten: str) -> bool:
    """True if ``exten`` is dialed by ``pattern`` (a literal or a ``_`` pattern)."""
    if not pattern.startswith("_"):
        return pattern == exten
    try:
        return _to_regex(pattern).fullmatch(exten) is not None
    except (ValueError, re.error):
        # A pattern we cannot read is treated as a collision: safer to skip the code.
        return True
