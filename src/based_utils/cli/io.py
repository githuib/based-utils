from __future__ import annotations

import re
import sys
from collections import UserString
from functools import cache
from itertools import zip_longest
from os import get_terminal_size
from typing import TYPE_CHECKING, Self, SupportsIndex
from unicodedata import east_asian_width

from based_utils.data import filled_empty, resample

if TYPE_CHECKING:
    from collections.abc import Callable, Iterable, Iterator, Sequence


type Lines = Iterable[str]


_ANSI_ESCAPE = "\x1b"


def ansi_escape(s: str) -> str:
    return f"{_ANSI_ESCAPE}[{s}"


def ansi_style(*values: int) -> str:
    return ansi_escape(f"{';'.join(str(v) for v in values)}m")


_ANSI_STYLE_REGEX = re.compile(rf"{_ANSI_ESCAPE}\[\d+(;\d+)*m")


type StringStyler = Callable[[str], str]


def strip_ansi_style(s: str) -> str:
    return _ANSI_STYLE_REGEX.sub("", s)


def apply_ansi_style(*values: int) -> StringStyler:
    def wrapper(s: str) -> str:
        return f"{ansi_style(*values)}{s}{ansi_style(0)}"

    return wrapper


@cache
def term_size() -> tuple[int, int]:
    width, height = get_terminal_size()
    return width, height


_LINE_UP = ansi_escape("A")
_LINE_CLEAR = ansi_escape("2K")


def clear_lines(amount: int) -> None:
    for _ in range(amount):
        sys.stdout.write(_LINE_UP + _LINE_CLEAR)


def write_lines(lines: Iterable, *, crop_to_term: bool = False) -> int:
    block = [str(line) for line in lines]

    if crop_to_term:
        w, h, ts = max(len(r) for r in block), len(block), term_size()
        block = [line.ljust(w) for line in block]
        block = ["".join(block[y][x] for x, y in r) for r in resample((w, h), ts)]

    for line in block:
        sys.stdout.write(f"{line}\n")
    return len(block)


def visual_string_width(s: str) -> int:
    """
    Width a string would take in terminal output.

    >>> s, e = "Hello!", "🫠"
    >>> visual_string_width(s)
    6
    >>> visual_string_width(e)
    2
    >>> visual_string_width(f"{s} {e}")
    9
    """
    return sum(2 if east_asian_width(c) == "W" else 1 for c in strip_ansi_style(s))


class _TerminalStr(UserString):
    def __init__(self, seq: object) -> None:
        super().__init__(seq)

    def __len__(self) -> int:
        return visual_string_width(self.data)

    @property
    def _raw_len(self) -> int:
        return len(self.data)

    @property
    def _len_diff(self) -> int:
        return len(self) - self._raw_len

    def ljust(self, width: SupportsIndex, fillchar: str = " ") -> Self:
        return self.__class__(self.data.ljust(int(width) - self._len_diff, fillchar))

    def rjust(self, width: SupportsIndex, fillchar: str = " ") -> Self:
        return self.__class__(self.data.rjust(int(width) - self._len_diff, fillchar))

    def center(self, width: SupportsIndex, fillchar: str = " ") -> Self:
        return self.__class__(self.data.center(int(width) - self._len_diff, fillchar))


class Table:
    def __init__(
        self,
        min_columns_widths: Iterable[int] = None,
        column_splits: Sequence[int] = None,
        style_table: Callable[[str], str] = None,
    ) -> None:
        self._min_columns_widths = min_columns_widths or []
        self._column_splits = column_splits or []
        self._style_table_cb = style_table

    def __call__(self, *table_rows: Iterable[object]) -> Iterator[str]:
        first, *rest = [tr for tr in table_rows if tr]
        trs: list[Iterable[object]] = [[], first, [], *rest, []]
        tr_strings = [[_TerminalStr(v) for v in tr] for tr in trs]
        rows = list(filled_empty(tr_strings, _TerminalStr("")))
        for r, row in enumerate(rows):
            yield "".join(self._row(row, r, len(rows) - 1, self._column_widths(rows)))

    def _style_table(self, table_element: str) -> str:
        if self._style_table_cb:
            return self._style_table_cb(table_element)
        return table_element

    def _column_widths(self, rows: Iterable[Iterable[_TerminalStr]]) -> Iterator[int]:
        max_cw = [max(len(s) for s in col) for col in zip(*rows, strict=True)]
        for cw, min_w in zip_longest(max_cw, self._min_columns_widths, fillvalue=0):
            yield max(cw, min_w)

    def _row(
        self,
        row: Sequence[_TerminalStr],
        current_row: int,
        last_row: int,
        column_widths: Iterable[int],
    ) -> Iterator[str]:
        is_first = current_row == 0
        is_second = current_row == 2
        is_last = current_row == last_row
        is_table = is_first or is_second or is_last

        def left() -> str:
            return self._style_table(
                "╔" if is_first else "╠" if is_second else "╚" if is_last else "║"
            )

        def right() -> str:
            return self._style_table(
                "╗" if is_first else "╣" if is_second else "╝" if is_last else "║"
            )

        def center() -> str:
            return self._style_table(
                "╦" if is_first else "╬" if is_second else "╩" if is_last else "║"
            )

        yield left()

        for c, (s, w) in enumerate(zip(row, column_widths, strict=True), 1):
            line = ""
            line += self._style_table("═") * (w + 2) if is_table else f" {s.ljust(w)} "
            line += (
                f"{right()}  {left()}"
                if c in self._column_splits
                else right()
                if c == len(row)
                else center()
            )
            yield line
