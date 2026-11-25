import unittest

from icu_message_format_parser import (
    Argument,
    Message,
    MessageFormatParser,
    ParseError,
    Plural,
    PluralCase,
    Select,
    SelectCase,
    SelectOrdinal,
    Text,
    parse,
)


class ParseTextTests(unittest.TestCase):
    def test_plain_text(self):
        msg = parse("hello world")
        self.assertIsInstance(msg, Message)
        self.assertEqual(msg.nodes, [Text("hello world")])

    def test_empty_string(self):
        self.assertEqual(parse("").nodes, [])

    def test_argument(self):
        msg = parse("hello {name}")
        self.assertEqual(msg.nodes, [Text("hello "), Argument("name")])

    def test_multiple_arguments(self):
        msg = parse("{a} and {b}")
        self.assertEqual(
            msg.nodes,
            [Argument("a"), Text(" and "), Argument("b")],
        )

    def test_escaped_brace_is_not_supported(self):
        # ICU uses '' to escape; we do not implement that. A literal '}' is an
        # error rather than silently accepted text.
        with self.assertRaises(ParseError):
            parse("a } b")


class ParsePluralTests(unittest.TestCase):
    def test_plural_basic(self):
        msg = parse("{n, plural, one {one item} other {# items}}")
        self.assertEqual(len(msg.nodes), 1)
        plural = msg.nodes[0]
        self.assertIsInstance(plural, Plural)
        self.assertEqual(plural.name, "n")
        self.assertEqual(plural.offset, 0)
        self.assertEqual(len(plural.cases), 2)
        self.assertEqual(plural.cases[0].selector, "one")
        self.assertEqual(plural.cases[0].body, [Text("one item")])
        self.assertEqual(plural.cases[1].selector, "other")
        self.assertEqual(plural.cases[1].body, [Text("# items")])

    def test_plural_with_exact_selector(self):
        msg = parse("{n, plural, =0 {none} other {some}}")
        plural = msg.nodes[0]
        self.assertEqual(plural.cases[0].selector, "=0")

    def test_plural_with_offset(self):
        msg = parse("{n, plural, offset:1 one {one} other {other}}")
        plural = msg.nodes[0]
        self.assertEqual(plural.offset, 1)
        self.assertEqual(len(plural.cases), 2)

    def test_selectordinal(self):
        msg = parse("{n, selectordinal, one {st} two {nd} other {th}}")
        ordinal = msg.nodes[0]
        self.assertIsInstance(ordinal, SelectOrdinal)
        self.assertEqual(ordinal.name, "n")
        self.assertEqual(
            [c.selector for c in ordinal.cases],
            ["one", "two", "other"],
        )


class ParseSelectTests(unittest.TestCase):
    def test_select(self):
        msg = parse("{gender, select, male {He} female {She} other {They}}")
        select = msg.nodes[0]
        self.assertIsInstance(select, Select)
        self.assertEqual(select.name, "gender")
        self.assertEqual(
            [c.selector for c in select.cases],
            ["male", "female", "other"],
        )
        self.assertEqual(select.cases[0].body, [Text("He")])


class NestedTests(unittest.TestCase):
    def test_nested_plural_inside_select(self):
        msg = parse(
            "{gender, select, "
            "male {He has {n, plural, one {# item} other {# items}}} "
            "other {They have {n, plural, one {# item} other {# items}}}}"
        )
        select = msg.nodes[0]
        self.assertIsInstance(select, Select)
        male_body = select.cases[0].body
        self.assertEqual(male_body[0], Text("He has "))
        self.assertIsInstance(male_body[1], Plural)

    def test_nested_argument_inside_plural(self):
        msg = parse("{n, plural, other {{name} has #}}")
        plural = msg.nodes[0]
        body = plural.cases[0].body
        self.assertEqual(body[0], Argument("name"))
        self.assertEqual(body[1], Text(" has #"))


class ErrorTests(unittest.TestCase):
    def test_unmatched_open_brace(self):
        with self.assertRaises(ParseError):
            parse("hello {name")

    def test_unmatched_close_brace(self):
        with self.assertRaises(ParseError):
            parse("hello name}")

    def test_unknown_argument_type(self):
        with self.assertRaises(ParseError):
            parse("{n, number}")

    def test_missing_selector_body(self):
        with self.assertRaises(ParseError):
            parse("{n, plural, one}")

    def test_empty_argument_name(self):
        with self.assertRaises(ParseError):
            parse("{}")

    def test_error_position(self):
        try:
            parse("hello {name")
        except ParseError as exc:
            self.assertEqual(exc.position, len("hello {name"))
        else:
            self.fail("expected ParseError")


class ParserReuseTests(unittest.TestCase):
    def test_parser_instance(self):
        parser = MessageFormatParser("a {b} c")
        msg = parser.parse()
        self.assertEqual(msg.nodes, [Text("a "), Argument("b"), Text(" c")])

    def test_parser_position_after_parse(self):
        parser = MessageFormatParser("abc")
        parser.parse()
        self.assertEqual(parser.position, 3)


if __name__ == "__main__":
    unittest.main()
