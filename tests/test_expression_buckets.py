"""Check the actual OMNIS keyword function against the shipped preceding dictionary."""
import json,re,tempfile
from pathlib import Path
from zipfile import ZipFile
from test_build_record_results import ROOT,STAGE,FILES,PRIOR,EXE,TOOL,OUT,FRESH,digest,ok

def extract(text):
    return text[text.index("525 함수 식기호 "):text.index("526 함수 병기다음 ")]
def entries(text):
    found={}
    for condition,label in re.findall(r'^\S+ 조건 값:(data=.*)\n.*\n.*반환 "(.+)"',text,re.M):
        for literal in re.findall(r'data=(\[.*?\])',condition):
            name="".join(map(chr,json.loads(literal)))
            assert name not in found,name
            found[name]=label
    return found

def fixture():
    with ZipFile(PRIOR) as z:
        prior=extract(z.read("generator.omni").decode())
    body=extract((STAGE/"generator.omni").read_text(encoding="utf8"))
    assert body==extract((ROOT/"src/bootstrap/expr/식표기.omni").read_text(encoding="utf8"))
    old=entries(prior);new=entries(body)
    assert old==new
    words={k:v for k,v in old.items() if k.isalpha() or "_" in k}
    punct={k:v for k,v in old.items() if k not in words}
    assert len(words)==239 and len(set(words.values()))==119
    checks=[("name",k,v) for k,v in words.items()]+[("punct",k,v) for k,v in punct.items()]
    # Preserve the bucket and length, changing an unrelated code point.
    for word in words:
        similar=word[:-1]+chr(ord(word[-1])+7)
        checks.append(("name",similar,words.get(similar,"")))
        checks.append(("name",word+"0",""))
    checks.extend([("name",k,"") for k in punct]+[("punct",k,"") for k in words])
    checks.extend([("name","",""),("string","true",""),("number","참",""),("name","참","")])
    boot=ROOT/"src/bootstrap/lex"
    src=(boot/"이름정규화.omni").read_text(encoding="utf8").split("\n2 ")[0]+"\n"
    src+=(boot/"낱말.omni").read_text(encoding="utf8").split("\n11 ")[0]+"\n"+body
    expected={}
    for j,i in enumerate(range(0,len(checks),75),600):
        batch=checks[i:i+75]
        src+=f"\n{j} 함수 시험{j} 모듈:글자분석 범위:공개\n{j}-1 출력 목록<글자>\n{j}-2 변수 답 종류:목록<글자> 값:[]\n"
        for n,(kind,word,_) in enumerate(batch,3):
            codes=",".join(str(ord(c)) for c in word)
            token=f'낱말(kind:"{kind}",begin:0,end:1,line:1,spelling:[{codes}])'
            src+=f"{j}-{n} 바꾸기 대상:답 값:목록.추가(답,식기호({token}))\n"
        src+=f"{j}-{len(batch)+3} 반환 답\n"
        expected[f"글자분석::시험{j}"]=[v for _,_,v in batch]
    return src,expected,dict(aliases=len(words),meanings=len(set(words.values())),punct=len(punct),
                             tested=len(checks),guards=body.count("조건 값:bucket="))

def audit(w):
    src,expected,detail=fixture()
    path=w/"words.omni";path.write_bytes(src.encode())
    images=[]
    for i,exe in enumerate((EXE,FRESH,TOOL)):
        img=w/f"words{i}.obc";ok(exe,"build",path,img);images.append(digest(img))
    assert len(set(images))==1
    for fn,want in expected.items():
        actual=json.loads(ok(TOOL,"run",img,fn))
        assert actual==want,(fn,[(k,a,b) for k,(a,b) in enumerate(zip(actual,want)) if a!=b])
    return dict(**detail,toolSha256={k:digest(STAGE/k) for k in FILES},source=digest(path),
                prior=digest(PRIOR),image=images[0])
if __name__=="__main__":
    OUT.mkdir(exist_ok=True,parents=True)
    with tempfile.TemporaryDirectory(dir=ROOT/"tmp") as d:
        info=audit(Path(d))
        (OUT/"keywords.json").write_text(json.dumps(info,ensure_ascii=False,indent=2),encoding="utf8")
        print("PASS",info["tested"],"expression classifications")
