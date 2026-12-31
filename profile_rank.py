"""Local layout rankers. Features never contain raw resume words or contact details."""

import re
from functools import lru_cache

KEYS = ("name", "company", "title")
ROLE = re.compile(
    r"\b(?:developers?|engineers?|architect|manager|consultant|analyst|specialist|lead|designer|director|administrator|programmer|officer|tester|scientist|executive|coordinator|recruiter|associate|intern|accountant|head|supervisor|trainer|support engineer|technician|scrum master|product owner|team leader|developer|SDE|SDET|DBA|CEO|CTO|VP|AVP)\b",
    re.I,
)
ORG = re.compile(
    r"\b(?:incorporated|inc|pvt|private|limited|ltd|LLP|LLC|corp|corporation|group|technologies|technologies|solutions|infotech|consultancy services|systems|software services|labs|bank|networks|services|ventures|associates|consulting|technolabs|analytics|innovations|digital|softwares)\b\.?",
    re.I,
)
SUFFIX = re.compile(
    r"\b(?:ltd|private limited|limited|llp|llc|inc|corporation|pvt|corp)\b\.?$", re.I
)
WORK = re.compile(
    r"\b(?:work experience|professional experience|experience|employment|employer|organization|work history|career history|work summary|work profile|professional background|career progression)\b",
    re.I,
)
CURRENT = re.compile(
    r"\b(?:present|current(?:ly)?|till date|now|ongoing|till today)\b", re.I
)
YEAR = re.compile(r"\b(?:19|20)\d\d\b")
LABEL = re.compile(
    r"^(?P<label>(?:candidate|full|applicant)(?:\s+name)?|name|(?:current\s+)?(?:company|organization|organisation|employer|job title|title|designation|position|role)(?:\s+name)?)\s*(?::|[-–|])\s*",
    re.I,
)
CONTACT = re.compile(
    r"[\w.+-]+@[\w.-]+\.[a-zA-Z]{2,}|\b(?:phone|email|mobile|contact|linkedin)\b|(?:\+?\d[\s().-]*){9,}",
    re.I,
)
NOT_NAME = re.compile(
    r"\b(?:profile|resume|curriculum|vitae|summary|objective|career|details|email|address|contact|work|experience|certified|skills|project|qualification|education|personal|phone|india|confidential|technical|available|full|time|software|data|java|python|cloud|web|stack|developer|engineer|professional|development|technology|design|business|marketing|senior|junior|team|mobile|testing|test|management|product|science|office|international|candidate|name|mumbai|noida|delhi|hyderabad|bengaluru|bangalore|chennai|pune|gurgaon|kolkata|kerala|telangana|karnataka|tamil|nadu|and|with|the|as|from|company|employment|history|functional|linkedin|github|portfolio|information|role|training|school|university|college|declaration|certifications|certification|english|hindi|hobbies|languages|summary|about|me|highlights|achievements|engineering|technology|devops|solutions|support|consulting|years?|experienced|engineering|responsibilities|executive|specialist|leadership)\b",
    re.I,
)
BAD = re.compile(
    r"\b(?:worked|working|responsibilities|i am|seeking|looking|years?|experience|knowledge|skills|using|worked|developed|handled|responsible|education|college|university|degree|bachelor|master of|proficient|client|customers?|involved|projects?|environment|training|certified|expertise|my|who|with over|able|ability|career|objective|summary|location|email|mobile|website|about|address|duration|period|description|professional profile)\b",
    re.I,
)
SEP = re.compile(
    r"\s*[|•●▪◆]\s*|\t+| {3,}|\s+[-–—]\s+|\s+[@]\s+|\s+(?:at|for|as|with)\s+|\s*,\s+|\s+(?=(?:email|mobile|phone|linkedin|contact|e-mail|mail)\s*[:\-])",
    re.I,
)
DATE = re.compile(
    r"\s*[\[(]?(?:\b(?:from|since)\s+)?\b(?:(?:jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec)[a-z]*[\s.,'/-]*|[01]?\d[-/])?(?:19|20)\d{2}\b",
    re.I,
)
TRIM = " \t\r\n|•▪●◆:–—-()[];,~"
NAME = re.compile(r"[^\W\d_]+(?:[ .’'-]+[^\W\d_]+){1,5}\.?")


def norm(x):
    return " ".join(re.findall(r"[^\W_]+", x.casefold()))


def anchored(value, local):
    parts = [w for w in norm(value).split() if len(w) >= 3]
    return len(parts) >= 2 and any(all(w in a for w in parts) for a in local)


def options(text):
    text = text[:18000]
    lines = [
        m.group().strip()[:400]
        for m in re.finditer(r"[^\r\n]+", text)
        if m.group().strip()
    ][:150]
    local = [
        re.sub("[^a-z]", "", x.lower())
        for x in re.findall(r"([\w.+-]{2,64})@[\w.-]+", text[:2400])
    ][:5]
    context = -500
    seen = set()
    for i, raw in enumerate(lines):
        line = raw.strip(TRIM)
        if WORK.search(line) and len(line) < 65:
            context = i
        if re.fullmatch(
            r"(?:technical skills|skills|education|academics|projects|personal details|references|certifications)",
            line,
            re.I,
        ):
            context = -500
        prev = lines[i - 1] if i else ""
        after = lines[i + 1] if i + 1 < len(lines) else ""
        nearby = " ".join(lines[max(0, i - 1) : i + 2])
        if (
            i > 15
            and i - context > 9
            and not (
                ROLE.search(line)
                or ORG.search(line)
                or LABEL.match(line)
                or CURRENT.search(nearby)
            )
        ):
            continue
        prefix = LABEL.match(line)
        label = prefix["label"].casefold() if prefix else ""
        line = line[prefix.end() :] if prefix else line
        line = re.sub(
            r"^(?:(?:currently\s+)?(?:working|worked|employed)\s+(?:in|as|at|with|for)\s+)(?:an?\s+)?",
            "",
            line,
            flags=re.I,
        )
        line = DATE.split(line, 1)[0]
        chunks = SEP.split(line)[:9]
        for j, chunk in enumerate(chunks):
            v = chunk.strip(TRIM)
            v = re.split(r"\s+(?=[\w.+-]+@|\+?\d[\d()-]{6,}|https?://)", v, 1)[0].strip(
                TRIM
            )
            if (
                not 3 <= len(v) <= 85
                or (i, v) in seen
                or "@" in v
                or ":" in v
                or "www." in v.lower()
                or len(v.split()) > 9
            ):
                continue
            seen.add((i, v))
            if (
                BAD.search(v)
                or re.search(r"[\d]{5}|[!?={}<>]|\. ", v)
                and not NAME.fullmatch(v)
            ):
                continue
            role = bool(ROLE.search(v))
            org = bool(ORG.search(v))
            suf = bool(SUFFIX.search(v))
            count = len(v.split())
            person = bool(
                i < 11
                and NAME.fullmatch(v)
                and not NOT_NAME.search(v)
                and not role
                and not org
                and count <= 5
            )
            match = person and anchored(v, local)
            emp = bool(
                not role
                and re.search(r"[a-zA-Z]{2}", v)
                and (
                    org
                    or re.search("company|organi|employer", label)
                    or (
                        i - context <= 6
                        and (YEAR.search(nearby) or ROLE.search(nearby))
                    )
                    or (role is False and ROLE.search(raw) and j > 0 and i < 30)
                )
            )
            if not (person or role or emp):
                continue
            f = tuple(
                float(x)
                for x in (
                    i == 0,
                    i == 1,
                    i < 4,
                    i < 8,
                    i < 16,
                    i < 40,
                    i > 80,
                    j == 0,
                    j > 0,
                    len(chunks) == 1,
                    i - context <= 3,
                    i - context <= 8,
                    bool(WORK.search(prev)),
                    bool(WORK.search(raw)),
                    bool(CURRENT.search(raw)),
                    bool(CURRENT.search(nearby)),
                    bool(YEAR.search(raw)),
                    bool(YEAR.search(nearby)),
                    bool(CONTACT.search(raw)),
                    bool(CONTACT.search(after)),
                    bool(CONTACT.search(prev)),
                    bool(CONTACT.search(nearby)),
                    count == 1,
                    count == 2,
                    count == 3,
                    count >= 5,
                    len(v) > 40,
                    v.istitle(),
                    v.isupper(),
                    v.islower(),
                    any(c.isdigit() for c in v),
                    v[0].isupper(),
                    all(w[0].isupper() for w in v.split()),
                    person,
                    match,
                    role,
                    org,
                    suf,
                    bool(ORG.search(prev)),
                    bool(ORG.search(after)),
                    bool(ROLE.search(prev)),
                    bool(ROLE.search(after)),
                    bool(ORG.search(raw)),
                    bool(ROLE.search(raw)),
                    bool(re.search(r"company|organi|employer", label)),
                    bool(re.search("role|designation|title|position", label)),
                    bool(re.search("name|candidate", label)),
                    bool(re.search(r"\b(?:at|with|working|employed)\b", raw, re.I)),
                    bool(
                        re.search(
                            r"\b(?:sr|jr|senior|lead|junior|principal|associate|chief|executive|assistant|technical)\b",
                            v,
                            re.I,
                        )
                    ),
                    bool(
                        re.search(
                            r"\b(?:engineer|developer|manager|consultant|architect|analyst|lead|designer|specialist|administrator|tester|scientist|executive|intern|programmer|officer|recruiter|engineer ii|engineer iii)\b\.?$",
                            v,
                            re.I,
                        )
                    ),
                    bool(
                        re.search(
                            r"\b(?:profile|resume|declaration|reference|personal)\b",
                            nearby,
                            re.I,
                        )
                    ),
                    bool(re.search(r"\b(?:project|client|previous|past)\b", raw, re.I)),
                    bool(re.search(r"\b(?:in|of|the|on|and|to)\b", v, re.I)),
                    bool(re.search(r"^(?:[A-Z]\.?\s+){1,2}\w+|\s[A-Z]\.?$", v)),
                    bool(
                        re.search(
                            r"\b(?:services|solutions|consulting|technology|systems|technologies|software)\b$",
                            v,
                            re.I,
                        )
                    ),
                    bool(ROLE.search(nearby)),
                    bool(ORG.search(nearby)),
                    len(raw) > 110,
                )
            )
            allowed = (
                person and (match or i < 5 and not v.islower() and v[0].isupper()),
                emp
                and not match
                and not re.match(r"^(?:in|and|on|to|the|of|an?|for|as|at)\b", v, re.I)
                and not re.search(r"\b(?:previous|client)\b", raw, re.I),
                role
                and not suf
                and not re.match(r"^(?:in|and|on|to|the|of|an?|for|as|at)\b", v, re.I)
                and not re.search(r"\b(?:previous|client)\b", raw, re.I),
            )
            yield v, f, allowed, i


@lru_cache(maxsize=1)
def weights():
    from profile_weights import MODEL

    return MODEL


def headline(value, i, features, near_identity=False):
    # A short standalone role heading, adjacent to contact details or an employer.
    if i > 5 or len(value.split()) > 6 or len(value.split()) < 2:
        return False
    if not (features[21] or features[56] or near_identity):
        return False
    if not re.fullmatch(r"[\w .+#&()/-]+", value):
        return False
    if re.search(
        r"\b(?:previous|former|desired|seeking|aspiring|looking|hiring|job|want|my|has|have|am|from|of|in|at|to|salesforce certified|position|worked|resume|courses|certification|reporting|responsible|skills|role|as|a|the|for|this|by|on|team of)\b",
        value,
        re.I,
    ):
        return False
    return bool(
        re.search(
            r"\b(?:engineer|developer|manager|analyst|architect|consultant|scientist|specialist|administrator|designer|programmer|tester|recruiter|officer|technician|coordinator|executive|lead|scrum master|product owner|team leader)(?:\s+(?:i|ii|iii))?$",
            value,
            re.I,
        )
    )


def date_only(v):
    return bool(
        re.fullmatch(
            r"(?:[a-z]{3,9}[\s,./-]*)?(?:19|20)\d\d\s*(?:[-–—]|to)\s*(?:(?:[a-z]{3,9}[\s,./-]*)?(?:19|20)\d\d|present|current|now|till date)",
            v.strip(),
            re.I,
        )
    )


def predict(text, model=None):
    model = weights() if model is None else model
    best = {}
    headings = {}
    last_identity = -100
    for value, features, allowed, i in options(text):
        if features[34]:
            last_identity = i
        for ok, key in zip(allowed, KEYS):
            if not ok or key not in model:
                continue
            intercept, coef, threshold = model[key]
            if len(coef) != len(features):
                continue
            score = intercept + sum(w * x for w, x in zip(coef, features))
            if (
                key == "title"
                and score >= -1.5
                and headline(value, i, features, 0 < i - last_identity <= 2)
            ):
                headings[norm(value)] = value
            if score >= threshold and (key not in best or score > best[key][0]):
                best[key] = (score, value)
    if "title" not in best and len(headings) == 1:
        best["title"] = (0, next(iter(headings.values())))
    return {key: value for key, (_, value) in best.items()}
