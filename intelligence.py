import re

STACKS = {
    "Project management": [
        "Jira",
        "Confluence",
        "MS Project",
        "Trello",
        "Asana",
        "Azure DevOps",
        "Scrum",
        "Agile",
        "Kanban",
        "Waterfall",
        "PRINCE2",
        "PMP",
    ],
    "Java backend": ["Java", "Spring Boot", "Hibernate", "Maven"],
    "Python development": ["Python", "FastAPI", "Flask", "Django"],
    "Web frontend": ["JavaScript", "TypeScript", "React", "Angular", "Vue"],
    "Microsoft development": ["C#", ".NET", "ASP.NET"],
    "Cloud engineering": ["AWS", "Azure", "GCP"],
    "DevOps": ["Docker", "Kubernetes", "Terraform", "Jenkins"],
    "Data engineering": ["Spark", "Kafka", "Airflow", "Snowflake"],
    "Systems development": ["Rust", "Go", "C++"],
    "Ruby development": ["Ruby", "Rails"],
    "Databases": ["Redis", "SQL", "PostgreSQL", "MySQL", "MongoDB"],
    "Machine learning": ["PyTorch", "TensorFlow", "scikit-learn"],
    "Test automation": ["Playwright", "Selenium", "Cypress"],
    "SAP consulting": ["SAP", "ABAP"],
    "Salesforce development": ["Salesforce", "Apex"],
}
ALIASES = {
    "golang": "Go",
    "k8s": "Kubernetes",
    "postgres": "PostgreSQL",
    "js": "JavaScript",
    "react.js": "React",
    "amazon web services": "AWS",
    "google cloud": "GCP",
    "springboot": "Spring Boot",
    "pyspark": "Spark",
    "sklearn": "scikit-learn",
}
LOOKUP = {k.lower(): k for keys in STACKS.values() for k in keys} | ALIASES
PATTERN = (
    r"(?<![\w])(?:"
    + "|".join(map(re.escape, sorted(LOOKUP, key=len, reverse=True)))
    + r")(?![\w])"
)
WEIGHTS = {
    "Format": 25,
    "Skills": 20,
    "Contact": 15,
    "Structure": 15,
    "Experience": 15,
    "Readability": 10,
}


def classify(text):
    hits = {}
    for match in re.finditer(PATTERN, text, re.I):
        hits.setdefault(LOOKUP[match[0].lower()], match[0])
    groups = [
        dict(label=label, skills=[k for k in keys if k in hits])
        for label, keys in STACKS.items()
    ]
    groups = sorted((g for g in groups if g["skills"]), key=lambda g: -len(g["skills"]))
    return {
        "version": TAXONOMY_VERSION,
        "groups": groups,
        "primary": groups[0]["label"] if groups else None,
        "secondary": groups[1]["label"] if len(groups) > 1 else None,
        "evidence": hits,
    }


def score(text, fields, stack, weights=None):
    weights = weights or WEIGHTS
    if (
        set(weights) != set(WEIGHTS)
        or sum(weights.values()) != 100
        or any(type(w) != int or w < 0 for w in weights.values())
    ):
        raise ValueError("Invalid weights")
    keys = {f["field"] for f in fields if f["method"] in {"label-v2", "regex-v1"}}
    lines = [line for line in text.splitlines() if line.strip()]
    words = len(text.split())
    sections = [
        bool(
            re.search(
                r"(?im)^\s*(?:technical |professional |work )?(?:" + s + r")\b", text
            )
        )
        for s in (
            "skills|technologies",
            "experience|employment|work history",
            "education|qualifications|certifications",
            "summary|projects|profile",
        )
    ]
    tests = {
        "Format": [
            (bool(words), "Provide selectable text"),
            ("\ufffd" not in text and bool(words), "Check text encoding"),
            (len(lines) >= 4, "Separate information into lines"),
        ],
        "Skills": [
            (len(stack["evidence"]) >= 1, "List relevant tools"),
            (len(stack["evidence"]) >= 3, "Describe supporting technologies"),
            (sections[0], "Add a skills heading"),
        ],
        "Contact": [
            ("email" in keys, "Include a valid email"),
            ("phone" in keys, "Include a phone number"),
            (
                "name" in keys
                or bool(
                    lines
                    and re.fullmatch(r"[A-Za-z .'-]{2,60}", lines[0])
                    and 2 <= len(lines[0].split()) <= 5
                ),
                "Check the name header",
            ),
        ],
        "Structure": list(
            zip(
                sections,
                [
                    "Label skills",
                    "Label experience",
                    "Label education",
                    "Label summary or projects",
                ],
            )
        ),
        "Experience": [
            (sections[1], "Describe employment"),
            (
                bool(
                    re.search(
                        r"\b(?:19|20)\d{2}\s*(?:-|to|–)\s*(?:present|current|(?:19|20)\d{2})\b",
                        text,
                        re.I,
                    )
                ),
                "Add date ranges",
            ),
            (
                bool(
                    re.search(
                        r"\b(built|managed|led|delivered|developed|implemented|reduced|designed)\b",
                        text,
                        re.I,
                    )
                ),
                "Describe work outcomes",
            ),
        ],
        "Readability": [
            (150 <= words <= 1400, "Review length (150 to 1,400 words)"),
            (bool(lines) and max(map(len, lines)) <= 220, "Break up long lines"),
        ],
    }
    parts = {
        k: dict(
            points=round(weights[k] * sum(bool(p) for p, _ in checks) / len(checks)),
            maximum=weights[k],
            fixes=[msg for passed, msg in checks if not passed],
        )
        for k, checks in tests.items()
    }
    total = sum(p["points"] for p in parts.values())
    return dict(
        version="quality-1",
        total=total,
        band="Excellent"
        if total >= 80
        else "Good"
        if total >= 60
        else "Needs Work"
        if total >= 40
        else "Poor",
        parts=parts,
    )


TAXONOMY_VERSION = "taxonomy-2"


def configure(settings):
    """Called only in the isolated, single-document subprocess."""
    global STACKS, LOOKUP, PATTERN, TAXONOMY_VERSION
    STACKS = settings["stacks"]
    LOOKUP = {
        name.lower(): name for skills in STACKS.values() for name in skills
    } | settings["aliases"]
    PATTERN = (
        r"(?<![\w])(?:"
        + "|".join(map(re.escape, sorted(LOOKUP, key=len, reverse=True)))
        + r")(?![\w])"
    )
    TAXONOMY_VERSION = "org-" + str(settings["revision"])
