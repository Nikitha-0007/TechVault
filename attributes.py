"""Canonical fields. A missing field remains unknown."""

import re

FIELDS = """first_name middle_name last_name name email alternate_email phone alternate_phone location preferred_location linkedin github portfolio
company title previous_companies previous_titles total_experience relevant_experience employment_history employment_start employment_end industry domain summary career_gaps employment_type
primary_skills secondary_skills programming_languages frameworks cloud_platforms databases devops_tools testing_tools ai_ml_skills erp_skills cybersecurity_skills tools skill_experience last_used tech_stack
degree specialization institution graduation_year certifications certification_issuer certification_validity
current_ctc expected_ctc notice_period availability joining_date work_mode employment_preference source recruiter vendor candidate_status
project_name project_description responsibilities technologies project_duration project_domain""".split()
ALIASES = {
    "full name": "name",
    "current location": "location",
    "current company": "company",
    "current designation": "title",
    "designation": "title",
    "job title": "title",
    "primary email": "email",
    "primary phone": "phone",
    "mobile": "phone",
    "email address": "email",
    "skills": "primary_skills",
    "university": "institution",
    "professional summary": "summary",
    "years of experience": "total_experience",
    "linkedin url": "linkedin",
    "github url": "github",
    "portfolio url": "portfolio",
    "work mode preference": "work_mode",
    "candidate source": "source",
    "expected salary": "expected_ctc",
    "current salary": "current_ctc",
}
ALIASES.update({k.replace("_", " "): k for k in FIELDS})


def labeled(text):
    for match in re.finditer(r"(?m)^[ \t]*([^:\n\r]{1,48}):[ \t]*([^\r\n]+)", text):
        key = ALIASES.get(" ".join(match[1].lower().replace("_", " ").split()))
        value = match[2].strip()
        if (
            key
            and value
            and value.lower()
            not in {"unknown", "n/a", "na", "none", "-", "not provided"}
        ):
            yield key, value, match.start(2) + len(match[2]) - len(match[2].lstrip())


def valid(key, value):
    if not isinstance(value, str) or not 0 < len(value.strip()) <= 1000:
        return False
    if key.endswith("email"):
        return bool(re.fullmatch(r"[^\s@]+@[^\s@]+\.[^\s@]+", value))
    if key.endswith("phone"):
        return (
            bool(re.fullmatch(r"[+\d(). -]+", value))
            and 7 <= len(re.sub(r"\D", "", value)) <= 15
        )
    if key == "graduation_year":
        return bool(re.fullmatch(r"(19|20)\d\d", value))
    if key in ("linkedin", "github", "portfolio"):
        return bool(re.fullmatch(r"(?:https?://)?[\w.-]+\.\w+\S*", value))
    return True
