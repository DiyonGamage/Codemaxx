"""Use alongside examples/parcel as a final check outside the model workspace."""

import unittest

from quote import billable_kg, insurance


class ParcelEdges(unittest.TestCase):
    def test_both_sides_of_a_threshold(self):
        for kg in (1, 8, 411):
            for delta in (-1, 0, 1):
                grams = 1000 * kg + delta
                self.assertEqual(billable_kg(grams), kg + (delta > 0))

    def test_fractional_cents_round_down(self):
        for cents in (1, 49, 50, 51, 99, 101, 4999):
            self.assertEqual(insurance(cents), cents // 50)
