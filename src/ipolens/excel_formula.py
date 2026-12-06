"""Evaluate the Excel formulas this service writes.

The check is Decimal arithmetic, the same arithmetic as the calculation engine.
Excel's own binary float is not what the test compares. openpyxl does not
evaluate a workbook, so the parity test runs this module.
"""

import re
from decimal import Decimal

from openpyxl.utils.cell import column_index_from_string, coordinate_from_string
from openpyxl.workbook.workbook import Workbook

_TOKEN = re.compile(
    r"\s+|(?P<num>\d+(?:\.\d+)?)|(?P<str>\"(?:[^\"]|\"\")*\")|(?P<cmp>[A-Za-z_][A-Za-z0-9_]*)|"
    r"(?P<cell>(?:'(?:[^']+)'|[A-Za-z0-9_]+)!\$?[A-Z]{1,3}\$?\d+(?::\$?[A-Z]{1,3}\$?\d+)?)|"
    r"(?P<ref>\$?[A-Z]{1,3}\$?\d+(?::\$?[A-Z]{1,3}\$?\d+)?)|(?P<op>[\+\-\*/\^(),])"
)
_ATTR = re.compile(
    r"^(?:'(?P<q>[^']+)'|(?P<bare>[A-Za-z0-9_ ]+))!"
    r"\$?(?P<c1>[A-Z]+)\$?(?P<r1>\d+)"
    r"(?::\$?(?P<c2>[A-Z]+)\$?(?P<r2>\d+))?$"
)


class FormulaError(Exception):
    pass


def evaluate_formula(workbook: Workbook, sheet_name: str, formula: str) -> Decimal:
    if not isinstance(formula, str) or not formula.startswith("="):
        raise FormulaError("not a formula")
    tokens = _tokenize(formula[1:])
    parser = _Parser(tokens, workbook, sheet_name, stack=set())
    value = parser.parse_expr()
    parser.expect_end()
    return _as_decimal(value)


def _tokenize(source: str) -> list[tuple[str, str]]:
    tokens: list[tuple[str, str]] = []
    index = 0
    while index < len(source):
        match = _TOKEN.match(source, index)
        if match is None:
            raise FormulaError(f"cannot read formula at {source[index : index + 12]!r}")
        index = match.end()
        if match.group(0).isspace():
            continue
        kind = next(name for name, value in match.groupdict().items() if value is not None)
        tokens.append((kind, match.group(0)))
    return tokens


class _Parser:
    def __init__(
        self, tokens: list[tuple[str, str]], workbook: Workbook, sheet: str, stack: set[tuple]
    ) -> None:
        self.tokens = tokens
        self.position = 0
        self.workbook = workbook
        self.sheet = sheet
        self.stack = stack

    def peek(self) -> tuple[str, str] | None:
        if self.position >= len(self.tokens):
            return None
        return self.tokens[self.position]

    def pop(self) -> tuple[str, str]:
        token = self.peek()
        if token is None:
            raise FormulaError("formula ended early")
        self.position += 1
        return token

    def expect_end(self) -> None:
        if self.peek() is not None:
            raise FormulaError("unexpected trailing formula")

    def parse_expr(self):
        value = self.parse_term()
        while self.peek() and self.peek()[1] in {"+", "-"}:
            op = self.pop()[1]
            right = self.parse_term()
            value = (
                _as_decimal(value) + _as_decimal(right)
                if op == "+"
                else _as_decimal(value) - _as_decimal(right)
            )
        return value

    def parse_term(self):
        value = self.parse_power()
        while self.peek() and self.peek()[1] in {"*", "/"}:
            op = self.pop()[1]
            right = self.parse_power()
            if op == "*":
                value = _as_decimal(value) * _as_decimal(right)
            else:
                denom = _as_decimal(right)
                if denom == 0:
                    raise FormulaError("division by zero")
                value = _as_decimal(value) / denom
        return value

    def parse_power(self):
        value = self.parse_factor()
        if self.peek() and self.peek()[1] == "^":
            self.pop()
            exponent = self.parse_power()
            value = _as_decimal(value) ** _as_decimal(exponent)
        return value

    def parse_factor(self):
        token = self.peek()
        if token is None:
            raise FormulaError("missing value")
        if token[1] == "-":
            self.pop()
            return -_as_decimal(self.parse_factor())
        if token[1] == "+":
            self.pop()
            return self.parse_factor()
        if token[1] == "(":
            self.pop()
            value = self.parse_expr()
            closing = self.pop()
            if closing[1] != ")":
                raise FormulaError("missing closing parenthesis")
            return value
        return self.parse_atom()

    def parse_atom(self):
        kind, text = self.pop()
        if kind == "num":
            return Decimal(text)
        if kind == "str":
            return text[1:-1].replace('""', '"')
        if kind in {"cmp", "cell", "ref"}:
            if kind == "cmp" and self.peek() and self.peek()[1] == "(":
                return self._call(text)
            if kind == "cmp":
                return self._name(text)
            return self._ref(text)
        raise FormulaError(f"unexpected {text}")

    def _call(self, name: str):
        self.pop()  # (
        args = []
        if not (self.peek() and self.peek()[1] == ")"):
            while True:
                args.append(
                    self.parse_expr() if name.upper() != "SUMIF" or len(args) != 1 else self._sumif_criteria()
                )
                if self.peek() and self.peek()[1] == ",":
                    self.pop()
                    continue
                break
        closing = self.pop()
        if closing[1] != ")":
            raise FormulaError("missing closing parenthesis")
        return _function(name, args)

    def _sumif_criteria(self):
        """The middle SUMIF argument is a string or a number, not a range expression."""
        token = self.peek()
        if token and token[0] == "str":
            return self.parse_atom()
        return self.parse_expr()

    def _name(self, name: str):
        defined = self.workbook.defined_names.get(name)
        if defined is None:
            raise FormulaError(f"unknown name {name}")
        return self._attr(defined.attr_text)

    def _ref(self, text: str):
        if "!" in text:
            return self._attr(text)
        if ":" in text:
            start, end = text.split(":")
            return self._range(self.sheet, start, end)
        return self._cell(self.sheet, text)

    def _attr(self, attr: str):
        match = _ATTR.match(attr.replace("$", ""))
        if match is None:
            raise FormulaError(f"cannot read reference {attr}")
        sheet = match.group("q") or match.group("bare")
        start = f"{match.group('c1')}{match.group('r1')}"
        if match.group("c2"):
            end = f"{match.group('c2')}{match.group('r2')}"
            return self._range(sheet, start, end)
        return self._cell(sheet, start)

    def _range(self, sheet: str, start: str, end: str) -> list:
        worksheet = self.workbook[sheet]
        start_col, start_row = _coord(start)
        end_col, end_row = _coord(end)
        values = []
        for row in range(min(start_row, end_row), max(start_row, end_row) + 1):
            for col in range(min(start_col, end_col), max(start_col, end_col) + 1):
                values.append(self._value(worksheet, col, row))
        return values

    def _cell(self, sheet: str, ref: str):
        col, row = _coord(ref)
        return self._value(self.workbook[sheet], col, row)

    def _value(self, worksheet, col: int, row: int):
        key = (worksheet.title, col, row)
        if key in self.stack:
            raise FormulaError("circular formula")
        cell = worksheet.cell(row, col)
        value = cell.value
        if isinstance(value, str) and value.startswith("="):
            self.stack.add(key)
            try:
                parser = _Parser(_tokenize(value[1:]), self.workbook, worksheet.title, self.stack)
                parsed = parser.parse_expr()
                parser.expect_end()
            finally:
                self.stack.discard(key)
            return parsed
        return value


def _function(name: str, args: list):
    upper = name.upper()
    if upper == "SUM":
        total = Decimal(0)
        for arg in args:
            for item in _flatten(arg):
                if item is None or item == "":
                    continue
                total += _as_decimal(item)
        return total
    if upper == "LARGE":
        if len(args) != 2:
            raise FormulaError("LARGE needs a range and a position")
        values = sorted((_as_decimal(item) for item in _flatten(args[0])), reverse=True)
        position = int(_as_decimal(args[1]))
        if position < 1 or position > len(values):
            raise FormulaError("LARGE position is outside the range")
        return values[position - 1]
    if upper == "MEDIAN":
        values = sorted(_as_decimal(item) for item in _flatten(args[0] if len(args) == 1 else args))
        if not values:
            raise FormulaError("MEDIAN of an empty range")
        count = len(values)
        mid = count // 2
        if count % 2 == 1:
            return values[mid]
        return (values[mid - 1] + values[mid]) / 2
    if upper == "SUMIF":
        if len(args) != 3:
            raise FormulaError("SUMIF needs a range, a criteria, and a sum range")
        criteria = str(args[1]).casefold()
        left = list(_flatten(args[0]))
        right = list(_flatten(args[2]))
        if len(left) != len(right):
            raise FormulaError("SUMIF ranges differ in length")
        total = Decimal(0)
        for label, amount in zip(left, right, strict=True):
            if str(label).casefold() == criteria:
                total += _as_decimal(amount)
        return total
    raise FormulaError(f"unsupported function {name}")


def _flatten(value):
    if isinstance(value, list):
        for item in value:
            yield from _flatten(item)
        return
    yield value


def _as_decimal(value) -> Decimal:
    if isinstance(value, Decimal):
        return value
    if isinstance(value, bool):
        raise FormulaError("a boolean is not a number")
    if isinstance(value, int):
        return Decimal(value)
    if isinstance(value, float):
        if value.is_integer() and abs(value) < 2**53:
            return Decimal(int(value))
        return Decimal(str(value))
    if isinstance(value, str):
        try:
            return Decimal(value.replace(",", ""))
        except Exception as exc:
            raise FormulaError(f"not a number: {value}") from exc
    raise FormulaError(f"not a number: {value!r}")


def _coord(ref: str) -> tuple[int, int]:
    letters, row = coordinate_from_string(ref.replace("$", ""))
    return column_index_from_string(letters), row
