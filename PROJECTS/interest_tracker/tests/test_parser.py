from __future__ import annotations

import unittest

from interest_tracker.parser import extract_keywords, merge_text, parse_tags, parse_text


class ParserTests(unittest.TestCase):
    def test_normalizes_case_and_whitespace(self) -> None:
        parsed = parse_text("  Learn   Python AST  ", "#Python, ai, python")
        self.assertEqual(parsed.normalized, "learn python ast")
        self.assertEqual(parsed.tokens, ("learn", "python", "ast"))
        self.assertEqual(parsed.tags, ("ai", "python"))

    def test_extracts_known_interest_signals(self) -> None:
        parsed = parse_text("Research context index and recommendation")
        self.assertEqual(parsed.signals, ("context", "index", "recommendation", "research"))

    def test_empty_tags_are_safe(self) -> None:
        self.assertEqual(parse_tags(None), ())
        self.assertEqual(parse_tags(" , # ,"), ())
        self.assertEqual(parse_tags(["Python", "python", " AI "]), ("ai", "python"))

    def test_keywords_keep_first_occurrence_order(self) -> None:
        self.assertEqual(extract_keywords("AI ai indexing code code review"), ("indexing", "code", "review"))

    def test_keyword_limit_is_respected(self) -> None:
        self.assertEqual(len(extract_keywords("one two three four five", limit=3)), 3)

    def test_merge_text_uses_same_normalization_as_parser(self) -> None:
        self.assertEqual(merge_text("Python", "  AST  "), "python ast")

    def test_parser_preserves_non_signal_tokens(self) -> None:
        parsed = parse_text("Read a short note about calendars")
        self.assertIn("calendars", parsed.tokens)
        self.assertEqual(parsed.signals, ())


if __name__ == "__main__":
    unittest.main()
