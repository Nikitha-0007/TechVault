"""Matching quality on a labeled synthetic corpus: Precision@K, NDCG@K versus a naive keyword-count baseline.

Ground truth is assigned by the generator (each synthetic candidate is created FROM a role family and seniority), never by
the scorer, so labels are independent of the algorithm. Limitation: synthetic profiles are cleaner than real résumés, so
treat the numbers as a regression gauge, not a prediction of real-world accuracy.

    python eval_matching.py [N_CANDIDATES]   -> docs/evaluation-matching.json
"""
import json
import math
import random
import sys
import unittest
from pathlib import Path

from ats_testkit import AtsCase

FAMILIES = {
    "backend-python": dict(titles=["Python Developer", "Backend Engineer", "Senior Python Developer"], skills=["Python", "Django", "Flask", "FastAPI", "PostgreSQL", "REST API", "Docker", "AWS", "Redis"], adjacent=["fullstack", "data"]),
    "frontend": dict(titles=["Frontend Developer", "UI Engineer", "React Developer"], skills=["JavaScript", "React", "TypeScript", "HTML", "CSS", "Redux", "Webpack"], adjacent=["fullstack"]),
    "java": dict(titles=["Java Developer", "Backend Engineer", "Spring Developer"], skills=["Java", "Spring Boot", "Hibernate", "MySQL", "Maven", "Microservices", "Kafka"], adjacent=["fullstack"]),
    "devops": dict(titles=["DevOps Engineer", "Site Reliability Engineer", "Cloud Engineer"], skills=["AWS", "Kubernetes", "Docker", "Terraform", "Jenkins", "Linux", "Ansible"], adjacent=[]),
    "data": dict(titles=["Data Engineer", "Data Analyst", "Analytics Engineer"], skills=["Python", "SQL", "Spark", "Airflow", "Pandas", "Tableau", "AWS"], adjacent=["backend-python"]),
    "qa": dict(titles=["QA Engineer", "Test Automation Engineer", "SDET"], skills=["Selenium", "Java", "TestNG", "JIRA", "Postman", "SQL"], adjacent=[]),
    "fullstack": dict(titles=["Full Stack Developer", "Software Engineer"], skills=["JavaScript", "React", "Node.js", "Python", "Django", "PostgreSQL", "MongoDB"], adjacent=["frontend", "backend-python", "java"]),
}
CITIES = ["Bengaluru", "Pune", "Hyderabad", "Chennai", "Mumbai", "Kochi"]
JOBS = [
    ("backend-python", ["Python", "Django", "PostgreSQL"], 4, 8, "Senior Python Backend Developer"),
    ("frontend", ["JavaScript", "React", "TypeScript"], 3, 7, "React Frontend Developer"),
    ("java", ["Java", "Spring Boot", "MySQL"], 4, 9, "Java Backend Developer"),
    ("devops", ["AWS", "Kubernetes", "Docker"], 4, 10, "DevOps Engineer"),
    ("data", ["Python", "SQL", "Spark"], 3, 8, "Data Engineer"),
    ("qa", ["Selenium", "Java", "TestNG"], 2, 7, "QA Automation Engineer"),
]


def build(n, seed=11):
    rng = random.Random(seed)
    people = []
    names = [f"Eval{i:04d} Person" for i in range(n)]
    for i in range(n):
        fam = list(FAMILIES)[i % len(FAMILIES)]
        spec = FAMILIES[fam]
        yrs = rng.choice([1, 2, 3, 4, 5, 6, 7, 8, 9, 11])
        skills = rng.sample(spec["skills"], k=rng.randint(max(3, len(spec["skills"]) - 3), len(spec["skills"])))
        fields = dict(title=rng.choice(spec["titles"]), company=f"Synthetic Co {rng.randint(1, 40)}", total_experience=f"{yrs} years",
                      primary_skills=", ".join(skills), location=rng.choice(CITIES), degree="B.Tech")
        if rng.random() < 0.15:  # sparse profile: skills not stated
            fields.pop("primary_skills")
        people.append((names[i], fam, yrs, fields, skills if "primary_skills" in fields else []))
    return people


def relevance(job, person):
    fam, _, lo, hi, _ = job
    pf, yrs = person[1], person[2]
    if pf == fam:
        return 3 if lo <= yrs <= hi else 2
    return 1 if pf in FAMILIES[fam]["adjacent"] else 0


def dcg(rels):
    return sum((2 ** r - 1) / math.log2(i + 2) for i, r in enumerate(rels))


def ndcg(ranked, ideal, k):
    best = dcg(sorted(ideal, reverse=True)[:k])
    return dcg(ranked[:k]) / best if best else 0.0


def precision(ranked, k, min_rel=2):
    return sum(1 for r in ranked[:k] if r >= min_rel) / k


def baseline_rank(job, people):
    """Naive recruiter keyword search: count of required skills literally present in the profile; no weighting."""
    need = set(job[1])
    return sorted(people, key=lambda p: (-len(need & set(p[4])), p[0]))


def evaluate(case, n=300, ks=(5, 10)):
    people = build(n)
    c = case.session("Recruiter")
    ids = {}
    for name, fam, yrs, fields, _ in people:
        ids[case.add_candidate(c, name, fields)] = (name, fam, yrs)
    by_name = {p[0]: p for p in people}
    out = dict(candidates=n, jobs=[], note="Labels come from the generator (family + experience range); relevance 3 same family in range, 2 same family out of range, 1 adjacent family, 0 other.")
    for job in JOBS:
        spec = c.post("/v1/ats/jobs/parse", json=dict(text=f"{job[4]}\nRequired skills: {', '.join(job[1])}\n{job[2]}-{job[3]} years of experience.\nB.Tech in Computer Science.")).json()["spec"]
        j = c.post("/v1/ats/jobs", json=dict(spec=spec, status="Open")).json()
        run = c.post(f"/v1/ats/jobs/{j['id']}/match", json=dict(top=max(ks) * 2)).json()
        ranked = [relevance(job, by_name[x["name"]]) for x in run["results"]]
        ideal = [relevance(job, p) for p in people]
        base = [relevance(job, p) for p in baseline_rank(job, people)]
        row = dict(job=job[4])
        for k in ks:
            row[f"P@{k}"] = round(precision(ranked, k), 3)
            row[f"NDCG@{k}"] = round(ndcg(ranked, ideal, k), 3)
            row[f"baseline_P@{k}"] = round(precision(base, k), 3)
            row[f"baseline_NDCG@{k}"] = round(ndcg(base, ideal, k), 3)
        out["jobs"].append(row)
    for key in out["jobs"][0]:
        if key != "job":
            out[f"mean_{key}"] = round(sum(r[key] for r in out["jobs"]) / len(out["jobs"]), 3)
    return out


class Eval(AtsCase):
    def test_eval(self):
        n = int(sys.argv[1]) if len(sys.argv) > 1 and sys.argv[1].isdigit() else 300
        result = evaluate(self, n)
        import ai_provider
        result["embedder"] = ai_provider.embedder().id if hasattr(ai_provider.embedder(), "id") else type(ai_provider.embedder()).__name__
        Path("docs").mkdir(exist_ok=True)
        Path("docs/evaluation-matching.json").write_text(json.dumps(result, indent=1))
        print(json.dumps({k: v for k, v in result.items() if k.startswith("mean_")}, indent=1))


if __name__ == "__main__":
    unittest.main(argv=["x"])
