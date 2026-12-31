"""SQLite index of unencrypted candidate fields. Enriched rows retain exact Python matching."""

import re
import sqlite3
from collections import Counter

import discovery


def tokens(*fields):
    return " ".join(
        "w" + word.encode().hex()
        for field in fields
        if field
        for word in re.findall(r"\w+", field.casefold())
    )


def install(c):
    c.execute(
        "CREATE TABLE search_docs(seq INTEGER PRIMARY KEY, candidate TEXT UNIQUE, created INTEGER, posting INTEGER GENERATED ALWAYS AS (min(8589934591,max(0,created))*1073741824+seq) STORED UNIQUE, CHECK(seq < 1073741824))"
    )
    c.execute("CREATE TABLE search_extra(candidate TEXT PRIMARY KEY, org TEXT)")
    c.execute("CREATE INDEX search_extra_org ON search_extra(org,candidate)")
    c.execute(
        "CREATE VIRTUAL TABLE search_terms USING fts5(words,detail=none,columnsize=0,tokenize='ascii')"
    )
    c.execute("""CREATE TRIGGER remove_words AFTER DELETE ON search_docs BEGIN
    DELETE FROM search_terms WHERE rowid=old.posting; END""")
    index = """INSERT INTO search_docs(candidate,created) SELECT new.id,coalesce(new.created,0) WHERE NOT EXISTS(SELECT 1 FROM search_extra WHERE candidate=new.id);
    INSERT INTO search_terms(rowid,words) SELECT posting,'o'||hex(new.org)||' '||tv_tokens(new.name,new.email,new.source,new.actor,'New Unknown') FROM search_docs WHERE candidate=new.id;"""
    c.execute(f"CREATE TRIGGER index_new AFTER INSERT ON candidates BEGIN {index} END")
    c.execute(
        f"CREATE TRIGGER index_update AFTER UPDATE ON candidates BEGIN DELETE FROM search_docs WHERE candidate=old.id; {index} END"
    )
    c.execute(
        """CREATE TRIGGER index_delete AFTER DELETE ON candidates BEGIN DELETE FROM search_docs WHERE candidate=old.id; DELETE FROM search_extra WHERE candidate=old.id; END"""
    )
    for table in ["profiles", "candidate_controls", "resume_links", "merges"]:
        col = "origin" if table == "merges" else "candidate"
        c.execute(f"INSERT OR IGNORE INTO search_extra SELECT {col},org FROM {table}")
        c.execute(f"""CREATE TRIGGER mark_{table} AFTER INSERT ON {table} BEGIN
        DELETE FROM search_docs WHERE candidate=new.{col};
        INSERT INTO search_extra VALUES(new.{col},new.org) ON CONFLICT DO NOTHING; END""")
    c.execute(
        "INSERT INTO search_docs(candidate,created) SELECT id,coalesce(created,0) FROM candidates WHERE NOT EXISTS(SELECT 1 FROM search_extra WHERE candidate=candidates.id)"
    )
    c.execute(
        """INSERT INTO search_terms(rowid,words) SELECT posting,'o'||hex(org)||' '||tv_tokens(name,email,source,actor,'New Unknown') FROM search_docs JOIN candidates ON id=candidate"""
    )


class ComplexTerm(Exception):
    pass


class Expression:
    def __init__(self, org):
        self.base = "o" + org.encode().hex()

    def literal(self, value):
        if not re.fullmatch(r"\w+", value):
            raise ComplexTerm
        return tokens(value)

    def negate(self, x):
        return f"({self.base} NOT {x})"

    def combine(self, op, parts):
        return "(" + (" " + op + " ").join(parts) + ")"


def query(c, u, data, records):
    if (
        not isinstance(c, sqlite3.Connection)
        or data.filters
        or data.order != "created"
        or data.offset > 5000
    ):
        return None
    compiler = Expression(u["org"])
    try:
        expr = discovery.boolean(data.query, compiler)
    except ComplexTerm:
        return None
    expr = compiler.base + " AND " + expr
    limit = data.offset + 50
    basic = []
    total = 0
    if not data.minimum:
        total = c.execute(
            "SELECT count(*) FROM search_terms WHERE search_terms MATCH ?", (expr,)
        ).fetchone()[0]
        # Rowids group postings by creation second. Include all ties at the
        # page boundary before ordering candidate IDs, even on bulk imports.
        top = [
            r[0]
            for r in c.execute(
                "SELECT rowid FROM search_terms WHERE search_terms MATCH ? ORDER BY rowid DESC LIMIT ?",
                (expr, limit),
            )
        ]
        ids = []
        if top:
            floor = top[-1] // 1073741824 * 1073741824
            ids = [
                r[0]
                for r in c.execute(
                    """SELECT d.candidate FROM search_terms t JOIN search_docs d ON d.posting=t.rowid
            WHERE search_terms MATCH ? AND t.rowid>=? ORDER BY d.created DESC,d.candidate DESC LIMIT ?""",
                    (expr, floor, limit),
                )
            ]
        if ids:
            basic = records(c, u, ids)
    extra = records(c, u, "extra")
    texts = [
        " ".join(str(r[k]) for k in r if k in discovery.FILTERS and r[k]).casefold()
        for r in extra
    ]
    result = discovery.search(extra, texts, **data.model_dump(), window=limit)
    if total:
        for k, default in (
            ("state", "New"),
            ("location", "Unknown"),
            ("stack", "Unknown"),
        ):
            counts = Counter(result["facets"][k])
            counts[default] += total
            result["facets"][k] = dict(counts.most_common(12))
    result["total"] += total
    rows = basic + result["rows"]
    rows.sort(key=lambda r: (r["created"] or 0, r["id"]), reverse=True)
    result["rows"] = rows[data.offset : limit]
    return result
