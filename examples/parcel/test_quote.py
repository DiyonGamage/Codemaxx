import unittest

from quote import billable_kg, insurance


class ParcelTests(unittest.TestCase):
    def test_kilo(self):
        self.assertEqual([billable_kg(n) for n in (0, 1, 1000, 1001)], [0, 1, 1, 2])

    def test_cover(self):
        self.assertEqual([insurance(n) for n in (0, 100, 3100)], [0, 2, 62])
