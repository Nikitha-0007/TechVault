"""Frozen local extraction benchmark on 100 additional synthetic examples."""

import hashlib
import json
import os
from pathlib import Path
from unittest.mock import patch

from benchmark import evaluate


def examples():
    for i in range(100):
        first = [
            "Nora",
            "Janet",
            "Adele",
            "Felix",
            "Luis",
            "Caleb",
            "Aisha",
            "Ida",
            "Vivian",
            "Petra",
        ][i % 10]
        family = [
            "Abbot",
            "Stowe",
            "Lutz",
            "Vega",
            "Bell",
            "Sharma",
            "Lopez",
            "Iyer",
            "Thomas",
            "Walker",
        ][i // 10]
        name = first + " " + family
        org = [
            "Redwood Instruments",
            "Marble Robotics",
            "Wildflower Systems",
            "Polar Aerospace",
            "Aspen Products",
            "Sequoia Software",
            "Oakwell Partners",
        ][i % 7]
        email = f"resume-{i}@example.org"
        phone = f"(202) 555-01{i:02d}"
        skills = [
            ["Java", "Maven", "Docker"],
            ["Python", "Flask", "PostgreSQL"],
            ["Kubernetes", "Azure", "Redis"],
            ["Cypress", "React", "JavaScript"],
            ["AWS", "Terraform", "Jenkins"],
        ][(i // 3) % 5]
        header = [
            name,
            "Name: " + name,
            "CV | " + name,
            name.upper(),
            "Candidate name: " + name,
        ][i % 5]
        employer = [
            "Company: " + org,
            "Employment\n" + org,
            "Working for " + org,
            "Current employer: " + org,
            "Professional experience\nLead Engineer\n"
            + org
            + " | January 2023 to Present",
        ][(i // 5) % 5]
        lines = [
            header,
            "Email: " + email,
            "Phone: " + phone,
            "Technical skills: " + " / ".join(skills),
            employer,
            "Responsible for delivery and reliability.",
        ]
        yield (
            i % 5,
            "\n".join(lines),
            dict(name=name, company=org, email=email, phone=phone),
            set(skills),
        )


if __name__ == "__main__":
    with patch.dict(os.environ, TV_LOCAL_MODEL=""):
        results = {
            "samples": 100,
            "synthetic": True,
            "model": hashlib.sha256(Path("extractor.json").read_bytes()).hexdigest(),
            "rules": evaluate(False, examples),
            "hybrid": evaluate(True, examples),
        }
    print(results["hybrid"]["metrics"], results["hybrid"]["skills"])
    Path("docs/fresh.json").write_text(json.dumps(results, indent=2))
