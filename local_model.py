"""Local inference using exported multinomial logistic regression coefficients."""

import json
import math
import re
from functools import lru_cache
from pathlib import Path


def features(value, index, prev, following, prefix):
    words = value.lower().split()
    return {
        "first": int(index == 0),
        "early": int(index < 3),
        "count": min(len(words), 6),
        "title": int(value.istitle()),
        "caps": int(value.isupper()),
        "digit": int(any(c.isdigit() for c in value)),
        "contact_next": int("@" in following or "phone" in following.lower()),
        "experience": int(
            bool(re.search("experience|employment|work history", prev, re.I))
        ),
        "after_at": int(bool(prefix)),
        "only_words": int(bool(re.fullmatch(r"[\w .'-]+", value))),
        **{"w=" + w: 1 for w in words},
    }


@lru_cache
def model():
    return json.loads(Path(__file__).with_name("extractor.json").read_text())


def predict(text):
    m = model()
    lines = [x.strip() for x in text.splitlines() if x.strip()][:60]
    best = {}
    for i, line in enumerate(lines):
        pieces = re.split(r"\s+(?:at|@|\|)\s+", line, flags=re.I)
        value = pieces[-1].strip()
        header = (
            i < 3
            and " | " in line
            and not re.search(r"experience|employment", lines[i - 1] if i else "", re.I)
        )
        if header:
            value = pieces[0].strip()
        if not 2 <= len(value) <= 90 or ":" in value or "@" in value:
            continue
        f = features(
            value,
            i,
            lines[i - 1] if i else "",
            lines[i + 1] if i + 1 < len(lines) else "",
            len(pieces) > 1 and not header,
        )
        logits = {
            k: b + sum(weights.get(key, 0) * v for key, v in f.items())
            for k, (b, weights) in m.items()
        }
        label = max(logits, key=logits.get)
        p = 1 / sum(math.exp(v - logits[label]) for v in logits.values())
        if label == "name" and (
            (len(pieces) > 1 and not header)
            or value.casefold()
            in {
                "curriculum vitae",
                "professional summary",
                "contact details",
                "work experience",
                "work history",
                "software engineer",
                "data analyst",
            }
            or i >= 3
            or not 2 <= len(value.split()) <= 5
            or not all(w[0].isupper() for w in value.split())
            or not re.fullmatch(r"[^\W\d_]+(?:[ .'-]+[^\W\d_]+)+", value)
        ):
            continue
        if label == "company" and len(pieces) == 1 and not f["experience"]:
            continue
        if label != "other" and p >= 0.84 and p > best.get(label, (0,))[0]:
            best[label] = (p, value)
    return {k: v for k, (_, v) in best.items()}
