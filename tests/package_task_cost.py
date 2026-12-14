"""Portable reproduction of the exact aggregate costs. No inference and no network."""
from check_cost_map import PAGE,render
from review_number_cost import COURSE,CSV,ONS,BIN,UNITS
from test_number_reader import (ROOT,OUT,TOOL,MODULES,SOURCES,Path,tempfile,get,digest,run,json,sys)
from package_number_reader import files as reader_files
from zipfile import ZipFile,ZipInfo,ZIP_DEFLATED
from pypdf import PdfReader
import subprocess
DEST=ROOT/"output/task-cost-0.23"
NAME="OMNIS_과제당비용_Windows-x64.zip"
SCRIPT=SOURCES/"과제비용.ps1"
PDF=ROOT/"output/pdf/OMNIS_과제당비용_0.23-dev.pdf"
def verify(folder):
    rec=get("verification")
    for base,field in [(OUT,"outputSha256"),(ROOT,"sourceSha256")]:
        for rel,hashcode in rec[field].items():assert digest(base/rel)==hashcode,rel
    assert render()==PAGE.read_bytes()
    pdf=PdfReader(PDF);assert len(pdf.pages)==2
    for i,p in enumerate(pdf.pages):
        links=p["/Annots"];assert len(links)==1 and links[0].get_object()["/Dest"][0].idnum==pdf.pages[1-i].indirect_reference.idnum
    assert all(v in pdf.pages[0].extract_text()for v in ["73,275","78,423","7,327.50","6,535.25"])
    assert all(v in pdf.pages[1].extract_text()for v in ["10번","184,010","135,410","2 / 12"])
    files=reader_files()[:8]+[*MODULES,COURSE,CSV,ONS,BIN,SCRIPT,SOURCES/"과제비용안내.txt",PDF,PAGE]
    archive=folder/NAME
    with ZipFile(archive,"w") as z:
        for f in files:
            z.writestr(ZipInfo(f.name,(2026,12,13,0,0,0)),f.read_bytes(),compress_type=ZIP_DEFLATED)
    dest=folder/"설치 시험";dest.mkdir()
    with ZipFile(archive) as z:
        assert z.testzip() is None and len(z.namelist())==len(files)
        for f in files:
            raw=z.read(f.name);assert raw==f.read_bytes()
            (dest/f.name).write_bytes(raw)
    out=dest/"재집계.obc"
    run(dest/TOOL.name,"build",dest/ONS.name,out)
    assert digest(out)==digest(BIN)
    def invoke(*options,error=False):
        p=subprocess.run(["pwsh","-NonInteractive","-NoProfile","-File",dest/SCRIPT.name,*options],cwd=dest,capture_output=True,timeout=40)
        assert bool(p.returncode)==bool(p.stderr)==error,(options,p.stdout.decode()[:200],p.stderr.decode()[:500])
        if error:
            assert not p.stdout and "집계를 보류" in p.stderr.decode()
            return "refused"
        return p.stdout.decode().strip()
    default=invoke();assert "26141/4" in default and "14655/2" in default
    results=get("cost")["scores"];n=0
    for study,ref in results.items():
        for unit in UNITS:
            obj=json.loads(invoke("-Study",study,"-규칙",unit,"-원문출력"))
            assert obj["시험"]==study and obj["규칙"]==unit
            assert len(obj["집계"])==len(ref) and set(r["방식"]for r in obj["집계"])==set(ref)
            for r in obj["집계"]:
                a=ref[r["방식"]][unit]
                assert r==dict(방식=r["방식"],과제수=str(a["과제수"]),수정성공=str(a["성공수"]),보류정답=str(a["보류정답"]),
                    재시도=str(a["재시도"]),전체기록=str(a["총비용"]),수정당=a["수정당"] or "계산 불가",정답당=a["정답당"] or "계산 불가")
                n+=1
    assert n==57 and all(digest(f)==digest(dest/f.name) for f in files)
    (dest/CSV.name).write_bytes(CSV.read_bytes()+b"\r\n")
    assert invoke(error=True)=="refused"
    data=dict(name=NAME,sha256=digest(archive),bytes=archive.stat().st_size,files={x.name:digest(x)for x in files},
              prior=digest(OUT/"verification.json"),checks=n,default=default,modifiedInput="refused",pages=2,
              verifier=digest(Path(__file__)),author=digest(ROOT/"tmp/pdfs/review_task_cost.py"))
    if "--record" in sys.argv:
        DEST.mkdir(exist_ok=True)
        if not (DEST/NAME).exists():(DEST/NAME).write_bytes(archive.read_bytes())
        if not (DEST/"verification.json").exists():
            (DEST/"verification.json").write_bytes((json.dumps(data,ensure_ascii=False,indent=2)+"\n").encode())
    assert digest(DEST/NAME)==data["sha256"] and json.loads((DEST/"verification.json").read_bytes())==data
    print("PASS",n,default,data["sha256"])
if __name__=="__main__":
    if not __debug__:raise SystemExit("Run without -O")
    with tempfile.TemporaryDirectory(dir=ROOT/"tmp") as tmp:verify(Path(tmp))
