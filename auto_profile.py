"""Local administrator opt-in. Only create new profiles with independent identity evidence."""

import json
import os
import re
from pathlib import Path

import main as m


def phone(value):
    return re.sub(r"\D", "", value)[-10:]


# Upload IDs never change and linked extraction is immutable. Cache only
# process-salted comparison tokens, never phone strings or resume contents.
_phone_cache = {}


def duplicate_phone(c, org, numbers):
    tokens = {hash(n) for n in numbers}
    if not tokens:
        return False
    for item in c.execute("SELECT upload FROM resume_links WHERE org=?", (org,)):
        key = (str(m.db), org, item["upload"])
        if key not in _phone_cache:
            raw = c.execute(
                "SELECT result FROM uploads WHERE org=? AND id=?", key[1:]
            ).fetchone()
            data = json.loads(m.vault().decrypt(raw["result"]))
            if len(_phone_cache) >= 50000:
                _phone_cache.clear()
            _phone_cache[key] = {
                hash(phone(f["value"]))
                for f in data.get("fields", [])
                if f["field"] in {"phone", "alternate_phone"}
            }
        if _phone_cache[key] & tokens:
            return True
    for item in c.execute("SELECT details FROM profiles WHERE org=?", (org,)):
        details = json.loads(m.vault().decrypt(item["details"]))
        corrections = details.get("corrections", {})
        if any(
            phone(corrections.get(k) or "") in numbers
            for k in ("phone", "alternate_phone")
        ):
            return True
    return False


def assess(c, row, result):
    actor = c.execute(
        "SELECT id,org,role FROM users WHERE id=? AND org=?", (row["actor"], row["org"])
    ).fetchone()
    if (
        os.getenv("TV_LAPTOP_BACKUP") != "1"
        or not actor
        or actor["role"] != "Admin"
        or not m.may_upload(c, actor)
    ):
        return "A local administrator must review this upload."
    if Path(row["filename"]).suffix.lower() not in {".txt", ".docx", ".pdf", ".doc"}:
        return "Review spreadsheet rows before creating profiles."
    if result.get("instruction_warning") or "unavailable" in result.get("mode", ""):
        return "Check the original document before linking."
    fields = result["fields"]

    def values(*keys):
        return {f["value"].strip().casefold() for f in fields if f["field"] in keys}

    names = [f for f in fields if f["field"] == "name"]
    if len(names) != 1 or names[0]["line"] > 10:
        return "Confirm the full name near the start of the resume."
    name = names[0]["value"].strip()
    if (
        not re.fullmatch(r"[^\W\d_]+(?:[ .'-]+[^\W\d_]+)+", name)
        or not 2 <= len(name.split()) <= 5
    ):
        return "Check the candidate name."
    if len(values("email", "alternate_email")) != 1:
        return "Confirm one primary email address."
    contact = next((f for f in fields if f["field"] == "email"), None)
    if (
        not contact
        or contact["line"] > 15
        or not re.fullmatch(
            r"[a-zA-Z0-9._+-]+@[a-zA-Z0-9.-]+\.[a-zA-Z]{2,}", contact["value"]
        )
    ):
        return "Check the email in the contact section."
    email = contact["value"].lower()
    if not re.search(
        r"(?<![\w.+-])" + re.escape(email) + r"(?![\w.+-])", result["preview"], re.I
    ):
        return "Verify the original email address."
    if names[0]["method"] not in {"label-v2", "pattern-v2"}:
        local = re.sub("[^a-z]", "", email.partition("@")[0])
        parts = [part for part in name.lower().split() if len(part) >= 3]
        if (
            names[0]["method"] not in {"logistic-v1", "layout-v2"}
            or len(parts) < 2
            or not all(part in local for part in parts)
        ):
            return "The inferred name needs confirmation against the email."
    if not values(
        "skill", "primary_skills", "company", "title", "degree", "employment_history"
    ):
        return "Insufficient resume evidence. Check the document."
    numbers = {
        phone(v) for v in values("phone", "alternate_phone") if len(phone(v)) >= 7
    }
    if len(numbers) > 1:
        return "Check multiple contact numbers."
    match = "Possible existing profile. Confirm the identity before linking."
    if c.execute(
        "SELECT 1 FROM candidates WHERE org=? AND (lower(email)=? OR lower(trim(name))=lower(?)) LIMIT 1",
        (actor["org"], email, name),
    ).fetchone():
        return match
    if duplicate_phone(c, actor["org"], numbers):
        return match
    m.link_review(c, actor, row["id"], m.Review(name=name, email=email))
    return None
