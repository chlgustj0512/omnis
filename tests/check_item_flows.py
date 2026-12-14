"""An ONS1 change may be legal even when the requested business result fails."""
from test_list_edit import EXE,BEFORE,OUT,ROOT,read,checked,digest,save,Path,sys,tempfile,json
from source_fixture import fixed_id,pin
def run(w):
    tests={};refused={}
    for name,src,path in [("발주",OUT/"발주수량.omni","1-2"),("취소",ROOT/"examples/tasks/화면닫기.omni","4-2")]:
        original=src.read_text("utf8").rstrip()
        if name=="취소":original+="\n4 함수 여분\n4-1 출력 목록<정수>\n4-2 반환 [4,7,4]"
        p=w/(name+".omni");base=w/(name+".ons")
        p.write_bytes(pin(original,name,1,True).encode());checked(BEFORE,"pack",base,p)
        addr=fixed_id(name+"/1/"+path);rev=read(base)["revision"]
        saved=base.read_bytes()
        def execute(f):
            text=[checked(tool,"go",f).stdout.decode().strip()for tool in (EXE,BEFORE)]
            assert text[0]==text[1]
            return text[0]
        prior=execute(base)
        if name=="발주":assert prior=="성공(성공(15))"
        else:assert "화면 닫힘" in prior
        changes={}
        for new in ("0","-7","12"):
            target=w/f"{name}{new}.ons";oracle=w/f"target{name}{new}.ons"
            p.write_bytes(pin(original.replace("[4,7,4]",f"[4,{new},4]"),name,1,True).encode())
            checked(BEFORE,"pack",oracle,p)
            proposal=json.loads(checked(EXE,"preview-item",base,rev,addr,"7",new).stdout)
            confirmed=json.loads(checked(EXE,"replace-item",base,rev,target,addr,"7",new,"--expect",proposal["revision"]).stdout)
            assert confirmed==proposal and target.read_bytes()==oracle.read_bytes()
            assert read(target)["revision"]==proposal["revision"]
            after=execute(target)
            expected=prior if name=="취소"else ('성공(실패(실행실패("음수 수량")))'if new=="-7"else f"성공(성공({8+int(new)}))")
            assert after==expected and base.read_bytes()==saved
            changes[new]=dict(package=digest(target),output=after)
        for suffix,tamper in [("value",saved.replace(b'["integer","7"]',b'["integer","6"]')),
                              ("drop",saved[:-2]),("extra",saved+b"{}")]:
            bad=w/f"{name}{suffix}.ons";bad.write_bytes(tamper)
            assert tamper!=saved
            out=w/"거부.ons"
            checked(EXE,"replace-item",bad,rev,out,addr,"7","0",fail="E_PACKAGE")
            assert not out.exists()
            refused[name+suffix]=digest(bad)
        tests[name]=dict(source=digest(src),package=digest(base),prior=prior,changes=changes)
    return dict(binary=digest(EXE),tasks=tests,corrupt=refused)
if __name__=="__main__":
    if not __debug__:raise SystemExit("no -O")
    with tempfile.TemporaryDirectory(dir=ROOT/"tmp")as d:r=run(Path(d))
    save("flows",r)
    print("PASS",r["tasks"]["취소"]["prior"],len(r["corrupt"]))
