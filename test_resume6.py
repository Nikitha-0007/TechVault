import io,unittest,zipfile,html
from pypdf import PdfWriter
from pypdf.generic import NameObject,DictionaryObject,DecodedStreamObject
import intake,resume6 as p,resume_text

def pdf(lines,columns=False):
    writer=PdfWriter()
    page=writer.add_blank_page(width=640,height=860)
    font=DictionaryObject({NameObject("/Type"):NameObject("/Font"),NameObject("/Subtype"):NameObject("/Type1"),NameObject("/BaseFont"):NameObject("/Helvetica")})
    page[NameObject("/Resources")]=DictionaryObject({NameObject("/Font"):DictionaryObject({NameObject("/F1"):font})})
    commands=[]
    for i,line in enumerate(lines):
        x=340 if columns and i>=len(lines)//2 else 25
        y=820-18*(i-len(lines)//2 if x==340 else i)
        commands.append(f"BT /F1 11 Tf {x} {y} Td ({line}) Tj ET")
    stream=DecodedStreamObject()
    stream.set_data("\n".join(commands).encode())
    page[NameObject("/Contents")]=writer._add_object(stream)
    b=io.BytesIO()
    writer.write(b)
    return b.getvalue()

def docx(lines):
    out=io.BytesIO()
    def element(t):
        return "<w:p><w:r><w:t>"+html.escape(t)+"</w:t></w:r></w:p>"
    def xml(body):
        return '<w:document xmlns:w="'+resume_text.W[1:-1]+'"><w:body>'+body+'</w:body></w:document>'
    with zipfile.ZipFile(out,"w") as z:
        z.writestr("[Content_Types].xml","<Types/>")
        z.writestr("word/header1.xml",xml(element(lines[0])))
        z.writestr("word/footer1.xml",xml(element(lines[-1])))
        z.writestr("word/document.xml",xml("<w:txbxContent>"+element(lines[1])+"</w:txbxContent><w:tbl>"+"".join("<w:tr><w:tc>"+element(t)+"</w:tc></w:tr>" for t in lines[2:-1])+"</w:tbl>"))
    return out.getvalue()

def stub(t,e):
    return {"facts":[]}

def example(i):
    name=["KAVYA","S. Rao","Neha Devi","Arun Roy","Isha Kapoor"][i%5]
    mail="fixture"+str(i)+"@example.invalid"
    phone=str(9800000000+i)
    lines=["Name: "+name,mail,phone,"Skills: ReactJS, Python","DOB: 13/07/1995"]
    expected=dict(full_name=name,emails=[mail],phones=[phone],phones_e164=["+91"+phone],
                  date_of_birth="1995-07-13",gender=None,skills=["React","Python"])
    if i%3:
        lines+=["Gender: Female"]
        expected["gender"]="Female"
    jobs=[] if i%4==0 else ["Example Labs "+str(i),"Demo Works "+str(i)]
    for j in jobs:
        lines+=["Company: "+j,"Title: Engineer"]
    projects=["Demo App "+str(i),"Site "+str(i)]
    degrees=["BSc","MSc"] if i%2 else ["BTech"]
    lines+=["Project: "+x for x in projects]+["Degree: "+x for x in degrees]
    expected.update(professional_experience=jobs,projects=projects,education=degrees)
    kind=["txt","pdf","two-column","docx"][i%4]
    if i==19:
        return "scanned","pdf",pdf([]),{"status":"OCR"}
    raw=docx(lines) if kind=="docx" else "\n".join(lines).encode() if kind=="txt" else pdf(lines,kind=="two-column")
    return kind,("pdf" if kind=="two-column" else kind),raw,expected

def evaluate(i):
    kind,ext,raw,expected=example(i)
    try:
        t=intake.extract("fixture."+ext,raw)
        row=p.enrich(t,{"fields":[]},stub)["profile6"]
        for k,f in (("skills","name"),("professional_experience","company"),("projects","name"),("education","degree")):
            row[k]=[x[f] for x in row[k]]
    except resume_text.NeedsOCR:
        row={"status":"OCR"}
    wrong=[];miss=[]
    for k,v in expected.items():
        if k not in row or row[k]!=v:
            (wrong if row.get(k) else miss).append(k)
    return kind,len(expected)-len(wrong)-len(miss),wrong,miss

class Test(unittest.TestCase):
    def test_documents(self):
        for i in range(20):
            with self.subTest(i=i):
                result=evaluate(i)
                self.assertEqual(result[2:],([],[]),result)
    def test_name(self):
        self.assertFalse(p.reasonable_name("Ravi Rao","Father: Ravi Rao"))
        self.assertFalse(p.reasonable_name("Software Developer","Software Developer"))
        self.assertIsNone(p.enrich("Skills: SQL",{"fields":[]},stub)["profile6"]["full_name"])
        r=p.enrich("Name: KAVYA\nDOB: 11/04/2001",{"fields":[]},stub)["profile6"]
        self.assertEqual((r["first_name"],r["last_name"]),("KAVYA",None))
    def test_sensitive(self):
        t=p.clean("Aadhaar: 1234 1234 1234\nPassport: A1234567\nPAN: ABCDE1234F\n+919876543210")
        self.assertEqual(t.count("[redacted]"),3)
        self.assertIn("+919876543210",t)
    def test_header_match(self):
        for raw,stem in [("Aruna\nRao","ArunaRao"),("KAVYA\tPhone","Kavya")]:
            data=p.enrich(raw,{"preview":raw,"fields":[]},stub)
            p.header_match(data,"Naukri_"+stem+"[1y_0m].pdf")
            self.assertEqual(data["profile6"]["full_name"].replace(" ","").lower(),stem.lower())
    def test_education_false_positive(self):
        def fake(t,e):
            return {"facts":[dict(field="education.institution",entry=1,value="Example University",source="Example University",confidence=1)]}
        self.assertEqual(p.enrich("Education: Example University",{"fields":[]},fake)["profile6"]["education"],[])
    def test_dates(self):
        self.assertEqual(p.experience([dict(start_date="2019",end_date="2022"),dict(start_date="2021-01",end_date="2023-01")]),48)
    def test_bad_response(self):
        calls=[]
        def bad(t,e):
            calls.append(e)
            return {"facts":[dict(field="full_name",entry=0,source="Fake",value="Fake",confidence=1)]}
        with self.assertRaises(p.ParseError):
            list(p.model("actual text",bad))
        self.assertTrue(len(calls)==2 and calls[-1])
    def test_full(self):
        text=("work\n"*4000)+"last line"
        self.assertEqual("".join(p.sections(text)),text)

if __name__=="__main__":
    for i in range(20):
        print(i+1,*evaluate(i))
    unittest.main()

