import unittest

from smap.site import fold


class FoldTest(unittest.TestCase):
    """Titles are folded the way the page folds what is typed, so both sides compare alike."""

    def test_accents_case_and_punctuation(self):
        self.assertEqual(fold("Amélie"), "amelie")
        self.assertEqual(fold("Spider-Man: No Way Home"), "spider man no way home")
        self.assertEqual(fold("L'Été dernier"), "l ete dernier")

    def test_greek_tonos_and_final_sigma(self):
        self.assertEqual(fold("Οι Εκδικητές"), "οι εκδικητεσ")
        self.assertEqual(fold("ΟΔΎΣΣΕΙΑ"), fold("Οδύσσεια"))

    def test_empty(self):
        self.assertEqual(fold(""), "")
        self.assertEqual(fold(" - "), "")
