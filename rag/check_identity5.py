"""Synthetic checks for the local document-v5 resolver."""
import unittest
from unittest.mock import patch

from .identity5 import propose, layout


class IdentityTests(unittest.TestCase):
    def match(self, header, key="ArunaRao", email="aruna.rao@example.invalid", prediction=""):
        row = dict(filename=f"Naukri_{key}[4y_2m].pdf", email=email)
        text = header + "\n" + email + "\nPython developer"
        with patch.object(layout, "predict", return_value={"name":prediction}):
            hit = propose(row, [dict(content=text, id=1, char_start=7)])
        if hit:
            self.assertEqual(hit["value"], text[hit["start"]-7:hit["end"]-7])
        return hit

    def test_layouts(self):
        for name in ("Aruna Rao", "Aruna\nRao", "A r u n a   R a o", "Name: Aruna Rao"):
            with self.subTest(name=name):
                hit = self.match(name)
                self.assertEqual(" ".join(hit["display"].split()), "Aruna Rao")
                self.assertEqual(hit["tier"], "header_contact")

    def test_reversed(self):
        self.assertEqual(self.match("Rao Aruna")["tier"], "related_contact")

    def test_exclusions(self):
        for name in ("Father: Aruna Rao", "Reference\nAruna Rao", "aruna.rao@example.invalid", "Aruna Rao\nRao Aruna", "Aruna Rao Software"):
            with self.subTest(name=name):
                self.assertIsNone(self.match(name))
        self.assertIsNone(self.match("Java Developer", "JavaDeveloper", "java@example.invalid"))
        self.assertIsNone(self.match("A r u n a R a o", email="arunarao@example.invalid"))
        self.assertEqual(self.match("A r u n a R a o")["display"], "Aruna Rao")
        self.assertIsNone(self.match("Arunaa", "Arunaa", "other@example.invalid"))

    def test_single(self):
        self.assertEqual(self.match("Arunaa","Arunaa","arunaa@example.invalid")["tier"], "single_header")

    def test_abbreviations_require_model(self):
        self.assertIsNone(self.match("Aruna Rao", "ArunaR", "other@example.invalid"))
        self.assertEqual(self.match("Aruna Rao", "ArunaR", "other@example.invalid", "Aruna Rao")["tier"], "model_initial")


if __name__ == "__main__":
    unittest.main()
