import io
import re
from defusedxml import ElementTree as ET
from pypdf import PdfReader

W="{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"

class NeedsOCR(ValueError):
    pass

def docx_text(raw):
    import intake
    parts=dict(intake.unpack(raw,True))
    if "[Content_Types].xml" not in parts or any(k.lower().endswith((".bin",".exe",".dll")) for k in parts):
        raise ValueError("Embedded content")
    def render(node):
        tag=node.tag
        if tag==W+"t":
            return node.text or ""
        if tag in (W+"br",W+"cr"):
            return "\n"
        if tag==W+"tab":
            return "\t"
        if tag.endswith("}Fallback") or tag==W+"del":
            return ""
        if tag==W+"tr":
            return "\t".join(render(c).strip() for c in node if c.tag==W+"tc")+"\n"
        body="".join(map(render,node))
        if tag==W+"txbxContent":
            return "\n"+body+"\n"
        return body+("\n" if tag==W+"p" else "")
    keys=lambda name:sorted(k for k in parts if re.fullmatch("word/"+name+r"\d+\.xml",k))
    text="\n".join(render(ET.fromstring(parts[k])) for k in [*keys("header"),"word/document.xml",*keys("footer")])
    if not text.strip():
        raise NeedsOCR()
    return text

def page_text(page):
    text=page.extract_text() or ""
    if sum(ch.isalnum() for ch in text)<4:
        raise NeedsOCR()
    try:
        rows=page.extract_text(extraction_mode="layout",layout_mode_space_vertically=False).splitlines()
    except (ValueError,TypeError,IndexError,KeyError,ZeroDivisionError):
        return text
    if not rows or len("".join("".join(rows).split())) < .96*len("".join(text.split())):
        return text
    gaps={}
    for line in rows:
        for m in re.finditer(r"(?<=\S) {5,}(?=\S)",line):
            gaps[m.end()]=gaps.get(m.end(),0)+1
    if not gaps:
        return text
    cut=max(gaps,key=gaps.get)
    if gaps[cut]<3 or cut<12 or cut>140:
        return text
    if any(re.search(r"(?i)degree|qualification",r[:cut]) and re.search(r"(?i)institution|university|score|year",r[cut:]) for r in rows):
        return "\n".join(re.sub(" {5,}","\t",r.strip()) for r in rows)
    left,right=[],[]
    for r in rows:
        if len(r)>cut and r[cut-1:cut].strip():
            left.append(r.strip())
        else:
            left.append(r[:cut].strip())
            right.append(r[cut:].strip())
    return "\n".join(filter(None,left+right))

def pdf_text(data):
    pdf=PdfReader(io.BytesIO(data),strict=True)
    if pdf.is_encrypted or not 1<=len(pdf.pages)<=30:
        raise ValueError("Invalid PDF")
    return "\n".join(map(page_text,pdf.pages))

