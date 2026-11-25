"""Parser for ICU MessageFormat strings.

The parser produces an AST made of small dataclasses. It deliberately does not
try to be a formatter: formatting rules for plural categories differ between
locales and are outside the scope of a parser. Keeping the parser pure means
callers can reuse the AST with their own locale data.

Grammar accepted (a pragmatic subset of ICU MessageFormat):

    message      := (text | argument)*
    argument     := '{' argName '}' | '{' argName ',' argType '}'
                  | '{' argName ',' argType ',' argStyle '}'
    argType      := 'plural' | 'selectordinal' | 'select'
    argStyle     := pluralStyle | selectStyle
    pluralStyle  := (selector '{' message '}')+ offset?
    selectStyle  := (selector '{' message '}')+
    selector     := '=N' | identifier | 'offset:N'

Only the constructs above are recognised. Anything else raises
:class:`ParseError`. The choice to reject unknown argument types (rather than
passing them through as opaque text) is deliberate: silently accepting broken
input hides typos in message catalogs.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import List, Optional, Sequence, Tuple, Union


class ParseError(ValueError):
    """Raised when a message string cannot be parsed.

    The exception carries the position in the original string so callers can
    point at the offending character.
    """

    def __init__(self, message: str, position: int) -> None:
        super().__init__(f"{message} (at position {position})")
        self.message = message
        self.position = position


@dataclass
class Text:
    """Literal text that should be emitted verbatim."""

    value: str


@dataclass
class Argument:
    """A simple ``{name}`` argument."""

    name: str


@dataclass
class PluralCase:
    """One branch of a plural or selectordinal argument.

    ``selector`` is either an exact match like ``"=0"`` or a CLDR plural
    category such as ``"one"``. ``body`` is the parsed branch content.
    """

    selector: str
    body: List["Node"] = field(default_factory=list)


@dataclass
class SelectCase:
    """One branch of a select argument."""

    selector: str
    body: List["Node"] = field(default_factory=list)


@dataclass
class Plural:
    """A ``{name, plural, ...}`` argument."""

    name: str
    cases: List[PluralCase] = field(default_factory=list)
    offset: int = 0


@dataclass
class SelectOrdinal:
    """A ``{name, selectordinal, ...}`` argument."""

    name: str
    cases: List[PluralCase] = field(default_factory=list)
    offset: int = 0


@dataclass
class Select:
    """A ``{name, select, ...}`` argument."""

    name: str
    cases: List[SelectCase] = field(default_factory=list)


@dataclass
class Message:
    """A parsed message: a flat list of nodes."""

    nodes: List["Node"] = field(default_factory=list)


Node = Union[Text, Argument, Plural, SelectOrdinal, Select]


_WHITESPACE = " \t\r\n"


class MessageFormatParser:
    """Recursive-descent parser for ICU MessageFormat strings.

    The parser holds no mutable state between calls, so a single instance may
    be reused. It is not thread-safe by design; callers that need concurrency
    should create one parser per thread.
    """

    def __init__(self, source: str) -> None:
        self._source = source
        self._pos = 0

    @property
    def position(self) -> int:
        return self._pos

    def parse(self) -> Message:
        """Parse the whole source string into a :class:`Message`."""
        nodes = self._parse_message(stop_at_brace=False)
        self._skip_whitespace()
        if self._pos != len(self._source):
            raise ParseError("unexpected trailing input", self._pos)
        return Message(nodes)

    # ------------------------------------------------------------------
    # Internals
    # ------------------------------------------------------------------

    def _peek(self) -> Optional[str]:
        if self._pos < len(self._source):
            return self._source[self._pos]
        return None

    def _advance(self) -> str:
        ch = self._source[self._pos]
        self._pos += 1
        return ch

    def _skip_whitespace(self) -> None:
        while self._pos < len(self._source) and self._source[self._pos] in _WHITESPACE:
            self._pos += 1

    def _parse_message(self, stop_at_brace: bool) -> List[Node]:
        nodes: List[Node] = []
        text_start = self._pos
        while self._pos < len(self._source):
            ch = self._source[self._pos]
            if ch == "{":
                if self._pos > text_start:
                    nodes.append(Text(self._source[text_start:self._pos]))
                nodes.append(self._parse_argument())
                text_start = self._pos
            elif ch == "}":
                if stop_at_brace:
                    if self._pos > text_start:
                        nodes.append(Text(self._source[text_start:self._pos]))
                    return nodes
                raise ParseError("unmatched '}'", self._pos)
            else:
                self._pos += 1
        if self._pos > text_start:
            nodes.append(Text(self._source[text_start:self._pos]))
        if stop_at_brace:
            raise ParseError("unterminated argument", len(self._source))
        return nodes

    def _parse_argument(self) -> Node:
        assert self._source[self._pos] == "{"
        start = self._pos
        self._pos += 1
        self._skip_whitespace()
        name = self._parse_identifier()
        if not name:
            raise ParseError("expected argument name", start)
        self._skip_whitespace()
        ch = self._peek()
        if ch == "}":
            self._pos += 1
            return Argument(name)
        if ch != ",":
            raise ParseError("expected ',' or '}'", self._pos)
        self._pos += 1
        self._skip_whitespace()
        arg_type = self._parse_identifier()
        if arg_type == "plural":
            return self._parse_plural(name, SelectOrdinalCase=False)
        if arg_type == "selectordinal":
            return self._parse_plural(name, SelectOrdinalCase=True)
        if arg_type == "select":
            return self._parse_select(name)
        raise ParseError(f"unknown argument type {arg_type!r}", self._pos)

    def _parse_identifier(self) -> str:
        start = self._pos
        while self._pos < len(self._source):
            ch = self._source[self._pos]
            if ch.isalnum() or ch in "_-":
                self._pos += 1
            else:
                break
        return self._source[start:self._pos]

    def _parse_plural(self, name: str, SelectOrdinalCase: bool) -> Node:
        self._skip_whitespace()
        if self._peek() != ",":
            raise ParseError("expected ',' after plural type", self._pos)
        self._pos += 1
        cases: List[PluralCase] = []
        offset = 0
        while True:
            self._skip_whitespace()
            ch = self._peek()
            if ch is None:
                raise ParseError("unterminated plural argument", self._pos)
            if ch == "}":
                self._pos += 1
                break
            selector = self._parse_selector()
            if selector.startswith("offset:"):
                try:
                    offset = int(selector[len("offset:"):])
                except ValueError:
                    raise ParseError("invalid offset", self._pos)
                continue
            self._skip_whitespace()
            if self._peek() != "{":
                raise ParseError("expected '{' after selector", self._pos)
            body = self._parse_braced_message()
            cases.append(PluralCase(selector, body))
        if SelectOrdinalCase:
            return SelectOrdinal(name, cases, offset)
        return Plural(name, cases, offset)

    def _parse_select(self, name: str) -> Node:
        self._skip_whitespace()
        if self._peek() != ",":
            raise ParseError("expected ',' after select type", self._pos)
        self._pos += 1
        cases: List[SelectCase] = []
        while True:
            self._skip_whitespace()
            ch = self._peek()
            if ch is None:
                raise ParseError("unterminated select argument", self._pos)
            if ch == "}":
                self._pos += 1
                break
            selector = self._parse_selector()
            self._skip_whitespace()
            if self._peek() != "{":
                raise ParseError("expected '{' after selector", self._pos)
            body = self._parse_braced_message()
            cases.append(SelectCase(selector, body))
        return Select(name, cases)

    def _parse_selector(self) -> str:
        start = self._pos
        while self._pos < len(self._source):
            ch = self._source[self._pos]
            if ch in _WHITESPACE or ch == "{":
                break
            self._pos += 1
        selector = self._source[start:self._pos]
        if not selector:
            raise ParseError("expected selector", start)
        return selector

    def _parse_braced_message(self) -> List[Node]:
        assert self._source[self._pos] == "{"
        self._pos += 1
        nodes = self._parse_message(stop_at_brace=True)
        if self._peek() != "}":
            raise ParseError("expected '}'", self._pos)
        self._pos += 1
        return nodes


def parse(source: str) -> Message:
    """Parse *source* into a :class:`Message`.

    This is the convenience entry point; it creates a fresh parser per call.
    """
    return MessageFormatParser(source).parse()
