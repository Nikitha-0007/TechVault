import unittest

import leads_match


class Agreement(unittest.TestCase):
    def test_cross_check(self):
        rows = [("part", 1, "demo example", "person@example.org", "2125550101", False)]
        profile = dict(
            name="Example Demo", email="person@example.org", phone="+12125550101"
        )
        report = leads_match.agreement(rows, [profile])
        self.assertEqual(report["email"]["possible_phone_prefix"], 1)
        self.assertEqual(report["email"]["phone_different"], 1)
        self.assertEqual(report["email"]["name_word_order"], 1)
        self.assertEqual(report["phone"]["unmatched"], 1)
        self.assertNotIn("person@example.org", str(report))
        self.assertEqual(
            leads_match.agreement(rows * 2, [profile])["email"], {"ambiguous": 1}
        )
