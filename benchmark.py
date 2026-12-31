import hashlib
import json
import os
import re
from collections import Counter
from pathlib import Path

import intake


def fixtures():
    for i in range(100):
        name = (
            [
                "Maya",
                "Kiran",
                "Jordan",
                "Morgan",
                "Samira",
                "Paolo",
                "Tara",
                "Amal",
                "Ravi",
                "June",
            ][i % 10]
            + " "
            + [
                "Rao",
                "Chan",
                "Ortiz",
                "Gray",
                "Shah",
                "Mori",
                "Park",
                "Patel",
                "Roy",
                "Singh",
            ][i // 10]
        )
        org = [
            "Quartz Digital",
            "Cedar Analytics",
            "Bright River",
            "Delta Health",
            "Ember Finance",
            "Cobalt Logistics",
            "Tulip Media",
        ][i % 7]
        mail = f"fixture{i}@example.org"
        phone = f"+1 202 555 01{i:02}"
        skills = [
            ["Python", "Django", "AWS"],
            ["Java", "Spring Boot", "SQL"],
            ["React", "TypeScript", "Docker"],
            ["Go", "Redis", "Kubernetes"],
        ][i % 4]
        template = i // 20
        lines = [
            [f"Name: {name}", mail, phone, f"Company: {org}"],
            [name, mail, phone, "Employment", org],
            ["Resume", name, phone, mail, "Work history", "Consultant at " + org],
            [name.upper(), "Contact | " + mail, phone, "Current employer - " + org],
            [name + " | Engineer", mail, phone, "Joined " + org + " in 2022"],
        ][template]
        gold = dict(name=name, company=org, email=mail, phone=phone)
        if i % 10 == 0:
            lines = [l for l in lines if org not in l]
            gold.pop("company")
        if i % 11 == 0:
            lines = [l for l in lines if phone not in l]
            gold.pop("phone")
        yield (
            template,
            "\n".join(
                lines
                + [
                    "Skills: " + ", ".join(skills),
                    "Projects",
                    "Built and tested a reporting tool.",
                ]
            ),
            gold,
            set(skills),
        )


def norm(k, v):
    return re.sub(r"\D", "", v) if k == "phone" else v.casefold().strip()


def evaluate(enabled, dataset=fixtures):
    metrics = {k: Counter() for k in ("name", "company", "email", "phone")}
    counts = Counter()
    errors = []
    for i, (layout, text, gold, skills) in enumerate(dataset()):
        result = intake.parse(text, use_model=enabled)
        values = {}
        for f in result["fields"]:
            assert text[f["start"] : f["end"]] == f["value"]
            values.setdefault(f["field"], f["value"])
        for k, row in metrics.items():
            if k in gold:
                row["present"] += 1
                correct = norm(k, values.get(k, "")) == norm(k, gold[k])
                row["correct"] += correct
                if not correct:
                    errors.append([i, layout, k])
            else:
                row["absent"] += 1
                row["false_fills"] += k in values
        found = set(result["stack"]["evidence"])
        counts.update(
            tp=len(found & skills), fp=len(found - skills), fn=len(skills - found)
        )
    for r in metrics.values():
        r["accuracy"] = round(r["correct"] / r["present"], 4)
    counts["micro_f1"] = round(
        2 * counts["tp"] / (2 * counts["tp"] + counts["fp"] + counts["fn"]), 4
    )
    return dict(metrics=metrics, skills=counts, misses=errors)


if __name__ == "__main__":
    os.environ["TV_LOCAL_MODEL"] = ""
    report = dict(
        n=100,
        layouts=5,
        model_sha256=hashlib.sha256(Path("extractor.json").read_bytes()).hexdigest(),
        rules=evaluate(False),
        hybrid=evaluate(True),
    )
    Path("docs/benchmark.json").write_text(json.dumps(report, indent=2))
    for key in ("rules", "hybrid"):
        print(key, report[key]["metrics"], report[key]["skills"])
