import unittest

from slugkit.words import truncate_words


class TruncateWords(unittest.TestCase):
    def test_short_text_unchanged(self):
        self.assertEqual(truncate_words("one two", 5), "one two")

    def test_text_with_exactly_limit_words(self):
        self.assertEqual(truncate_words("one two three", 3), "one two three")

    def test_whitespace_collapsed(self):
        self.assertEqual(truncate_words("  one \n two  ", 2), "one two")


if __name__ == "__main__":
    unittest.main()
