"""Replay the released preview against each hybrid conversation, without saving."""
from trial_segments import *
from check_segments import UNFAMILIAR
with patch.object(sys,"dont_write_bytecode",True),patch.object(sys,"path",[str(OUT),*sys.path]):
    import omnis_intervals as public

def replay():
    assert public.editor.HERE==OUT
    cfg,cases=inspect_suite()
    retained=vetoed=0;changed=[]
    records=[json.loads(s)for s in LOG.read_bytes().splitlines()]
    for row in records:
        if row["arm"]!="hybrid":continue
        i=row["index"];folder=BASE/str(i);source,lock,*libs=paths(folder)
        actor=public.Review(source,lock,libs)
        def supply(messages,schema,j):
            t=row["turns"][j]
            assert key(wire(messages))==t["prompt"]and t["schema"]==schema
            return t["reply"]
        run=actor.run(cases[i]["request"],supply)
        assert files(folder)==cases[i]["files"]and all(k["command"]!="save-literals"for k in run["commands"])
        if row["status"]!="saved":
            assert run["result"]==row["result"]
        elif run["status"]=="ask":
            assert run["result"]["reason"]=="E_QUANTITY"
            assert not any(v["command"]=="preview-literals"for v in run["commands"])
            assert not row["check"]["complete"]
            changed.append(dict(index=i,model=row["model"],was=row["check"]["diff"],now=run["result"]))
            vetoed+=1
        else:
            assert row["check"]["complete"]
            assert run["status"]=="review"and run["result"]["ticket"]==row["result"]["ticket"]
            assert run["result"]["probes"]==row["probes"]
            assert run["result"]["differences"]
            for change in run["result"]["differences"]:
                assert change["after"]-change["before"]==change["difference"]!=0
            retained+=1
    assert retained==19 and vetoed==1
    args=paths(OUT/"수강료")
    for q,bad in ((UNFAMILIAR,"unit"),("정규반 5명 이상 12명 미만에서 학생 수에 곱하는 액수를 9원에서 14원으로 올려 줘.","fixed"),
                  ("정규반 5명 이상 12명 미만에서 총액에서 한 번 빼 주는 금액을 9원에서 14원으로 올려 줘.","fixed")):
        a=public.Review(*args[:2],args[2:])
        result=a.run(q,lambda *args:dict(answer=wire(dict(tool=bad))))
        assert result["status"]=="ask"and result["result"]["reason"]=="E_QUANTITY",result
    return dict(rows=len(records)//2,retained=retained,changed=changed,additional=3,log=digest(LOG))
if __name__=="__main__":
    if not __debug__:raise SystemExit("no -O")
    v=replay()
    if "--record"in sys.argv:save("guard",v)
    assert get("guard")==v
    print("PASS",v)
