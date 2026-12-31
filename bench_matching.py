"""Benchmark candidate ranking on N synthetic profiles through the real API.

    python bench_matching.py [N=10000] [RUNS=5]

All data is generated with a fixed seed. Nothing touches real candidate data or D:\\TechVault-Data.
Writes docs/benchmark-matching.json with hardware details so the result can be judged in context.
"""

import json
import os
import platform
import random
import secrets
import statistics
import subprocess
import sys
import tempfile
import time
from pathlib import Path
from unittest.mock import patch

N = int(sys.argv[1]) if len(sys.argv) > 1 else 10000
RUNS = int(sys.argv[2]) if len(sys.argv) > 2 else 5
SEED = 7

SKILLS = ("Python Java JavaScript TypeScript C# Go Rust PHP Kotlin SQL React Angular Vue Node.js Spring Boot Django Flask FastAPI .NET PostgreSQL MySQL MongoDB Redis "
          "Oracle AWS Azure GCP Docker Kubernetes Terraform Jenkins Git CI/CD Linux Kafka Spark Airflow Machine Learning PyTorch TensorFlow NLP Selenium Cypress Power BI Tableau "
          "REST API GraphQL Microservices Agile HTML CSS Hibernate Ansible Elasticsearch RabbitMQ Snowflake").split("  ") if False else None
SKILL_POOL = ["Python", "Java", "JavaScript", "TypeScript", "C#", "Go", "Rust", "PHP", "Kotlin", "SQL", "React", "Angular", "Vue", "Node.js", "Spring Boot", "Django", "Flask",
              "FastAPI", ".NET", "PostgreSQL", "MySQL", "MongoDB", "Redis", "Oracle", "AWS", "Azure", "GCP", "Docker", "Kubernetes", "Terraform", "Jenkins", "Git", "CI/CD", "Linux",
              "Kafka", "Spark", "Airflow", "Machine Learning", "PyTorch", "TensorFlow", "NLP", "Selenium", "Cypress", "Power BI", "Tableau", "REST API", "GraphQL", "Microservices",
              "Agile", "HTML", "CSS", "Hibernate", "Ansible", "Elasticsearch", "RabbitMQ", "Snowflake"]
TITLES = ["Software Engineer", "Senior Software Engineer", "Python Developer", "Java Developer", "Full Stack Developer", "Backend Engineer", "Frontend Developer",
          "Data Engineer", "DevOps Engineer", "QA Engineer", "ML Engineer", "Data Analyst", "Cloud Architect", "Tech Lead", "Business Analyst", "Support Engineer"]
CITIES = ["Bengaluru", "Hyderabad", "Pune", "Chennai", "Mumbai", "Delhi", "Noida", "Kolkata", "Ahmedabad", "Kochi"]
DEGREES = [("B.Tech", 2), ("B.E.", 2), ("BCA", 2), ("M.Tech", 3), ("MCA", 3), ("MBA", 3), ("Diploma", 1)]
CERTS = ["AWS Certified Solutions Architect", "Azure AZ-900", "PMP", "CKA", "Oracle Certified Professional", "Scrum Master"]
JD = """Senior Python Developer
Location: Bangalore
Full-time, 5-8 years of experience.
Requirements:
- Strong Python, Django and PostgreSQL
- AWS and Docker experience
- B.Tech or equivalent
- AWS Certified Solutions Architect
Nice to have:
- Kubernetes, Kafka
Notice period up to 45 days.
"""


def hardware():
    info = dict(cpu=platform.processor() or platform.machine(), os=platform.platform(), python=platform.python_version(), cores=os.cpu_count())
    try:
        out = subprocess.run(["wmic", "cpu", "get", "name"], capture_output=True, text=True, timeout=10).stdout.split("\n")
        info["cpu"] = next((x.strip() for x in out[1:] if x.strip()), info["cpu"])
        mem = subprocess.run(["wmic", "computersystem", "get", "totalphysicalmemory"], capture_output=True, text=True, timeout=10).stdout.split("\n")
        info["ram_gb"] = round(int(next(x.strip() for x in mem[1:] if x.strip())) / 2**30, 1)
    except Exception:  # noqa: BLE001
        pass
    return info


def main():
    import ai_provider
    import candidate_index
    import main as m

    tmp = tempfile.TemporaryDirectory()
    env = dict(TECHVAULT_KEY=m.Fernet.generate_key().decode(), TV_EMBEDDER=os.getenv("TV_EMBEDDER", "hash"), TV_LLM_PROVIDER="none",
               TV_SMTP_HOST="", TV_S3_BUCKET="", TV_SCAN_ENGINE="", TV_DATA_DIR=tmp.name + "/var")
    with patch.object(m, "db", Path(tmp.name) / "bench.db"), patch.dict(os.environ, env):
        import logging

        logging.getLogger("techvault").setLevel(logging.WARNING)
        ai_provider.reset_embedder()
        emb = ai_provider.embedder()
        password = secrets.token_urlsafe()
        m.provision("bench", "rec@example.org", password, "Recruiter")
        rng = random.Random(SEED)
        started = time.perf_counter()
        t0 = time.time()
        with m.transaction() as c:
            c.execute("SELECT 1")
            rows, ci = [], []
            for i in range(N):
                cid = f"c{i:06d}"
                title = rng.choice(TITLES)
                skills = rng.sample(SKILL_POOL, rng.randint(4, 14))
                exp = round(rng.uniform(0, 15), 1)
                degree, level = rng.choice(DEGREES)
                certs = rng.sample(CERTS, rng.choice([0, 0, 1, 2]))
                rows.append((cid, "bench", f"Person {i}", f"p{i}@example.org", "Synthetic", None, int(t0) - i))
                ci.append((cid, title, rng.choice(CITIES), exp, level, degree, rng.choice([0, 15, 30, 45, 60, 90]), skills, certs,
                           f"{title} building {rng.choice(['payments', 'retail', 'healthcare', 'logistics', 'banking'])} systems"))
            c.conn.executemany("INSERT INTO candidates VALUES(?,?,?,?,?,?,?)", rows) if hasattr(c, "conn") else c.executemany("INSERT INTO candidates VALUES(?,?,?,?,?,?,?)", rows)
            for start in range(0, N, 500):
                chunk = ci[start:start + 500]
                tv = emb.embed([x[1] for x in chunk])
                xv = emb.embed([f"{x[1]} {' '.join(x[7])} {x[9]}" for x in chunk])
                for x, a, b in zip(chunk, tv, xv):
                    c.execute("INSERT INTO cand_index(org,candidate,sig,title,company,location,exp_years,degree_level,degree,notice_days,skills,secondary,titles,certs,title_vec,text_vec,embedder,updated) "
                              "VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                              ("bench", x[0], "s", x[1], None, x[2], x[3], x[4], x[5], x[6], json.dumps(x[7]), "[]", json.dumps([x[1]]), json.dumps(x[8]),
                               ai_provider.pack(a), ai_provider.pack(b), emb.id, 1))

            epoch = c.execute("SELECT epoch FROM search_epochs WHERE org='bench'").fetchone()
            c.execute("INSERT INTO index_state VALUES(?,?,?,?)", ("bench", f"{epoch['epoch'] if epoch else ''}:{N}:{candidate_index.INDEX_VERSION}", emb.id, 1))
        load_s = time.perf_counter() - started

        from fastapi.testclient import TestClient

        client = TestClient(m.app, base_url="http://127.0.0.1", headers={"x-techvault": "1"})
        with patch.object(m, "deliver") as send:
            client.post("/v1/login", json=dict(email="rec@example.org", password=password))
            client.post("/v1/verify", json=dict(email="rec@example.org", code=send.call_args.args[0]))
        parsed = client.post("/v1/ats/jobs/parse", json=dict(text=JD)).json()
        job = client.post("/v1/ats/jobs", json=dict(spec=parsed["spec"], status="Open")).json()
        timings, cold = [], None
        for i in range(RUNS):
            t = time.perf_counter()
            r = client.post(f"/v1/ats/jobs/{job['id']}/match", json=dict(top=20))
            wall = time.perf_counter() - t
            assert r.status_code == 200, r.text
            body = r.json()
            if i == 0:
                cold = wall
            else:
                timings.append(wall)
        first = [x["candidate"] for x in body["results"]]
        again = [x["candidate"] for x in client.post(f"/v1/ats/jobs/{job['id']}/match", json=dict(top=20)).json()["results"]]
        out = dict(profiles=N, embedder=emb.id, runs=RUNS, cold_first_run_s=round(cold, 3), warm_runs_s=[round(x, 3) for x in timings],
                   warm_median_s=round(statistics.median(timings), 3) if timings else None, warm_max_s=round(max(timings), 3) if timings else None,
                   reproducible_top20=first == again, target_s=5.0, met_target=(max([cold, *timings]) <= 5.0),
                   top_score=body["results"][0]["score"], evaluated=body["evaluated"], dataset_load_s=round(load_s, 1),
                   concurrency="single request (no concurrent load)", hardware=hardware(), date=time.strftime("%Y-%m-%d"))
        Path(__file__).with_name("docs").mkdir(exist_ok=True)
        Path(__file__).with_name("docs").joinpath(f"benchmark-matching-{emb.id}.json").write_text(json.dumps(out, indent=2))
        print(json.dumps(out, indent=2))
    tmp.cleanup()


if __name__ == "__main__":
    main()
