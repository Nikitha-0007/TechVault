"""Shared helpers for the ATS modules: role gates, encryption, small utilities."""

import json

from fastapi import HTTPException

READ_ROLES = ("Admin", "Recruiter", "Management")
WRITE_ROLES = ("Admin", "Recruiter")


def reader(m, c, request):
    """Admin, Recruiter or Management. Bench and Vendor never reach ATS data."""
    u = m.authorize(c, request, "r")
    if u["role"] not in READ_ROLES:
        raise HTTPException(403, "Access denied")
    return u


def writer(m, c, request):
    u = m.authorize(c, request, "w")
    if u["role"] not in WRITE_ROLES:
        raise HTTPException(403, "Recruiter access required")
    return u


def admin(m, c, request):
    return m.admin(c, request)


def enc(m, value):
    return m.vault().encrypt(json.dumps(value).encode())


def dec(m, blob):
    return json.loads(m.vault().decrypt(blob)) if blob else None


def lock_for_update(c):
    return " FOR UPDATE" if hasattr(c, "conn") else ""
