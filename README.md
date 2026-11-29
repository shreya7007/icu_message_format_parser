# icu_message_format_parser

Parses ICU MessageFormat strings containing `plural`, `select`, and
`selectordinal` arguments into an AST you can walk with your own locale data.

```python
from icu_message_format_parser import parse, Text, Argument, Plural

msg = parse("You have {n, plural, one {# item} other {# items}} in {box}.")
assert isinstance(msg.nodes[0], Text)
plural = msg.nodes[1]
assert isinstance(plural, Plural)
assert plural.name == "n"
assert plural.cases[0].selector == "one"
assert plural.cases[0].body == [Text("# item")]
```

## Why this exists

Most ICU MessageFormat libraries combine parsing and formatting. That makes it
hard to reuse the parse result with locale rules that the library does not
know about (for example, a product that ships its own CLDR tables). This
library splits the two: it only parses, and it returns plain dataclasses. The
trade-off is that it does no locale-aware formatting at all — callers must
select the correct plural category themselves. In exchange, the parser has no
dependencies and no global state, and the AST is easy to inspect in tests.

## What it accepts

- Plain text and `{name}` arguments.
- `{name, plural, ...}` and `{name, selectordinal, ...}` with `=N` exact
  selectors, CLDR category selectors, and an optional `offset:N` clause.
- `{name, select, ...}` with identifier selectors.
- Nested arguments, including a `plural` inside a `select` branch.

It does **not** implement ICU's `''` escaping or the `#` substitution — `#`
is left as literal text inside a branch, because the parser has no notion of
the current plural value. It also rejects unknown argument types instead of
treating them as opaque text; a typo in a message catalog should fail loudly.

## API

The package exports:

- `parse(source)` — parse a string into a `Message`.
- `MessageFormatParser(source)` — a reusable parser instance with a
  `parse()` method and a `position` property.
- `ParseError` — raised on malformed input; carries `message` and `position`.
- `Message`, `Text`, `Argument`, `Plural`, `PluralCase`, `Select`,
  `SelectCase`, `SelectOrdinal` — the AST node types.

`Plural` and `SelectOrdinal` have `name`, `cases`, and `offset` attributes;
`Select` has `name` and `cases`. Each case has a `selector` and a `body`,
which is a list of nodes.

## Design notes

The window stores values eagerly rather than keeping running aggregates. Running
sums drift with floating point over long streams, and recomputing from a small
buffer is cheap enough that the drift is not worth the speed.

