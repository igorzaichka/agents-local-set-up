import unittest

import slugkit


class Package(unittest.TestCase):
    def test_imports(self):
        self.assertIsInstance(slugkit.__all__, list)


if __name__ == "__main__":
    unittest.main()
