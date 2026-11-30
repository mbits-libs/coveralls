# Copyright (c) 2026 Marcin Zdun
# This code is licensed under MIT license (see LICENSE for details)

"""
Lines no test is meant to reach, found from the code and its counters,
instead of GCOV_EXCL_* markers. Each rule gives the blocks to exclude, which
are erased together with the blocks of the markers; a function left with no
lines is dropped from the report as well.

``exception-braces``
    GCC gives the ``}`` of a scope a line of its own: the code destroying
    the locals, when an exception leaves the scope. After a ``return``,
    ``co_return`` or ``throw``, which ran, the brace is reached only by such
    an exception, so it stays missed however good the tests are::

        std::vector<int> result{};
        ...
        return result;
    }                       <- missed

    A brace after a ``return``, which never ran, stays as it is.

``virtual-defaults``
    A ``virtual`` function with a body (not an ``override`` or ``final``)
    is what an implementation gets, if it does not care about the call.
    With every implementation caring, the default is never called::

        struct ui {
            virtual void handle(event const& ev) = 0;
            virtual bool wants_mouse() const noexcept { return false; }  <- missed
        };

    All of the function, from ``virtual`` to the brace closing its body, is
    excluded, if none of its lines ran.
"""

import re
from typing import Callable

from cov.excludes import excl_block

CLOSING_BRACE = re.compile(r"^[\s)]*}[\s);,]*$")
EXIT_STATEMENT = re.compile(r"^\s*(?:return|co_return|throw)\b")
LINE_COMMENT = re.compile(r"//.*$")
VIRTUAL = re.compile(r"^\s*virtual\b")
OVERRIDE = re.compile(r"\b(?:override|final)\b")

# line numbers of the rules are 1-based, as in the counters; `text[no - 1]`
Rule = Callable[[dict[int, int], list[str]], list[excl_block]]


def _code_of(line: str) -> str:
    """The line without its `//` comment and the whitespace around."""
    return LINE_COMMENT.sub("", line).strip()


def _previous_code_line(text: list[str], line_no: int) -> int | None:
    """Number of the nearest line above `line_no` with any code on it."""
    line_no -= 1
    while line_no > 0:
        if _code_of(text[line_no - 1]):
            return line_no
        line_no -= 1
    return None


def _statement_start(text: list[str], last: int) -> int:
    """Number of the first line of the statement ending at `last`: going
    up, while the line above does not end a statement or open/close a
    block."""
    line_no = last
    while line_no > 1:
        above = _code_of(text[line_no - 2])
        if not above or above.endswith((";", "{", "}", ":")):
            break
        line_no -= 1
    return line_no


def exception_braces(coverage: dict[int, int], text: list[str]) -> list[excl_block]:
    result: list[excl_block] = []
    for line_no, count in sorted(coverage.items()):
        if count != 0 or line_no > len(text):
            continue
        if not CLOSING_BRACE.match(text[line_no - 1]):
            continue
        last = _previous_code_line(text, line_no)
        if last is None or not _code_of(text[last - 1]).endswith(";"):
            continue
        first = _statement_start(text, last)
        if EXIT_STATEMENT.match(text[first - 1]) and coverage.get(first):
            result.append(excl_block(line_no, line_no))
    return result


def _function_body(text: list[str], first: int) -> int | None:
    """Number of the line closing the body of the function declared at
    `first`, or None, if there is no body (`= 0;`, `= default;`, ...)."""
    depth = 0
    opened = False
    for line_no in range(first, len(text) + 1):
        for char in _code_of(text[line_no - 1]):
            if char == ";" and not opened:
                return None
            if char == "{":
                depth += 1
                opened = True
            elif char == "}":
                depth -= 1
                if opened and depth == 0:
                    return line_no
    return None


def virtual_defaults(coverage: dict[int, int], text: list[str]) -> list[excl_block]:
    result: list[excl_block] = []
    for line_no, count in sorted(coverage.items()):
        if count != 0 or line_no > len(text):
            continue
        if not VIRTUAL.match(text[line_no - 1]):
            continue
        last = _function_body(text, line_no)
        if last is None:
            continue
        declaration = " ".join(_code_of(line) for line in text[line_no - 1 : last])
        if OVERRIDE.search(declaration.split("{", 1)[0]):
            continue
        if any(coverage.get(line) for line in range(line_no, last + 1)):
            continue
        result.append(excl_block(line_no, last))
    return result


RULES: dict[str, Rule] = {
    "exception-braces": exception_braces,
    "virtual-defaults": virtual_defaults,
}


def find_rule_blocks(
    rules: list[str], coverage: dict[int, int], text: list[str]
) -> list[excl_block]:
    result: list[excl_block] = []
    for name in rules:
        result.extend(RULES[name](coverage, text))
    return result
