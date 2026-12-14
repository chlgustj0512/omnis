"""Exercise standard library calls from source, ONS, linked consumers and standalone OBC."""
import gzip,json,re,sys
from pathlib import Path
from tempfile import TemporaryDirectory
from text16_vectors import (ROOT,SRC,OUT,IMAGE,LIB,PARENT,EXE,read,digest,cli,quote,batch,
                           reference,properties,official,verify,ucd,save)

def bundle(d):
    # Recreate the *same* release IDs for a comparison only. Never use row
    # numbers to assign identity to an edited program.
    package=read(LIB)
    by_id={n["id"]:n for n in package["nodes"]}
    top={by_id[k]["attributes"]["name"]:by_id[k] for k in package["roots"]}
    data=cli("run",SRC/"문자규칙.omni")
    assert data.startswith('성공("') and data.endswith('")')
    table=json.loads(data[3:-1])
    assert len(table)==24*18 and all(40<=ord(c)<=85 for c in table)
    assert (SRC/"이음표.omni").read_bytes()==f'105 함수 이음표 모듈:문자\n105-1 출력 글자\n105-2 반환 "{table}"\n'.encode()
    source=b'\n'.join((SRC/name).read_bytes() for name in ["문자.omni","문자표.omni","이음표.omni"])
    plain=d/"혼용원문.omni"
    plain.write_bytes(source)
    tagged=['@package "'+package["packageId"]+'" {}']
    assigned=set()
    for line in source.decode().splitlines():
        if not line:continue
        number,kind,rest=(line.split(" ",2)+[""])[:3]
        path=number.split("-")
        if len(path)==1:parent=top[rest.split()[0]]
        node=parent
        for index in path[1:]:
            child=node["children"][int(index)-1]
            assert child["positionKey"]==index
            node=by_id[child["id"]]
        assert node["id"] not in assigned
        assigned.add(node["id"])
        tagged.append(f'{number} {kind} @id:"{node["id"]}" {rest}')
    assert assigned==set(by_id)
    rebuilt=d/"대조.omni";rebuilt.write_bytes(("\n".join(tagged)+"\n").encode())
    q=d/"문자.ons";cli("pack",q,rebuilt)
    assert q.read_bytes()==LIB.read_bytes()
    for lang in ("ko","en","both"):
        shown=d/(lang+".omni")
        cli("unpack",LIB,shown,"--lang",lang)
        if lang=="ko":assert shown.read_bytes()==(OUT/"고정문자.omni").read_bytes()
        copy=d/(lang+".ons")
        cli("pack",copy,shown)
        assert copy.read_bytes()==LIB.read_bytes()
    image=d/"재조립.obc"
    cli("build",q,image)
    assert image.read_bytes()==IMAGE.read_bytes()
    from_text=d/"원문.obc"
    cli("build",plain,from_text)
    verify(from_text,list(official()),["경계"])
    return plain,dict(statements=len(assigned),transitions=len(table),repack=["ko","en","both"],revision=package["revision"],
                      image=digest(image),sourceCases=1093)

def mixed_calls(plain):
    items=["","👩🏽‍💻","한🇰🇷é\r\n각","ab",'a\\b"c',"क्ष", "가나다","🇨🇦🇺🇸🇩","a🐱‍👤é한"]
    props=properties();queries=[];want=[]
    def add(op,args,value):
        queries.append(("문자::"+op,*args));want.append(value)
    for w in items:
        raw=w.encode()
        off=reference(w,props)
        for i in [-1,0,*range(1,len(off)+2),10**32]:
            for n in [-1,0,1,2,len(off)-1,len(off),10**32]:
                if i>=1 and n>=0 and i+n<=len(off):
                    a,b=off[i-1],off[i+n-1]
                    piece=raw[a:b].decode()
                    edited=raw[:a].decode()+"👋🏿"+raw[b:].decode()
                else:piece=edited=None
                for op in ("자르기","slice"):add(op,(w,i,n),piece)
                for op in ("교체","replace"):add(op,(w,i,n,"👋🏿"),edited)
                if n==1:
                    for op in ("조회","at"):add(op,(w,i),piece)
    add("교체",("가나다",2,1,""),"가다")
    add("교체",("a",2,0,"\u0301"),"a\u0301")
    for ask,answer,expected in zip(queries,batch(IMAGE,queries),want,strict=True):
        if expected is None:assert answer=="성공(없음)",(ask,answer)
        else:
            assert answer.startswith("성공(있음(") and answer.endswith("))"),(ask,answer)
            assert json.loads(answer[6:-2],strict=False)==expected,(ask,answer,expected)
    word="한🇰🇷👨‍👩‍👧‍👦é"
    routes=[("길이",[word],"4"),("경계",[word],"[0, 9, 17, 42, 45]"),("부호수",[word],"14"),
            ("조회",[word,1],'성공(있음("한"))'),("slice",[word,2,2],'성공(있음("🇰🇷👨‍👩‍👧‍👦"))'),
            ("교체",[word,3,1,"셋"],'성공(있음("한🇰🇷셋é"))'),("length",["a\u0301"],"1"),
            ("나누기",[""],"성공([])")]
    for name,args,value in routes:
        for program in [plain,LIB,IMAGE]:
            actual=cli("run",program,"문자::"+name,*[z for x in args for z in ("--arg",quote(x))])
            assert actual==value,(name,actual,value)
    return dict(changes=len(queries),crossChecks=len(routes)*3,paths=["source","ons","obc"])

def consumers(d):
    examples=0
    for sample,alias,entry in [("이름표","문자","이름표"),("nameplate","graphemes","shorten")]:
        lock=d/(alias+".lock");img=d/(sample+".obc")
        cli("lock",lock,LIB,"문자",alias)
        assert lock.read_bytes()==(OUT/lock.name).read_bytes()
        cli("build",SRC/(sample+".omni"),img,"--lock",lock,"--library",LIB)
        assert img.read_bytes()==(OUT/img.name).read_bytes()
        assert cli("run",img)=='성공("한👨‍👩‍👧‍👦🇰🇷…")'
        queries=[(entry,"ㄱ",0),(entry,"a",1),(entry,"a한",1),(entry,"🇰🇷a",2),(entry,"",2)]
        assert list(batch(img,queries))==['실패("E_NAME_LIMIT")','성공("a")','성공("…")','성공("🇰🇷a")','성공("")']
        examples+=1+len(queries)
    changed=d/"변경.omni"
    raw=(OUT/"고정문자.omni").read_bytes()
    assert raw.count(b'offsets')==1
    changed.write_bytes(raw.replace(b'offsets',b'offsetsNext'))
    proposal=d/"변경.ons";cli("pack",proposal,changed)
    assert read(proposal)["packageId"]==read(LIB)["packageId"] and read(proposal)["revision"]!=read(LIB)["revision"]
    dest=d/"금지.obc"
    cli("build",SRC/"이름표.omni",dest,"--lock",OUT/"문자.lock","--library",proposal,fail="E_REVISION")
    assert not dest.exists()
    for word,code in [('문자::성질(원문:"A",시작:0,첫수:65,크기:1)',"E_VISIBILITY"),('문자::길이(3)',"E_TYPE")]:
        bad=d/"오용.omni";bad.write_bytes(("1 함수 주함수\n1-1 출력 정수\n1-2 반환 "+word+"\n").encode())
        cli("build",bad,dest,"--lock",OUT/"문자.lock","--library",LIB,fail=code)
        assert not dest.exists()
    faults=[]
    for data,error in [([0],"E_TEXT_NUL"),([256],"E_BYTE_RANGE"),([-1],"E_BYTE_RANGE"),
                       ([240,128,128,128],"E_UTF8"),([237,160,128],"E_UTF8"),([195],"E_UTF8"),([128],"E_UTF8")]:
        f=d/"입력.omni"
        f.write_bytes(f'1 함수 주함수\n1-1 출력 결과<글자,글자>\n1-2 반환 글자.바이트에서({data})\n'.encode())
        assert cli("run",f)==f'실패("{error}")'
        faults.append(error)
    return dict(examples=examples,denied=["E_REVISION","E_VISIBILITY","E_TYPE"],badBytes=faults)

def budget(d):
    initial=d/"사전확인.omni";image=d/"사전확인.obc"
    initial.write_bytes(gzip.decompress((ucd.DATA/"기준.omni.gz").read_bytes()))
    cli("build",initial,image)
    verify(image,list(official()),["경계"])
    results={}
    for unit in ["A","한","👩"]:
        value=quote(unit*4000)
        old="4000" if unit=="A" else "E_RESOURCE"
        if old=="4000":assert cli("run",image,"문자::길이","--arg",value)==old
        else:cli("run",image,"문자::길이","--arg",value,fail=old)
        assert cli("run",IMAGE,"문자::길이","--arg",value)=="4000"
        results[unit]=[old,"4000"]
    cli("run",IMAGE,"문자::길이","--arg",quote("한"*10000),fail="E_RESOURCE")
    return dict(cases=results,baseline=digest(initial),baselineOfficial=1093,knownLimit="한 × 10000 → E_RESOURCE")

def check():
    original=digest(LIB)
    with TemporaryDirectory(dir=ROOT/"tmp",prefix="한글 글자 검수 ") as tmp:
        d=Path(tmp)
        plain,rep=bundle(d)
        result=dict(rebuild=rep,ranges=mixed_calls(plain),link=consumers(d),budget=budget(d))
    assert digest(LIB)==original
    return result
if __name__=="__main__":
    if not __debug__:raise ValueError("Assertions required")
    result=check()
    save(OUT/"regression.json",result)
    print(result)
