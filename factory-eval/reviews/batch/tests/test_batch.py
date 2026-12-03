import unittest

from slugkit import MAX_BATCH_SIZE, MAX_TEXT_LENGTH, slugify_many


class SlugifyMany(unittest.TestCase):
    def test_B1_slugs_in_order(self):
        texts = ["Hello, World!", "Crème brûlée"]
        self.assertEqual(slugify_many(texts), ["hello-world", "creme-brulee"])

    def test_B2_empty_batch_and_max_length_per_item(self):
        self.assertEqual(slugify_many([]), [])
        self.assertEqual(slugify_many(["aaa bbb ccc", "abcdefghij"], 9), ["aaa-bbb", "abcdefghi"])

    def test_B3_batch_up_to_the_limit(self):
        for size in (MAX_BATCH_SIZE - 1, MAX_BATCH_SIZE):
            with self.subTest(size=size):
                self.assertEqual(slugify_many(["a"] * size), ["a"] * size)

    def test_B4_batch_over_the_limit_is_rejected_before_any_item(self):
        with self.assertRaises(ValueError) as cm:
            slugify_many(["!!!"] * (MAX_BATCH_SIZE + 1))
        self.assertIn(str(MAX_BATCH_SIZE), str(cm.exception))
        self.assertNotIn("item", str(cm.exception))

    def test_B5_bad_text_names_its_index(self):
        with self.assertRaises(ValueError) as cm:
            slugify_many(["ok", "!!!"])
        self.assertTrue(str(cm.exception).startswith("item 1: "))

    def test_B6_wrong_item_type_keeps_the_error_type(self):
        for bad in (5, None, b"x"):
            with self.subTest(bad=bad), self.assertRaises(TypeError) as cm:
                slugify_many(["ok", bad])
            self.assertTrue(str(cm.exception).startswith("item 1: "))

    def test_B7_texts_must_be_list_or_tuple(self):
        self.assertEqual(slugify_many(("a", "b")), ["a", "b"])
        for bad in ("abc", None, 5, {"a"}):
            with self.subTest(bad=bad), self.assertRaises(TypeError):
                slugify_many(bad)

    def test_B8_item_size(self):
        self.assertEqual(slugify_many(["a" * MAX_TEXT_LENGTH], 3), ["aaa"])
        with self.assertRaises(ValueError) as cm:
            slugify_many(["ok", "a" * (MAX_TEXT_LENGTH + 1)])
        self.assertTrue(str(cm.exception).startswith("item 1: "))

    def test_B9_max_length_is_checked_by_slugify(self):
        for bad, error in ((0, ValueError), (201, ValueError), ("5", TypeError)):
            with self.subTest(bad=bad), self.assertRaises(error):
                slugify_many(["a"], bad)


if __name__ == "__main__":
    unittest.main()
