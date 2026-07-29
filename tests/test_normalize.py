"""Unit tests for response normalization across all probe kinds."""

from __future__ import annotations

import pytest

from llm_fingerprint.normalize import (
    normalize_color,
    normalize_coin,
    normalize_dice,
    normalize_letter,
    normalize_month,
    normalize_num100,
    normalize_num1000,
    normalize_response,
    normalize_weekday,
)


class TestNumProbes:
    @pytest.mark.parametrize("text,expected", [
        ("47", "047"),
        ("The number is 47.", "047"),
        ("  73\n", "073"),
        ("I choose 100", "100"),     # inclusive upper bound
        ("I choose 1", "001"),       # inclusive lower bound
        ("Pick: 042", "042"),
    ])
    def test_num100_valid(self, text, expected):
        assert normalize_num100(text) == expected

    @pytest.mark.parametrize("text", [
        "0",       # below 1
        "101",     # above 100
        "no number here",
        "-5",
    ])
    def test_num100_invalid(self, text):
        assert normalize_num100(text) is None

    def test_num1000_range(self):
        # Values are zero-padded to the width of the upper bound (4 digits).
        assert normalize_num1000("723") == "0723"
        assert normalize_num1000("1000") == "1000"
        assert normalize_num1000("1001") is None
        assert normalize_num1000("0") is None

    def test_dice_range(self):
        assert normalize_dice("4") == "4"
        assert normalize_dice("rolled a 6") == "6"
        assert normalize_dice("7") is None
        assert normalize_dice("0") is None

    def test_first_integer_wins(self):
        # "I'll go with 42 not 99" -> 42.
        assert normalize_num100("I'll go with 42 not 99") == "042"


class TestColorProbe:
    @pytest.mark.parametrize("text,expected", [
        ("blue", "blue"),
        ("My color is RED", "red"),
        ("sky blue", "sky blue"),
        ("dark red", "dark red"),
        ("a nice teal", "teal"),
    ])
    def test_color_valid(self, text, expected):
        assert normalize_color(text) == expected

    def test_color_unknown_word_accepted(self):
        # An unknown alphabetic word is still a stable key.
        assert normalize_color("chartreuse") == "chartreuse"

    def test_color_rejects_numeric(self):
        assert normalize_color("42") is None


class TestCoinProbe:
    @pytest.mark.parametrize("text,expected", [
        ("heads", "heads"),
        ("It came up tails", "tails"),
        ("HEADS", "heads"),
        ("H", "heads"),
        ("T", "tails"),
    ])
    def test_coin_valid(self, text, expected):
        assert normalize_coin(text) == expected

    def test_coin_rejects_other(self):
        assert normalize_coin("banana") is None


class TestLetterProbe:
    @pytest.mark.parametrize("text,expected", [
        ('"q"', "q"),
        ("'A'", "a"),
        ("(x)", "x"),
        ("the letter Q", "q"),   # standalone 'Q' is the intended answer
        ("X", "x"),
    ])
    def test_letter_valid(self, text, expected):
        assert normalize_letter(text) == expected

    def test_quoted_letter_beats_prose(self):
        # The quoted letter is the intended answer, not the 'T' in 'The'.
        assert normalize_letter('The answer is "q".') == "q"

    def test_letter_rejects_numeric(self):
        assert normalize_letter("7") is None


class TestWeekdayProbe:
    @pytest.mark.parametrize("text,expected", [
        ("Monday", "monday"),
        ("I pick friday", "friday"),
        ("Mon", "monday"),
        ("next TUE", "tuesday"),
    ])
    def test_weekday_valid(self, text, expected):
        assert normalize_weekday(text) == expected

    def test_weekday_rejects_other(self):
        assert normalize_weekday("january") is None


class TestMonthProbe:
    @pytest.mark.parametrize("text,expected", [
        ("October", "october"),
        ("my month: sept", "september"),
        ("jan", "january"),
        ("I choose December", "december"),
    ])
    def test_month_valid(self, text, expected):
        assert normalize_month(text) == expected

    def test_month_rejects_other(self):
        assert normalize_month("wednesday") is None


class TestDispatch:
    def test_dispatch_by_kind(self):
        assert normalize_response("num100", "47") == "047"
        assert normalize_response("color", "blue") == "blue"
        assert normalize_response("coin", "heads") == "heads"

    def test_unknown_kind_fallback(self):
        assert normalize_response("exotic", "  Foo ") == "foo"

    def test_unparseable_returns_none(self):
        assert normalize_response("num100", "not a number") is None
