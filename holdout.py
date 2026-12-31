"""Separate challenge set, never used to fit the model."""

import json
import os
from pathlib import Path

from benchmark import evaluate


def challenge():
    for i in range(100):
        n = (
            [
                "Elena",
                "Noah",
                "Iris",
                "Omar",
                "Rhea",
                "Erin",
                "Mei",
                "Avery",
                "Lena",
                "Arun",
            ][i % 10]
            + " "
            + [
                "Khan",
                "Lewis",
                "King",
                "Sato",
                "Evans",
                "Vega",
                "Diaz",
                "Price",
                "Chen",
                "Hale",
            ][i // 10]
        )
        c = [
            "Alpine Partners",
            "Indigo Services",
            "Fallow Industries",
            "Coral Studio",
            "East Robotics",
            "Elm Foundation",
        ][i % 6]
        e = f"holdout.{i}@example.net"
        p = f"202-555-01{i:02}"
        k = i // 10
        names = [
            n,
            n.upper(),
            "Full name: " + n,
            "CV - " + n,
            n + " | Consultant",
            "Profile\n" + n,
            n,
            "Candidate: " + n,
            n,
            "Curriculum Vitae\n" + n,
        ]
        employers = [
            "Professional Experience\n" + c,
            "Current company: " + c,
            "Developer @ " + c,
            "Employer: " + c,
            "Employment\n" + c,
            "2020 to present | " + c,
            c + " (current)",
            "Company: " + c,
            "Role: Analyst\nWork history\n" + c,
            "Engineering team, " + c,
        ]
        skillsets = [
            ["Python", "Flask", "PostgreSQL"],
            ["JavaScript", "Vue", "Azure"],
            ["Rust", "Docker", "Kubernetes"],
            ["Java", "Hibernate", "Redis"],
            ["Ruby", "Rails", "SQL"],
        ]
        skills = skillsets[i % 5]
        gold = dict(name=n, company=c, email=e, phone=p)
        lines = [
            names[k],
            e + " / " + p,
            "Technical Skills: " + "; ".join(skills),
            employers[k],
            "Education: BSc",
        ]
        if i % 9 == 0:
            del gold["company"]
            lines[3] = ""
        if i % 8 == 0:
            del gold["phone"]
            lines[1] = e
        if i % 11 == 0:
            del gold["email"]
            lines[1] = lines[1].replace(e, "")
        if i % 13 == 0:
            del gold["name"]
            lines[0] = ""
        yield k, "\n".join(lines), gold, set(skills)


if __name__ == "__main__":
    os.environ["TV_LOCAL_MODEL"] = ""
    report = {k: evaluate(k == "hybrid", challenge) for k in ["rules", "hybrid"]}
    Path("docs/holdout.json").write_text(json.dumps(report, indent=2))
    for k, r in report.items():
        print(k, r["metrics"], r["skills"])
