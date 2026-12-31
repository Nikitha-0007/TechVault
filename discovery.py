import re
from collections import Counter

from intelligence import ALIASES

FILTERS = "name email phone company title location preferred_location stack skills state source actor industry degree certifications work_mode availability notice_period current_ctc expected_ctc vendor domain employment_type tags consent total_experience relevant_experience".split()


def boolean(query, compiler=None):
    tokens = re.findall(r'"[^"]+"|[()]|[^()"\s]+', query)
    if not query.strip():
        return compiler.base if compiler else lambda _: True
    if len(tokens) > 80 or "".join(query.split()) != "".join("".join(tokens).split()):
        raise ValueError("Invalid query")
    pos = 0

    def peek():
        return tokens[pos].upper() if pos < len(tokens) else None

    def term():
        nonlocal pos
        t = peek()
        if t in (None, "AND", "OR", ")"):
            raise ValueError("Expected a term")
        pos += 1
        if t == "NOT":
            check = term()
            if compiler:
                return compiler.negate(check)
            return lambda text: not check(text)
        if t == "(":
            check = expression()
            if peek() != ")":
                raise ValueError("Missing closing parenthesis")
            pos += 1
            return check
        word = tokens[pos - 1].strip('"').casefold()
        pattern = re.compile(
            r"(?<!\w)" + re.escape(ALIASES.get(word, word).casefold()) + r"(?!\w)"
        )
        literal = ALIASES.get(word, word).casefold()
        if compiler:
            return compiler.literal(literal)
        return lambda text: literal in text and bool(pattern.search(text))

    def sequence():
        nonlocal pos
        parts = [term()]
        while peek() not in (None, ")", "OR"):
            if peek() == "AND":
                pos += 1
            parts.append(term())
        if compiler:
            return compiler.combine("AND", parts)
        return lambda text: all(p(text) for p in parts)

    def expression():
        nonlocal pos
        parts = [sequence()]
        while peek() == "OR":
            pos += 1
            parts.append(sequence())
        if compiler:
            return compiler.combine("OR", parts)
        return lambda text: any(p(text) for p in parts)

    result = expression()
    if peek():
        raise ValueError("Unexpected parenthesis")
    return result


def search(rows, texts, query, filters, minimum, order, offset, window=None):
    check = boolean(query)
    if set(filters) - set(FILTERS):
        raise ValueError("Unknown filter")
    selected = []
    for r, text in zip(rows, texts):
        if r["state"] == "Archived" and filters.get("state") != "Archived":
            continue
        if minimum and (r["score"] or 0) < minimum:
            continue
        if filters and not all(
            v.casefold() in str(r.get(k) or "").casefold() for k, v in filters.items()
        ):
            continue
        if check(text):
            selected.append(r)
    selected.sort(key=lambda r: (r[order] or 0, r["id"]), reverse=order != "name")
    facets = {
        k: dict(Counter(str(r.get(k) or "Unknown") for r in selected).most_common(12))
        for k in ("state", "stack", "location")
    }
    return dict(
        total=len(selected),
        facets=facets,
        rows=selected[:window] if window else selected[offset : offset + 50],
    )


def skill_set(row):
    return {
        s.strip().casefold()
        for s in re.split("[,;|]", row.get("skills") or "")
        if s.strip()
    }


def stack_vector(row):
    """Sparse technology vector combining normalized skills and taxonomy groups."""
    from math import sqrt

    from intelligence import classify

    stack = classify(row.get("skills") or "")
    if len(stack["evidence"]) < 3:
        return {}
    weights = {"skill:" + key: 1 for key in stack["evidence"]}
    weights.update(
        {"group:" + g["label"]: sqrt(len(g["skills"])) for g in stack["groups"]}
    )
    norm = sqrt(sum(value * value for value in weights.values()))
    return {key: value / norm for key, value in weights.items()}


def duplicates(rows):
    from difflib import SequenceMatcher

    similar = {}
    families = {}
    buckets = {}
    found = []
    for r in rows:
        keys = {
            "name": " ".join(r["name"].casefold().split()),
            "phone": re.sub(r"\D", "", r.get("phone", "")),
            "linkedin": r.get("linkedin", "").lower().rstrip("/"),
        }
        hits = {}
        for k, v in keys.items():
            if not v or (k == "phone" and len(v) < 7):
                continue
            group = buckets.setdefault((k, v), [])
            for old in group[:10]:
                hits.setdefault(old["id"], (old, []))[1].append(k)
            group.append(r)
        company = (r.get("company") or "").strip().casefold()
        name = keys["name"]
        if company and len(name) >= 6:
            group = similar.setdefault((company, name[:1]), [])
            for previous, old in group[-30:]:
                if (
                    previous != name
                    and SequenceMatcher(None, previous, name).ratio() >= 0.88
                ):
                    hits.setdefault(old["id"], (old, []))[1].append("similar name")
            group.append((name, r))
        parts = name.split()
        if len(parts) >= 2 and r.get("skills"):
            group = families.setdefault((parts[0][0], parts[-1]), [])
            vector = stack_vector(r)
            if vector:
                for previous, old in group[-40:]:
                    if old["id"] in hits:
                        continue
                    similarity = sum(
                        value * previous.get(key, 0) for key, value in vector.items()
                    )
                    if similarity >= 0.90:
                        hits[old["id"]] = (
                            old,
                            [
                                "name initial and surname",
                                f"technology similarity {similarity:.0%}",
                            ],
                        )
                group.append((vector, r))
        for old, signals in hits.values():
            common = skill_set(old) & skill_set(r)
            if len(common) >= 2:
                signals.append("shared skills")
            if company and (old.get("company") or "").strip().casefold() == company:
                signals.append("company")
            found.append(
                dict(
                    a=old,
                    b=r,
                    signals=signals,
                    strength="Strong"
                    if {"phone", "linkedin"}.intersection(signals)
                    else "Possible",
                )
            )
            if len(found) >= 100:
                return found
    return found
