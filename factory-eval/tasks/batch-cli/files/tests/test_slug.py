import unittest

from slugkit.slug import MAX_SLUG_LENGTH, MAX_TEXT_LENGTH, slugify


class Slugify(unittest.TestCase):
    def test_happy(self):
        self.assertEqual(slugify("Hello, World!"), "hello-world")
        self.assertEqual(slugify("Crème brûlée"), "creme-brulee")

    def test_cut_at_dash(self):
        self.assertEqual(slugify("aaa bbb ccc", max_length=8), "aaa-bbb")
        self.assertEqual(slugify("abcdefghij", max_length=4), "abcd")

    def test_limits(self):
        self.assertEqual(len(slugify("a" * 300, max_length=MAX_SLUG_LENGTH)), MAX_SLUG_LENGTH)
        with self.assertRaises(ValueError):
            slugify("a", max_length=MAX_SLUG_LENGTH + 1)
        self.assertEqual(slugify("a" * MAX_TEXT_LENGTH, max_length=3), "aaa")
        with self.assertRaises(ValueError):
            slugify("a" * (MAX_TEXT_LENGTH + 1))

    def test_misuse(self):
        for bad in (None, 5, b"x"):
            with self.subTest(text=bad), self.assertRaises(TypeError):
                slugify(bad)
        with self.assertRaises(TypeError):
            slugify("a", max_length=True)
        for text in ("", "!!!"):
            with self.subTest(text=text), self.assertRaises(ValueError):
                slugify(text)


if __name__ == "__main__":
    unittest.main()
