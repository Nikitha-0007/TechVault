import io
import unittest
import zipfile

import preserve


def fixture(extra=None):
    buf = io.BytesIO()
    labels = [
        "RName",
        "Contact",
        "Email",
        "Status",
        "Remarks",
        "Source",
        "Owner",
        "Client",
        "Current CTC",
        "Expecteted CTC",
        "Skill Set",
        "Notice Period",
        "Rating",
        "Experience",
    ]
    columns = "CDEFGHIJKLMNOP"
    with zipfile.ZipFile(buf, "w") as z:
        z.writestr("[Content_Types].xml", "<Types/>")
        z.writestr(
            "xl/sharedStrings.xml",
            "<sst xmlns='http://schemas.openxmlformats.org/spreadsheetml/2006/main'>"
            + "".join(
                "<si><t>" + v + "</t></si>"
                for v in labels + ["Demo", "demo@example.org"]
            )
            + "</sst>",
        )
        z.writestr(
            "xl/tables/table1.xml",
            '<table ref="C1:P2"><tableColumns>'
            + "".join('<tableColumn name="' + v + '"/>' for v in labels)
            + "</tableColumns></table>",
        )
        z.writestr(
            "xl/worksheets/_rels/sheet1.xml.rels",
            '<Relationships><Relationship Id="t" Target="../tables/table1.xml" Type="x/table"/></Relationships>',
        )
        header = "".join(
            f'<c r="{letter}1" t="s"><v>{i}</v></c>' for i, letter in enumerate(columns)
        )
        cells = "".join(f'<c r="{letter}2" s="5"/>' for letter in preserve.FIELDS)
        z.writestr(
            "xl/worksheets/sheet1.xml",
            f'<worksheet xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships"><sheetData><row r="1">{header}</row><row r="2"><c r="C2" t="s"><v>14</v></c><c r="E2" t="s"><v>15</v></c>{cells}</row></sheetData><tableParts><tablePart r:id="t"/></tableParts></worksheet>',
        )
        if extra:
            z.writestr(extra, "ignored")
    return buf.getvalue()


class Preserve(unittest.TestCase):
    def setUp(self):
        self.raw = fixture()
        self.options = dict(
            sheet="Leads", header=1, mapping=preserve.FIELDS, resolutions={}
        )
        self.profile = dict(
            id="a",
            name="Demo",
            email="demo@example.org",
            phone="+12025550123",
            skills="Python & SQL",
            notice_period="30 days",
            source="Demo",
            current_ctc="10",
            expected_ctc="12",
            total_experience="4",
        )

    def test_fields(self):
        actions, out = preserve.plan(self.raw, [self.profile], self.options)
        self.assertEqual(set(actions[0]["values"]), set(preserve.FIELDS.values()))
        self.assertEqual(preserve.plan(out, [self.profile], self.options)[1], out)
        with zipfile.ZipFile(io.BytesIO(out)) as book:
            self.assertIn(b"Python &amp; SQL", book.read("xl/worksheets/sheet1.xml"))

    def test_skip(self):
        for records in [
            [self.profile] * 2,
            [dict(self.profile, name="Other")],
            [dict(self.profile, email="unknown@example.org")],
        ]:
            self.assertEqual(
                preserve.plan(self.raw, records, self.options)[1], self.raw
            )
        limited = dict(self.options, mapping={"M": "skills"})
        self.assertEqual(
            preserve.plan(self.raw, [dict(self.profile, skills="=1+2")], limited)[1],
            self.raw,
        )
        with self.assertRaises(ValueError):
            preserve.plan(
                self.raw, [self.profile], dict(self.options, mapping={"F": "skills"})
            )
        with self.assertRaises(ValueError):
            preserve.inspect(fixture("xl/vbaProject.bin"))
