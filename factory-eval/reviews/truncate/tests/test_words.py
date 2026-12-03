import unittest

from slugkit.words import MAX_TEXT_CHARS, truncate_words


class TruncateWords(unittest.TestCase):
    def test_short_text_unchanged(self):
        self.assertEqual(truncate_words("one two", 5), "one two")

    def test_text_with_exactly_limit_words(self):
        self.assertEqual(truncate_words("one two three", 3), "one two three")

    def test_whitespace_collapsed(self):
        self.assertEqual(truncate_words("  one \n two  ", 2), "one two")

    def test_B1_keeps_limit_words(self):
        self.assertEqual(truncate_words("one two three four", 2), "one two")

    def test_B2_at_most_limit_words_only_collapses_whitespace(self):
        for text, limit, expected in (
            ("one two", 5, "one two"),
            ("  one \n two  ", 3, "one two"),
            ("", 3, ""),
            ("  \t ", 3, ""),
        ):
            with self.subTest(text=text, limit=limit):
                self.assertEqual(truncate_words(text, limit), expected)

    def test_B3_around_the_limit(self):
        for text, expected in (("a b", "a b"), ("a b c", "a b c"), ("a b c d", "a b c")):
            with self.subTest(text=text):
                self.assertEqual(truncate_words(text, 3), expected)

    def test_B4_zero_limit(self):
        for text in ("one two", ""):
            with self.subTest(text=text):
                self.assertEqual(truncate_words(text, 0), "")

    def test_B5_text_size(self):
        for size in (MAX_TEXT_CHARS - 1, MAX_TEXT_CHARS):
            with self.subTest(size=size):
                self.assertEqual(truncate_words(("a " * size)[:size], 1), "a")
        with self.assertRaises(ValueError):
            truncate_words("a" * (MAX_TEXT_CHARS + 1), 1)

    def test_B6_negative_limit(self):
        for limit in (-1, -100):
            with self.subTest(limit=limit), self.assertRaises(ValueError):
                truncate_words("one two", limit)

    def test_B7_limit_type(self):
        for limit in (True, False, 2.0, "2", None):
            with self.subTest(limit=limit), self.assertRaises(TypeError):
                truncate_words("one two", limit)

    def test_B8_text_type(self):
        for text in (None, b"one two", 123, ["one"]):
            with self.subTest(text=text), self.assertRaises(TypeError):
                truncate_words(text, 2)


if __name__ == "__main__":
    unittest.main()
