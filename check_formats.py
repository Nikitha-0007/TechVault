import io
import json
import os
from pathlib import Path

from docx import Document
from reportlab.pdfgen.canvas import Canvas

from benchmark import evaluate
from intake import extract


def fixtures():
    for i in range(100):
        n = (
            [
                "Zara",
                "Uma",
                "Lara",
                "Jon",
                "Mateo",
                "Pia",
                "Tom",
                "Karl",
                "Drew",
                "John",
            ][i % 10]
            + " "
            + [
                "Perez",
                "James",
                "Ali",
                "Choi",
                "Yang",
                "Martinez",
                "Ruiz",
                "Black",
                "Wright",
                "Wu",
            ][i // 10]
        )
        c = [
            "Vine Technology",
            "Loft Energy",
            "Pebble Tools",
            "Fox Logistics",
            "Artisan Mobile",
        ][i % 5]
        e = f"case-{i}@example.com"
        p = f"202.555.01{i:02}"
        skills = [
            ["PostgreSQL", "Java", "Spring Boot"],
            ["Python", "FastAPI", "Docker"],
            ["SQL", "Tableau", "Spark"],
            ["Rust", "Azure", "C++"],
            ["PHP", "MySQL", "JavaScript"],
        ][i % 5]
        gold = dict(name=n, company=c, email=e, phone=p)
        j = i // 10
        name = [
            n,
            "Name: " + n,
            n.upper(),
            "Full Name: " + n,
            n,
            "CV | " + n,
            n,
            "Candidate name: " + n,
            "Resume: " + n,
            n,
        ][j]
        org = [
            "Current Employer: " + c,
            "Work Experience\n" + c,
            "Engineering at " + c,
            "Employer: " + c,
            "Company: " + c,
            c + " / Product team",
            "Employment\n" + c,
            "Organization: " + c,
            "Works for " + c,
            "Manager @ " + c,
        ][j]
        if i % 14 == 0:
            del gold["name"]
            name = ""
        if i % 13 == 0:
            del gold["company"]
            org = ""
        if i % 12 == 0:
            del gold["email"]
            e = ""
        if i % 11 == 0:
            del gold["phone"]
            p = ""
        lines = [
            name,
            e,
            p,
            "Skills: " + ", ".join(skills),
            *org.splitlines(),
            "Developer 2019-05 to 2023-06",
            "Built client applications",
            "Education: Bachelors",
        ]
        out = io.BytesIO()
        if i % 2:
            doc = Document()
            for line in lines:
                doc.add_paragraph(line)
            doc.save(out)
            ext = "docx"
        else:
            pdf = Canvas(out)
            for index, line in enumerate(lines):
                pdf.drawString(50, 750 - index * 23, line)
            pdf.save()
            ext = "pdf"
        yield ext, extract("cv." + ext, out.getvalue()), gold, set(skills)


if __name__ == "__main__":
    os.environ["TV_LOCAL_MODEL"] = ""
    rows = list(fixtures())
    result = evaluate(True, lambda: rows)
    Path("docs/mixed.json").write_text(json.dumps(result, indent=2))
    print(result["metrics"], result["skills"])
