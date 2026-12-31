"""Field-level extraction accuracy of the shipped extractor (rules + logistic + layout; no LLM) on SYNTHETIC résumés.

Ground truth comes from the generator, not from the extractor. Three layouts x three formats (txt/docx/rtf).
The set is synthetic and cleaner than real résumés: it is a regression gauge, not an estimate of production accuracy.
Real-world accuracy needs a consented, human-labelled sample (docs/resume-labels.csv is the intake for that).

    python eval_extraction.py [N]   -> docs/evaluation-extraction.json
"""
import io
import json
import random
import re
import sys
from pathlib import Path

import intake

FIRST = ["Priya", "Arun", "Meera", "Karthik", "Sneha", "Vikram", "Anjali", "Rahul", "Divya", "Imran", "Lakshmi", "Suresh", "Neha", "Ganesh", "Pooja"]
LAST = ["Natarajan", "Menon", "Iyer", "Reddy", "Kulkarni", "Banerjee", "Shetty", "Chandran", "Verma", "Khan", "Pillai", "Nair", "Desai", "Rao", "Joshi"]
TITLES = ["Senior Python Developer", "Java Developer", "Data Engineer", "DevOps Engineer", "QA Engineer", "Frontend Developer", "Backend Engineer", "Full Stack Developer"]
COMPANIES = ["Acme Systems", "Northwind Labs", "Globex Technologies", "Initech Software", "Hooli Cloud", "Vandelay Data"]
SKILLS = ["Python", "Django", "Flask", "Java", "Spring Boot", "React", "TypeScript", "PostgreSQL", "MySQL", "AWS", "Docker", "Kubernetes", "Terraform", "Selenium", "Spark", "Kafka", "Redis", "MongoDB"]
DEGREES = ["B.Tech Computer Science", "B.E. Information Technology", "M.Tech Computer Science", "MCA", "B.Sc Computer Science"]
CITIES = ["Bengaluru", "Pune", "Hyderabad", "Chennai", "Mumbai"]


def person(rng, i):
    first, last = rng.choice(FIRST), rng.choice(LAST)
    return dict(name=f"{first} {last}", email=f"{first}.{last}{i}@example.org".lower(), phone="+91 9" + "".join(rng.choice("0123456789") for _ in range(9)),
                title=rng.choice(TITLES), company=rng.choice(COMPANIES), skills=rng.sample(SKILLS, rng.randint(4, 8)), degree=rng.choice(DEGREES),
                year=str(rng.randint(2008, 2022)), city=rng.choice(CITIES), years=rng.randint(1, 12))


def layout(p, kind):
    skills = ", ".join(p["skills"])
    if kind == 0:
        return (f"{p['name']}\n{p['email']} | {p['phone']} | {p['city']}\n\nSummary\n{p['title']} with {p['years']} years of experience.\n\nExperience\n{p['title']}, {p['company']}\n"
                f"2019 - Present\n- Built and operated production services.\n\nSkills\n{skills}\n\nEducation\n{p['degree']}, {p['year']}\n")
    if kind == 1:
        return (f"RESUME\nName: {p['name']}\nEmail: {p['email']}\nMobile: {p['phone']}\nCurrent Role: {p['title']} at {p['company']}\nTechnical Skills: {skills}\n"
                f"Qualification: {p['degree']} ({p['year']})\nLocation: {p['city']}\n")
    return (f"{p['name'].upper()}\n{p['title']}\nPhone: {p['phone']}  Email: {p['email']}\n\nPROFESSIONAL EXPERIENCE\n{p['company']} - {p['title']}\n2018 to Present\n\n"
            f"CORE COMPETENCIES\n{skills}\n\nACADEMICS\n{p['year']} - {p['degree']}\n")


def encode(text, fmt):
    if fmt == "txt":
        return text.encode()
    if fmt == "rtf":
        return ("{\\rtf1\\ansi\\deff0 " + text.replace("\n", "\\par\n") + "}").encode()
    import docx
    d = docx.Document()
    for line in text.split("\n"):
        d.add_paragraph(line)
    out = io.BytesIO()
    d.save(out)
    return out.getvalue()


def digits(s):
    return re.sub(r"\D", "", s or "")[-10:]


def norm(s):
    return re.sub(r"[^a-z0-9]+", " ", (s or "").lower()).strip()


def run(n=60):
    rng = random.Random(7)
    stats = {k: [0, 0] for k in ("name", "email", "phone", "title", "graduation_year")}
    tp = fp = fn = 0
    by_layout = {}
    for i in range(n):
        p = person(rng, i)
        kind, fmt = i % 3, ["txt", "docx", "rtf"][(i // 3) % 3]
        text = intake.extract("r." + fmt, encode(layout(p, kind), fmt))
        res = intake.parse(text, weights=None)
        got = {}
        for f in res["fields"]:
            got.setdefault(f["field"], []).append(f["value"])
        ok = dict(
            name=norm((got.get("name") or [""])[0]) == norm(p["name"]),
            email=any(norm(v) == norm(p["email"]) for v in got.get("email", [])),
            phone=any(digits(v) == digits(p["phone"]) for v in got.get("phone", [])),
            title=any(norm(p["title"]) in norm(v) or norm(v) in norm(p["title"]) and norm(v) for v in got.get("title", [])),
            graduation_year=p["year"] in got.get("graduation_year", []),
        )
        for k, v in ok.items():
            stats[k][0] += v
            stats[k][1] += 1
            by_layout.setdefault(kind, {}).setdefault(k, [0, 0])
            by_layout[kind][k][0] += v
            by_layout[kind][k][1] += 1
        want = {norm(s) for s in p["skills"]}
        have = {norm(v) for v in got.get("skill", [])}
        tp += len(want & have)
        fp += len(have - want)
        fn += len(want - have)
    pr, rc = tp / max(1, tp + fp), tp / max(1, tp + fn)
    out = dict(resumes=n, formats=["txt", "docx", "rtf"], layouts=3, extractor="rules + logistic-v1 + layout-v2 (no LLM)",
               field_accuracy={k: round(a / b, 3) for k, (a, b) in stats.items()},
               skills=dict(precision=round(pr, 3), recall=round(rc, 3), f1=round(2 * pr * rc / max(1e-9, pr + rc), 3)),
               by_layout={f"layout{k}": {f: round(a / b, 3) for f, (a, b) in v.items()} for k, v in by_layout.items()},
               caveat="Synthetic, generator-labelled data; not an estimate of accuracy on real résumés.")
    Path("docs").mkdir(exist_ok=True)
    Path("docs/evaluation-extraction.json").write_text(json.dumps(out, indent=1))
    return out


if __name__ == "__main__":
    print(json.dumps(run(int(sys.argv[1]) if len(sys.argv) > 1 else 60), indent=1))
