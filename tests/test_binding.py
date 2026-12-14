"""Development and negative controls only, before generating any new evaluation cases."""
from pathlib import Path
from tempfile import TemporaryDirectory
import json,sys
import trial_binding as t
from build_binding import OLD,cmd,build

def query(q,prior,target,arm="split",tool=t.BIN):
    reader,image=(t.binding,t.IMG) if arm=="split" else (t.prev.amount,t.prev.IMAGE)
    return reader.inspect(lambda *args:json.loads(cmd(tool,*args)),image,q,prior,target)

def slices():
    sample="A한🙂é"
    points={0}
    data=sample.encode()
    for i in range(1,len(data)+1):
        try:data[:i].decode()
        except UnicodeDecodeError:continue
        points.add(i)
    count=0
    for i in range(-1,len(data)+2):
        for j in range(-1,len(data)+2):
            result=cmd(t.BIN,"run",t.OUT/"글자구간.obc","글자구간::읽기","--arg",json.dumps(sample,ensure_ascii=False),
                       "--arg",str(i),"--arg",str(j))
            if not 0<=i<=j<=len(data):assert result=='실패("E_RANGE")'
            elif i not in points or j not in points:assert result=='실패("E_UTF8_BOUNDARY")'
            else:
                assert result.startswith("성공(") and json.loads(result[3:-1])==data[i:j].decode()
            count+=1
    return count

def search():
    s="🙂한a한한"
    raw=s.encode()
    count=0
    for start in (-1,0,2,4,7,8,11,len(raw),len(raw)+1):
        for word in ("","한","한한","🙂","a한","x"):
            result=cmd(t.BIN,"run",t.OUT/"글자구간.obc","글자구간::찾기","--arg",json.dumps(s,ensure_ascii=False),
                       "--arg",json.dumps(word,ensure_ascii=False),"--arg",str(start))
            if not 0<=start<=len(raw):expected='실패("E_RANGE")'
            elif start==2:expected='실패("E_UTF8_BOUNDARY")'
            elif not word:expected='실패("E_EMPTY")'
            else:
                pos=raw.find(word.encode(),start)
                expected='성공(없음)' if pos<0 else f'성공(있음({pos}))'
            assert result==expected,(start,word,result)
            count+=1
    return count

def exercise(home):
    allcases=t.read(t.shapes.SUITE)["cases"]
    projects=t.read(t.shapes.PROJECTS)["projects"]
    data=[]
    for i in [0,2]:
        src=t.shapes.BASE/str(i)
        p,c=projects[i],allcases[i]
        old,goal=p["old"],c["new"]
        q=c["steps"][0]["request"]
        for arm in t.ARMS:
            for mode in ("direct","wrong","prior","scope","foreign"):
                d=home/f"{i}-{arm}-{mode}"
                d.mkdir()
                text=q
                if mode=="prior":text=q.replace(str(old)+"원짜리",str(old+1)+"원짜리")
                if mode=="foreign":text=q.replace("원짜리","원짜리 상품의 배송비")
                def respond(messages,schema,j):
                    action=dict(tool="list") if j==0 else dict(tool="ask")
                    if j==1:
                        result=json.loads(messages[-1]["content"])
                        hasOffer=arm=="split" and i==0 and mode in ("direct","wrong","scope")
                        assert ("검토안" in result)==hasOffer,(mode,arm,result)
                        action=dict(tool="edit",target=result["편집후보"][0]["target"],old=old,at=1,new=goal)
                        if hasOffer:assert result["검토안"]==action
                        if mode=="wrong":action["new"]+=1
                        if mode=="scope":action["target"]=result["나머지표지"][0]
                    return dict(answer=json.dumps(action),input=0,output=0)
                row=t.execute(src,d,p,dict(c,steps=[dict(request=text)]),arm,respond)
                expected=arm=="split" and mode=="direct"
                assert row["verdict"]["complete"]==row["verdict"]["saved"]==expected
                assert row["commands"].count("save-literals")==int(expected)
                if mode=="scope":assert row["turns"][1]["event"]=="편집거절"
                else:
                    code=8 if arm=="focus" else dict(wrong=2,prior=1,direct=0,foreign=8)[mode]
                    assert t.prev.checked(row)[0]["code"]==code
                data.append(dict(archive=i+1,arm=arm,mode=mode,status=row["status"]))
        assert t.prev.literal.files(src)==p["files"]
    return data

def probes():
    q="추가 비용 중 900원짜리 한 항목만 950원으로 올려 줘."
    cases=[(q,900,950,0),(q,899,950,1),(q,900,949,2),(q,899,949,3),(q,980,950,5),
           (q.replace("올려","낮춰"),900,950,4),
           ("비용에서 950원짜리 항목을 0원으로 낮춰 줘.",950,0,0),
           ("🌱 배송비 중 9,800 원짜리 항목 하나만 10,200원으로 조정해 주세요.",9800,10200,0)]
    n=10**64
    cases.append((f"요금 중 {n}원짜리 항목을 {n+7}원으로 올려 줘.",n,n+7,0))
    for tail in ["상품의 배송비를","한 항목만 보고 배송비는","제품 한 개의 비용을","부품의 단가를",
                 "한 항목의 수당을","비용 중 한 항목만","항목과 다른 항목을","한 항목만. 다음 값을",
                 "한 항목만 말고","한 항목만 승인하면","한 항목만 또는","상품 중 한 항목만"]:
        cases.append((q.replace("한 항목만",tail),900,950,8))
    for a,b in [("비용 중","제품 중"),("비용 중","배송비와"),("비용 중","비용 중."),
              ("900원짜리","900원짜리,"),("900원짜리","900원짜리. 다른"),("900원짜리","9,00원짜리"),
              ("900원짜리","-900원짜리"),("900원짜리","00900원짜리"),("900원짜리","９００원짜리"),
              ("올려 줘.","올려 주지 마."),("올려 줘.","올려 줘. 취소"),("올려 줘.","올려 줘?"),
              ("950원으로","950원 또는 990원으로"),("추가","승인하면 추가"),("추가","아직 보류. 추가"),
              ("추가","나중에 추가"),("추가","100원짜리 상품의 추가"),("추가","가"*1500)]:
        cases.append((q.replace(a,b),900,950,8))
    for prior in ("구백원짜리","원짜리","９００원짜리 상품의","구백원짜리 상품의 900원에서","한글원짜리 상품의 900원짜리"):
        cases.append((q.replace("900원짜리",prior),900,950,8))
    for text,prior,target,expected in cases:
        first=query(text,prior,target)
        assert first["code"]==expected,(text[:120],expected,first)
        assert first==query(text,prior,target,tool=OLD)
        if expected!=8:
            assert query(text,prior,target,"focus")["code"]==8
            assert first["quotes"]["goal"]["value"]==950 or first["quotes"]["goal"]["value"]==target
    return len(cases)

def check():
    manifest=build()
    count=0
    for item in t.read(t.prev.last.OUT/"regression.json")["archived"]:
        c=t.read(t.prev.last.last.SUITE)["cases"][item["case"]-1]
        p=t.read(t.prev.last.last.PROJECTS)["projects"][(item["case"]-1)%16]
        assert query(c["steps"][0]["request"],p["old"],c["new"])==item["result"]
        count+=1
    with TemporaryDirectory(dir=t.ROOT/"tmp",prefix="항목보호 ") as d,t.on_host():
        edits=exercise(Path(d))
    return dict(previous=count,edits=edits,modelCalls=0,developmentOnly=True,probes=probes(),slices=slices(),search=search(),
                revision=manifest["revision"])

if __name__=="__main__":
    if not __debug__:raise ValueError("Assertions required")
    path=t.OUT/"regression.json"
    data=check()
    if "--record" in sys.argv and not path.exists():t.seal(path,data)
    if path.exists():assert data==t.read(path)
    print("PASS",data["previous"],len(data["edits"]),data["probes"],data["slices"])
