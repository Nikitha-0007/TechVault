"""Train structural rankers locally. No personal strings go into the exported model."""

import hashlib
import json
import math
import os
import re
import zlib
from collections import Counter, defaultdict
from pathlib import Path

import numpy as np
from cryptography.fernet import Fernet
from sklearn.linear_model import LogisticRegression

from profile_rank import (
    BAD,
    CURRENT,
    KEYS,
    NAME,
    NOT_NAME,
    ORG,
    ROLE,
    SUFFIX,
    WORK,
    YEAR,
    anchored,
    norm,
    options,
)


def corpus():
    ctx = Fernet(os.environ.pop("TV_FIT_KEY").encode())
    folder = Path("D:/TechVault-Data/Fit32")
    data = []
    for file in sorted(folder.glob("*.bin")):
        data.extend(json.loads(zlib.decompress(ctx.decrypt(file.read_bytes()))))
    if len(data) != 2801:
        raise ValueError("Incomplete corpus")
    return data


def groups(data):
    parents = list(range(len(data)))

    def find(i):
        while parents[i] != i:
            parents[i] = parents[parents[i]]
            i = parents[i]
        return i

    seen = {}
    for i, (text, base, contacts, flagged) in enumerate(data):
        ids = ["doc:" + hashlib.sha256(norm(text).encode()).hexdigest()]
        for x in contacts:
            if "@" in x:
                ids.append("e:" + x.casefold())
            else:
                digits = re.sub(r"\D", "", x)
                if len(digits) >= 10 and len(set(digits)) >= 5:
                    ids.append("p:" + digits[-10:])
        for x in ids:
            parents[find(i)] = find(seen.setdefault(x, i))
    return [find(i) for i in range(len(data))]


def labels(text, contacts):
    # Weak supervision from explicit document statements and corroborating evidence.
    targets = {}
    mail = [
        re.sub("[^a-z]", "", x.lower().partition("@")[0]) for x in contacts if "@" in x
    ]
    lines = [x.strip()[:350] for x in text.splitlines() if x.strip()][:130]
    choices = defaultdict(list)
    for i, line in enumerate(lines):
        explicit = re.match(
            r"^\s*((?:(?:full|candidate|applicant)\s+)?name|(?:current\s+)?(?:employer|company|organisation|organization|position|designation|job title|role)(?:\s+name)?)\s*[:–-]\s*([^|;\t]+)",
            line,
            re.I,
        )
        if explicit:
            label = explicit[1].lower()
            key = (
                "company"
                if re.search("company|employer|organi", label)
                else "name"
                if "name" in label
                else "title"
            )
            val = re.split(
                r"\s{2,}|\s+[\-–|]\s+|\s+(?:email|phone|mobile|from)\b",
                explicit[2],
                flags=re.I,
            )[0].strip()
            if (
                2 < len(val) < 80
                and not BAD.search(val)
                and "@" not in val
                and ":" not in val
            ):
                if key == "name" and (not NAME.fullmatch(val) or NOT_NAME.search(val)):
                    continue
                if key == "title" and not ROLE.search(val):
                    continue
                choices[key].append(
                    (5 if "current" in label else 4, i, val, "explicit")
                )
        if i < 10:
            for word in re.split(r"[\t|•,:]|\s{2,}|\s+[-–]\s+|\s+(?=\S+@)", line):
                val = word.strip()
                if (
                    NAME.fullmatch(val)
                    and not (
                        NOT_NAME.search(val) or ROLE.search(val) or ORG.search(val)
                    )
                    and anchored(val, mail)
                ):
                    choices["name"].append((3, i, val, "email"))
        context = " ".join(lines[max(0, i - 2) : i + 3])
        current = CURRENT.search(context)
        if i > 8 and not (current or YEAR.search(context) or WORK.search(context)):
            continue
        for piece in re.split(
            r"\s*[|•\t]\s*|\s{2,}|\s+[-–—@]\s+|\s+(?:as|at|with|for)\s+|,\s+",
            line,
            flags=re.I,
        ):
            val = piece.strip(" :()–-")
            if (
                not 3 <= len(val) <= 75
                or len(val.split()) > 8
                or re.search(r"[:@]|\d{4}", val)
                or BAD.search(val)
            ):
                continue
            if (
                SUFFIX.search(val)
                and not ROLE.search(val)
                and (current or WORK.search(context) or ROLE.search(context))
            ):
                choices["company"].append((3 if current else 2, i, val, "employment"))
            if (
                ROLE.search(val)
                and not SUFFIX.search(val)
                and re.search(
                    r"\b(?:engineer|developer|manager|architect|analyst|consultant|lead|designer|executive|tester|specialist|recruiter|scientist|administrator|officer|programmer|director|associate|coordinator|intern|technician|trainer|supervisor|owner|leader)(?:\s+(?:i|ii|iii))?$",
                    val,
                    re.I,
                )
            ):
                if (
                    i <= 5 or current or WORK.search(context) or ORG.search(context)
                ) and not re.search(
                    r"\b(?:the|an?|as|and|of|in|my|to|is|on|for)\b", val, re.I
                ):
                    choices["title"].append(
                        (3 if current else 2 if i <= 5 else 1, i, val, "heading")
                    )
    for key, alternatives in choices.items():
        _, _, v, kind = sorted(alternatives, key=lambda t: (-t[0], t[1]))[0]
        targets[key] = (norm(v), kind)
    return targets


def read():
    data = corpus()
    ids = groups(data)
    print(
        "Documents, candidate groups, largest group",
        len(data),
        len(set(ids)),
        max(Counter(ids).values()),
        flush=True,
    )
    docs = []
    for index, (text, base, contacts, flagged) in enumerate(data):
        g = ids[index]
        fold = int(hashlib.sha256(("fit32-" + str(g)).encode()).hexdigest(), 16) % 10
        split = "test" if fold < 2 else "dev" if fold == 2 else "train"
        if flagged:
            split = "excluded"
        tags = {} if flagged else labels(text, contacts)
        items = [] if flagged else list(options(text))
        docs.append((split, base, tags, items))
    return docs


def fit(docs):
    result = {}
    report = {"documents": dict(Counter(d[0] for d in docs)), "fields": {}}
    print(report, flush=True)
    for col, key in enumerate(KEYS):
        X = []
        y = []
        sw = []
        n = 0
        for split, base, tags, items in docs:
            if split != "train" or key not in tags:
                continue
            target, kind = tags[key]
            # Include other fields as distractors, even when only one plausible span exists.
            if not any(
                norm(v) == target and allowed[col] for v, _, allowed, _ in items
            ):
                continue
            n += 1
            for v, feat, allowed, i in items:
                yes = norm(v) == target
                X.append(feat)
                y.append(int(yes))
                sw.append(
                    (2 if kind == "explicit" else 1) * (1 if allowed[col] else 0.15)
                )
        if n < 20:
            raise ValueError("Too few supported training documents " + key)
        clf = LogisticRegression(max_iter=350, C=0.6, random_state=42).fit(
            np.asarray(X), np.asarray(y), sample_weight=sw
        )
        b = float(clf.intercept_[0])
        coef = [round(float(v), 8) for v in clf.coef_[0]]

        def examples(which):
            rows = []
            for split, base, tags, items in docs:
                if split != which:
                    continue
                old, method = base.get(key, ["", ""])
                opts = [
                    (b + sum(x * w for x, w in zip(feat, coef)), v)
                    for v, feat, allowed, i in items
                    if allowed[col]
                ]
                score, value = max(opts, key=lambda pair: pair[0], default=(-1000, ""))
                if any(value == v[0] for k, v in base.items() if k != key):
                    value = ""
                ref, source = tags.get(key, ("", None))
                rows.append((norm(old), score, norm(value), ref, source))
            return rows

        def measure(rows, cut):
            m = Counter()
            for old, score, value, ref, source in rows:
                new = old or (value if score >= cut else "")
                m["before"] += bool(old)
                m["after"] += bool(new)
                if not ref:
                    continue
                m["references"] += 1
                m["prior_match"] += old == ref
                m["new_match"] += new == ref
                if new and not old:
                    m["labeled_additions"] += 1
                    m["matched_additions"] += new == ref
            return dict(m)

        dev = examples("dev")
        threshold = math.log(0.85 / 0.15)
        for prob in (0.70, 0.75, 0.8, 0.85, 0.9, 0.95, 0.98):
            t = math.log(prob / (1 - prob))
            m = measure(dev, t)
            if (
                m.get("labeled_additions", 0) >= 4
                and m.get("matched_additions", 0) / m["labeled_additions"] >= 0.9
            ):
                threshold = t
                break
        result[key] = [b, coef, threshold]
        test = examples("test")
        report["fields"][key] = {
            "training_profiles": n,
            "rows": len(X),
            "threshold": threshold,
            "dev": measure(dev, threshold),
            "held_out": measure(test, threshold),
            "all_unflagged": measure(examples("train") + dev + test, threshold),
        }
        print(key, report["fields"][key], flush=True)
    return result, report


if __name__ == "__main__":
    model, report = fit(read())
    Path("profile_weights.py").write_text(
        "# Generated numeric parameters. See train_profiles.py.\nMODEL = "
        + repr(model)
        + "\n"
    )
    Path("fit-report.json").write_text(json.dumps(report, indent=2))
