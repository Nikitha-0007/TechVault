"""Deterministic normalization shared by indexing, job parsing and matching.

Nothing here calls a model. A missing or unparseable value returns None, never a guess.
"""

import re

# canonical display name -> (category, "|"-separated aliases)
_SKILLS = {
    "Python": ("language", "python3|py"),
    "Java": ("language", "core java|java 8|java 11|java8|j2ee|jdk"),
    "JavaScript": ("language", "js|ecmascript|es6|es6+"),
    "TypeScript": ("language", "ts"),
    "C#": ("language", "csharp|c sharp"),
    "C++": ("language", "cpp"),
    "C": ("language", ""),
    "Go": ("language", "golang"),
    "Rust": ("language", ""),
    "Ruby": ("language", ""),
    "PHP": ("language", ""),
    "Kotlin": ("language", ""),
    "Swift": ("language", ""),
    "Scala": ("language", ""),
    "R": ("language", "r language"),
    "SQL": ("language", "t-sql|pl/sql|plsql|sql queries"),
    "Bash": ("language", "shell scripting|bash scripting|shell"),
    "React": ("framework", "reactjs|react.js|react js"),
    "Angular": ("framework", "angularjs|angular.js|angular 2"),
    "Vue": ("framework", "vuejs|vue.js"),
    "Node.js": ("framework", "nodejs|node js|node"),
    "Express": ("framework", "expressjs|express.js"),
    "Next.js": ("framework", "nextjs|next js"),
    "Spring Boot": ("framework", "springboot|spring-boot"),
    "Spring": ("framework", "spring framework|spring mvc"),
    "Hibernate": ("framework", "jpa"),
    "Django": ("framework", ""),
    "Flask": ("framework", ""),
    "FastAPI": ("framework", "fast api"),
    ".NET": ("framework", "dotnet|.net core|asp.net core|dot net|.net framework"),
    "ASP.NET": ("framework", "asp.net mvc|asp net"),
    "Laravel": ("framework", ""),
    "Rails": ("framework", "ruby on rails|ror"),
    "Pandas": ("library", ""),
    "NumPy": ("library", ""),
    "scikit-learn": ("library", "sklearn|scikit learn"),
    "PyTorch": ("library", "torch"),
    "TensorFlow": ("library", "tf"),
    "Keras": ("library", ""),
    "Hugging Face": ("library", "huggingface|transformers"),
    "LangChain": ("library", ""),
    "Redux": ("library", ""),
    "jQuery": ("library", ""),
    "PostgreSQL": ("database", "postgres|postgre|psql"),
    "MySQL": ("database", ""),
    "SQL Server": ("database", "mssql|ms sql|microsoft sql server"),
    "Oracle": ("database", "oracle db|oracle database"),
    "MongoDB": ("database", "mongo"),
    "Redis": ("database", ""),
    "Cassandra": ("database", ""),
    "DynamoDB": ("database", "dynamo db"),
    "Elasticsearch": ("database", "elastic search|elk"),
    "SQLite": ("database", ""),
    "Snowflake": ("database", ""),
    "BigQuery": ("database", "big query"),
    "AWS": ("cloud", "amazon web services|amazon aws"),
    "Azure": ("cloud", "microsoft azure"),
    "GCP": ("cloud", "google cloud|google cloud platform"),
    "Lambda": ("cloud", "aws lambda"),
    "S3": ("cloud", "aws s3|amazon s3"),
    "EC2": ("cloud", "aws ec2"),
    "Docker": ("devops", "containers|containerization"),
    "Kubernetes": ("devops", "k8s|kube"),
    "Terraform": ("devops", ""),
    "Ansible": ("devops", ""),
    "Jenkins": ("devops", ""),
    "GitHub Actions": ("devops", "github action"),
    "GitLab CI": ("devops", "gitlab ci/cd|gitlab-ci"),
    "CI/CD": ("devops", "cicd|ci cd|continuous integration"),
    "Git": ("devops", "github|gitlab|bitbucket|version control"),
    "Linux": ("devops", "unix"),
    "Prometheus": ("devops", ""),
    "Grafana": ("devops", ""),
    "Azure DevOps": ("devops", "ado|vsts"),
    "Machine Learning": ("ai_ml", "ml"),
    "Deep Learning": ("ai_ml", "dl|neural networks"),
    "NLP": ("ai_ml", "natural language processing"),
    "Computer Vision": ("ai_ml", "cv|opencv"),
    "LLM": ("ai_ml", "large language models|llms|generative ai|genai"),
    "Spark": ("data", "apache spark|pyspark"),
    "Kafka": ("data", "apache kafka"),
    "Airflow": ("data", "apache airflow"),
    "Hadoop": ("data", ""),
    "ETL": ("data", "data pipelines"),
    "Power BI": ("data", "powerbi"),
    "Tableau": ("data", ""),
    "RabbitMQ": ("data", "rabbit mq"),
    "Selenium": ("testing", ""),
    "Cypress": ("testing", ""),
    "Playwright": ("testing", ""),
    "JUnit": ("testing", ""),
    "Pytest": ("testing", ""),
    "Jira": ("other", ""),
    "REST API": ("other", "rest|restful|restful api|rest apis|restful apis"),
    "GraphQL": ("other", ""),
    "Microservices": ("other", "micro services|microservice"),
    "Agile": ("other", "scrum"),
    "HTML": ("other", "html5"),
    "CSS": ("other", "css3"),
    "SAP": ("other", "abap"),
    "Salesforce": ("other", "sfdc|apex"),
}
_LOOKUP = {}
CATEGORY = {}
for _display, (_category, _aliases) in _SKILLS.items():
    CATEGORY[_display] = _category
    _LOOKUP[_display.lower()] = _display
    for _alias in filter(None, _aliases.split("|")):
        _LOOKUP[_alias] = _display
# Names too short or too common to trust inside running prose. They are still
# recognised when they appear as an item in a skills list (see canon).
_PROSE_UNSAFE = {"c", "r", "go", "ts", "tf", "ml", "dl", "cv", "ado", "ror", "py", "node", "rest", "spring", "shell", "mongo", "elk",
                 "containers", "torch", "kube", "transformers", "apex", "ci cd", "version control", "git"}

# families of related technologies and the credit given for a near miss
FAMILIES = [
    ({"MySQL", "PostgreSQL", "SQL Server", "Oracle", "SQLite", "SQL"}, 0.5),
    ({"MongoDB", "Cassandra", "DynamoDB"}, 0.5),
    ({"AWS", "Azure", "GCP"}, 0.5),
    ({"React", "Angular", "Vue"}, 0.5),
    ({"Django", "Flask", "FastAPI"}, 0.6),
    ({"Spring", "Spring Boot", "Hibernate"}, 0.7),
    ({"PyTorch", "TensorFlow", "Keras"}, 0.6),
    ({"Machine Learning", "Deep Learning", "NLP", "Computer Vision", "LLM", "scikit-learn"}, 0.5),
    ({"Jenkins", "GitHub Actions", "GitLab CI", "Azure DevOps", "CI/CD"}, 0.6),
    ({"Docker", "Kubernetes"}, 0.3),
    ({"Terraform", "Ansible"}, 0.5),
    ({"Selenium", "Cypress", "Playwright"}, 0.6),
    ({"Kafka", "RabbitMQ"}, 0.5),
    ({"Spark", "Hadoop"}, 0.5),
    ({"Power BI", "Tableau"}, 0.6),
    ({".NET", "ASP.NET", "C#"}, 0.6),
    ({"Node.js", "Express", "JavaScript", "TypeScript"}, 0.4),
]


def _key(text):
    return re.sub(r"\s+", " ", re.sub(r"[^\w+#.\-/ ]", " ", text.strip().lower())).strip(" .")


def canon(name):
    """Canonical display form of a skill. Unknown skills keep their cleaned original spelling."""
    if not name:
        return None
    k = _key(str(name))
    if not k or len(k) > 60:
        return None
    if k in _LOOKUP:
        return _LOOKUP[k]
    # tolerate trailing version numbers ("Python 3.11", "Java 17")
    stripped = re.sub(r"[\s-]*v?\d+(?:\.\d+)*\+?$", "", k)
    if stripped and stripped in _LOOKUP:
        return _LOOKUP[stripped]
    return " ".join(w if w.isupper() and len(w) <= 5 else w[:1].upper() + w[1:] for w in str(name).strip().split())


def category(skill):
    return CATEGORY.get(skill, "other")


def split_skills(value):
    """Split a free-text or list skill field into canonical, de-duplicated skills."""
    if not value:
        return []
    items = value if isinstance(value, (list, tuple, set)) else re.split(r"[,;|\n\u2022\u00b7/]+(?![\w])|\s{2,}", str(value))
    out, seen = [], set()
    for item in items:
        if isinstance(item, dict):
            item = item.get("name") or item.get("raw_text")
        c = canon(item) if item else None
        if c and c.casefold() not in seen:
            seen.add(c.casefold())
            out.append(c)
    return out


_CREDIT = {}
RELATED = {}
for _members, _credit in FAMILIES:
    for _a in _members:
        for _b in _members:
            if _a != _b:
                _CREDIT[(_a, _b)] = max(_CREDIT.get((_a, _b), 0.0), _credit)
                RELATED.setdefault(_a, set()).add(_b)
RELATED = {k: frozenset(v) for k, v in RELATED.items()}


def family_credit(a, b):
    """Partial credit for two different technologies in the same family; 0 when unrelated."""
    return _CREDIT.get((a, b), 0.0)


def known_skills_in(text):
    """Skills from the controlled vocabulary mentioned in free text (word-boundary match)."""
    found = []
    low = " " + re.sub(r"[^\w+#./\-]", " ", (text or "").lower()) + " "
    for phrase in sorted(_LOOKUP, key=len, reverse=True):
        if phrase in _PROSE_UNSAFE:
            continue
        if re.search(r"(?<![\w+#.])" + re.escape(phrase) + r"(?![\w+#]|\.\w)", low):
            skill = _LOOKUP[phrase]
            if skill not in found:
                found.append(skill)
    return found


# ---------- education ----------
_DEGREES = [
    (4, r"ph\.?\s?d|doctorate|d\.?phil"),
    (3, r"m\.?\s?tech|m\.?\s?e\b|m\.?\s?c\.?\s?a\b|m\.?\s?b\.?\s?a\b|m\.?\s?sc|m\.?\s?s\b|master|pgdm|post\s?graduate|m\.?\s?com|m\.?\s?a\b"),
    (2, r"b\.?\s?tech|b\.?\s?e\b|b\.?\s?c\.?\s?a\b|b\.?\s?sc|b\.?\s?s\b|b\.?\s?com|b\.?\s?a\b|bachelor|graduate|b\.?\s?b\.?\s?a\b|b\.?\s?e\./"),
    (1, r"diploma|polytechnic|i\.?t\.?i\b|12th|hsc|intermediate|higher secondary|10th|ssc"),
]


def degree_level(text):
    """4 doctorate, 3 master, 2 bachelor, 1 diploma/school, None when absent or unrecognised."""
    if not text:
        return None
    t = str(text).lower()
    for level, pattern in _DEGREES:
        if re.search(r"(?<![a-z])(?:" + pattern + r")(?![a-z])", t):
            return level
    return None


# ---------- experience ----------
def years(value):
    """Years of experience from numbers or phrases such as '5 years 6 months', '3.5 yrs', '18 months'."""
    if value is None or value == "":
        return None
    if isinstance(value, (int, float)):
        return round(float(value), 2) if 0 <= float(value) <= 60 else None
    t = str(value).lower()
    total, found = 0.0, False
    for m in re.finditer(r"(\d+(?:\.\d+)?)\s*\+?\s*(years?|yrs?|y)\b", t):
        total += float(m[1])
        found = True
    for m in re.finditer(r"(\d+(?:\.\d+)?)\s*(months?|mos?|m)\b", t):
        total += float(m[1]) / 12
        found = True
    if not found:
        m = re.fullmatch(r"\s*(\d+(?:\.\d+)?)\s*\+?\s*", t)
        if m:
            total, found = float(m[1]), True
    return round(total, 2) if found and 0 <= total <= 60 else None


def notice_days(value):
    """Notice period in days. 'Immediate' is 0. None when unknown."""
    if value is None or value == "":
        return None
    t = str(value).lower()
    if re.search(r"immediate|serving|available now|no notice|\bimmediately\b", t):
        return 0
    m = re.search(r"(\d+(?:\.\d+)?)\s*(days?|d|weeks?|w|months?|mos?|m)\b", t)
    if m:
        n, unit = float(m[1]), m[2]
        return int(n * (1 if unit.startswith("d") else 7 if unit.startswith("w") else 30))
    m = re.fullmatch(r"\s*(\d+)\s*", t)
    return int(m[1]) if m and int(m[1]) <= 180 else None


def location_key(value):
    """Lower-case city token used for comparison ('Bengaluru, Karnataka' -> 'bangalore')."""
    if not value:
        return None
    t = re.split(r"[,/|(]", str(value).lower())[0].strip()
    t = re.sub(r"[^a-z ]", "", t).strip()
    return {"bengaluru": "bangalore", "gurugram": "gurgaon", "bombay": "mumbai", "madras": "chennai",
            "calcutta": "kolkata", "new delhi": "delhi", "ncr": "delhi", "navi mumbai": "mumbai",
            "hyd": "hyderabad", "blr": "bangalore"}.get(t, t) or None


def tokens(text):
    return [t for t in re.findall(r"[a-z0-9+#.]{2,}", (text or "").lower()) if t not in STOP]


STOP = set("""the and for with from that this are was were has have had will you your our their they them its not but all any can able
using use used work working role responsible responsibilities experience years year strong good knowledge etc including such into within
across per via who what when where which while than then also more most other based like only over under out off about as of in on at to by an a is it be or""".split())
