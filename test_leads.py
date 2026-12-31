import io
import unittest
import zipfile
from unittest.mock import patch

import leads_copy
import tracker


def sample(duplicate=False, blocked=False):
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w") as z:
        z.writestr(
            "xl/sharedStrings.xml",
            "<sst xmlns='http://schemas.openxmlformats.org/spreadsheetml/2006/main'><si><t>RName</t></si><si><t>Contact</t></si><si><t>Email</t></si><si><t>Demo</t></si><si><t>demo@example.org</t></si></sst>",
        )
        z.writestr(
            "xl/tables/table1.xml",
            '<table ref="C1:E3"><tableColumns><tableColumn name="RName"/><tableColumn name="Contact"/><tableColumn name="Email"/></tableColumns></table>',
        )
        z.writestr(
            "xl/worksheets/_rels/sheet1.xml.rels",
            '<Relationships><Relationship Id="t" Target="../tables/table1.xml" Type="x/table"/></Relationships>',
        )
        third = '<row r="3"><c r="E3" t="s"><v>4</v></c></row>' if duplicate else ""
        links = '<hyperlinks><hyperlink ref="D2"/></hyperlinks>' if blocked else ""
        z.writestr(
            "xl/worksheets/sheet1.xml",
            f"""<worksheet xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships"><sheetData><row r="1"><c r="C1" t="s"><v>0</v></c><c r="D1" t="s"><v>1</v></c><c r="E1" t="s"><v>2</v></c></row><row r="2"><c r="C2" t="s"><v>3</v></c><c r="D2" s="12"/><c r="E2" t="s"><v>4</v></c><c r="F2"><f>1+1</f></c></row>{third}</sheetData>{links}<tableParts><tablePart r:id="t"/></tableParts></worksheet>""",
        )
    return out.getvalue()


@patch("table_preview.intake.scan")
class Leads(unittest.TestCase):
    def test_review_copy(self, scan):
        args = ("Demo", "demo@example.org", "+12025550123")
        raw = sample()
        out = leads_copy.fill(raw, *args)
        self.assertEqual(leads_copy.fill(out, *args), out)
        self.assertEqual(tracker.ALIASES["rname"], "name")
        self.assertEqual(tracker.ALIASES["contact"], "phone")
        with zipfile.ZipFile(io.BytesIO(out)) as z:
            xml = z.read("xl/worksheets/sheet1.xml")
            self.assertIn(b"<f>1+1</f>", xml)
            self.assertIn(b'D2" s="12" t="inlineStr"', xml)
        with self.assertRaises(ValueError):
            leads_copy.fill(out, *args[:2], "12345678")

    def test_conflicts(self, scan):
        for b, name, phone in [
            (sample(True), "Demo", "12345678"),
            (sample(blocked=True), "Demo", "12345678"),
            (sample(), "Other", "12345678"),
            (sample(), "Demo", "=1+2"),
        ]:
            with self.assertRaises(ValueError):
                leads_copy.fill(b, name, "demo@example.org", phone)
