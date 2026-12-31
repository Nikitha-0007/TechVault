import json
import random
from pathlib import Path

from sklearn.feature_extraction import DictVectorizer
from sklearn.linear_model import LogisticRegression

from local_model import features


def train():
    rng = random.Random(18)
    x = []
    y = []
    for _ in range(500):
        name = rng.choice(
            ["Ari Stone", "Nina Das", "Jamie Rose Lee", "LIN WEI", "Alex O'Brien"]
        )
        company = rng.choice(
            [
                "Lime Labs",
                "North Systems",
                "Tech Works",
                "Blue Software",
                "Oak Research",
                "Pine Ltd",
                "Cube",
                "Data Solutions",
            ]
        )
        title = rng.choice(
            [
                "Software Engineer",
                "Data Analyst",
                "Cloud Architect",
                "Project Manager",
                "Developer",
            ]
        )
        lines = [
            (name, "name"),
            (rng.choice(["person@example.org", title, "Phone: 000"]), "other"),
            ("Skills", "other"),
            ("Python Java", "other"),
            ("Work experience", "other"),
            (company, "company"),
            (title, "other"),
            ("Education", "other"),
            ("West College", "other"),
        ]
        if rng.random() < 0.4:
            lines.insert(
                0, (rng.choice(["Resume", "Curriculum Vitae", title]), "other")
            )
        if rng.random() < 0.2:
            lines = [p for p in lines if p[1] != "name"]
        for i, (v, k) in enumerate(lines):
            x.append(
                features(
                    v,
                    i,
                    lines[i - 1][0] if i else "",
                    lines[i + 1][0] if i + 1 < len(lines) else "",
                    k == "company" and rng.random() < 0.6,
                )
            )
            if k != "other":
                x[-1] = {key: v for key, v in x[-1].items() if not key.startswith("w=")}
            y.append(k)
    vec = DictVectorizer()
    clf = LogisticRegression(max_iter=500).fit(vec.fit_transform(x), y)
    result = {
        k: [float(b), dict(zip(vec.get_feature_names_out(), map(float, w)))]
        for k, b, w in zip(clf.classes_, clf.intercept_, clf.coef_)
    }
    Path("extractor.json").write_text(json.dumps(result, indent=2))


if __name__ == "__main__":
    train()
