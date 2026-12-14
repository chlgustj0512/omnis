"""Pre-freeze tests only. No held-out prompts or model responses."""
from trial_rebind import *
from check_measured import BOOK,REQUEST
from check_segments import DEMO
import shutil

def controls():
    with tempfile.TemporaryDirectory(dir=ROOT/"tmp")as d:
        w=Path(d)
        project=w/"연습"
        shutil.copytree(BOOK,project)
        src,lock,libs,policy=ui.project(project)
        p=libs[0].with_suffix(".units")
        raw=p.read_text("utf8").splitlines()
        # Permuted, BOM-prefixed, CRLF and an author's annotation.
        text="\r\n".join([raw[0],raw[1],"# 작성자 메모",*raw[:1:-1]])
        p.write_bytes(b"\xef\xbb\xbf"+text.encode())
        data=read(policy)
        data["packages"][read(libs[0])["packageId"]]["table"]=digest(p)
        policy.write_bytes(encode(data))
        snap=files(project)
        first=ui.run(project,REQUEST);assert first["status"]=="review",first
        key=first["copyKey"]
        copy=w/"결과"
        assert ui.run(project,REQUEST,"0"*64,copy)["reason"]=="E_PRIOR"
        assert ui.run(project,REQUEST+" ",key,copy)["reason"]=="E_PRIOR"
        assert not copy.exists()
        assert ui.run(project,REQUEST,key,project)["reason"]=="E_DESTINATION"
        assert ui.run(project,REQUEST.replace("정규반","체험반"))["reason"]=="E_PROTECTED"
        actor=ui.Project(src,lock,libs,policy)
        ui.review(actor,REQUEST)
        def reject(f,code):
            try:f()
            except ValueError as err:assert str(err)==code,(err,code)
            else:raise AssertionError(code)
            assert not copy.exists()
        for file in (src,lock,*libs,policy,*(q.with_suffix(".units")for q in libs)):
            initial=file.read_bytes()
            file.write_bytes(initial+b" ")
            reject(lambda:ui.publish(actor,key,copy),"E_SNAPSHOT")
            file.write_bytes(initial)
        real=ui.validate_copy
        def fault(a,folder,work):
            result=real(a,folder,work)
            policy.write_bytes(policy.read_bytes()+b" ")
            return result
        with patch.object(ui,"validate_copy",fault):
            reject(lambda:ui.publish(actor,key,copy),"E_SNAPSHOT")
        policy.write_bytes(encode(data))
        assert files(project)==snap
        with patch.object(ui,"contract",side_effect=ValueError("E_TABLE")):
            reject(lambda:ui.publish(actor,key,copy),"E_TABLE")
        assert not list(w.glob(".omnis-*"))
        receipt=ui.run(project,REQUEST,key,copy)
        assert receipt["status"]=="saved"and receipt["checkedUnits"]==10 and receipt["checkedProbes"]==20,receipt
        assert (copy/(receipt["package"]+".units")).read_bytes().startswith(b"\xef\xbb\xbf")
        assert "# 작성자 메모"in (copy/(receipt["package"]+".units")).read_text("utf8")
        assert files(project)==snap and files(copy)==receipt["files"]
        assert ui.run(project,REQUEST,key,copy)["reason"]=="E_DESTINATION"
        assert ui.run(copy,REQUEST)["status"]!="review"
        again=REQUEST.replace("14원으로","16원으로").replace("9원을","14원을")
        second=ui.run(copy,again)
        assert second["status"]=="review"and second["copyKey"]!=key
        assert ui.run(copy,again,key,w/"세번째")["reason"]=="E_PRIOR"
        done=ui.run(copy,again,second["copyKey"],w/"세번째")
        assert done["status"]=="saved"and done["before"]==receipt["after"]
        assert files(copy)==receipt["files"]and files(project)==snap
        assert json.loads(call("run",w/"세번째/program.obc","앱::비교","--arg","8"))==[88,81]
        target=receipt["change"]
        oldpkg=read(libs[0]);newpkg=read(copy/(receipt["package"]+".ons"))
        for kind in ("another","ref","extension","child","id"):
            wrong=deepcopy(newpkg)
            n,=[v for v in wrong["nodes"]if v["id"]==target["statement"]["id"]]
            if kind=="another":n["attributes"]["value"][3][2][1]="30"
            if kind=="ref":n["attributes"]["value"][3][3][1]=wrong["roots"][0]
            if kind=="extension":wrong["extensions"]["tag"]="changed"
            if kind=="child":wrong["nodes"][0]["children"][0]["positionKey"]="2"
            if kind=="id":wrong["nodes"][0]["id"]=wrong["nodes"][1]["id"]
            try:ui.only_change(oldpkg,wrong,target)
            except ValueError as e:assert str(e)=="E_SCOPE"
            else:raise AssertionError(kind)
        def simulate(case,ask,side,allow,new,reply,arm,seq,group="open"):
            folder=w/seq
            folder.mkdir();p=w/(seq+"-project")
            build(p,case)
            c=dict(case,request=ask,side=side,allow=allow,new=new,group=group,files=files(p))
            def respond(messages,schema,i):
                return dict(answer=wire({"tool":reply[i]}),input=2,output=3,ms=0,requestBytes=5)
            return episode(p,folder,c,arm,"script",respond)
        ledger=dict(DEMO,shape="ledger",state="bound",values=[[9,9,4]for _ in (0,1)],quantity="명",amount="원",
                    terms=data["terms"],protect=[])
        question="정규반 등록비 9원을 14원으로 올려 줘."
        for arm,replies in [("early",[]),("late",["source","fixed"])]:
            row=simulate(ledger,question,0,[1],14,replies,arm,arm)
            assert row["check"]["complete"] and len(row["turns"])==len(replies)
        blocked=simulate(ledger,question,0,[1],14,["unit"],"late","wrong")
        assert blocked["status"]=="ask"and not blocked["check"]["saved"]
        # Wrong function, same total. Deliberately set the oracle to the opposite side.
        wrong=simulate(ledger,question,1,[1],14,[],"early","other")["check"]
        assert wrong["totalOK"]and not wrong["scopeOK"]and not wrong["complete"]
        both=dict(ledger,shape="two",values=[[7,9,9]for _ in range(2)])
        either=simulate(both,question.replace("등록비","등록비 둘 중 하나"),0,[1,2],14,[],"early","either")
        assert either["check"]["complete"],either
        plain=simulate(dict(ledger,state="plain"),question,0,[1],14,["fixed"],"early","plain")
        assert plain["check"]["complete"]
        for why in ("missing","stale"):
            invalid=simulate(dict(ledger,state=why),question,0,[1],14,[],"early",why)
            assert invalid["status"]=="unsupported"and not invalid["check"]["saved"]
        negative=simulate(dict(ledger,shape="square"),question,0,[1],14,[],"early","square")
        assert negative["status"]=="unsupported"
        assert all(x is None for x in summary([blocked])["perSuccess"].values())
        return dict(copy=receipt["copyKey"],first=receipt["after"],second=done["after"],edited=done["checkedUnits"],
                    probes=receipt["checkedProbes"],staleInputs=7,interrupted=2,wrongGraphs=5,wrongScope=wrong["diff"],
                    equivalent=either["check"]["diff"],zeroCostUndefined=True,models=0)
if __name__=="__main__":
    if not __debug__:raise SystemExit("no -O")
    print(controls())
