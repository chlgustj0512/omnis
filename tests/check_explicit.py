"""Exercise the explicit change/keep interface with real same-name settings."""
from pathlib import Path
from tempfile import TemporaryDirectory
import json
import sys

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/"src/tools"))
from explicit_review import from_session, open_demo, Reject
from check_relations import invoke, digest


def check(exe):
    if not __debug__: raise ValueError("Assertions required")
    with TemporaryDirectory(prefix="변경과 유지 ") as work:
        home=Path(work)
        base=open_demo(exe,home,home)
        package=base.engine.path
        before=digest(package)
        def start(condition=True):
            e=from_session(base,home,by_condition=condition)
            listing=e.act(dict(tool="list"))
            return e,{row[1]:row[0] for row in listing["위치"] if row[-1]}
        def goal(entry,value,mode):
            return dict(entry=entry,op=">",bound="0",value=value,mode=mode)
        def seek(*goals): return dict(tool="seek",goals=list(goals))
        def commit(offer):
            choice,=offer["후보"]
            return dict(tool="apply",candidate=choice["candidate"])
        keep=goal("실내요금","0","keep")
        change=goal("테라스요금","6","change")
        mixed=seek(change,keep)
        # A value-only goal cannot express that a surprising original is an error.
        base.act(dict(tool="list"))
        old=base.act(seek(dict(entry="실내요금",op=">",bound="0",value="8")))
        assert old["바뀐예시"]==[[3,"8"],[5,"8"]] and not base.destination.exists()
        failures=[]
        def refused(e,cmd,code,subject=None):
            try: e.act(cmd)
            except Reject as err:
                assert str(err).split(" · ")[0]==code,(err,code)
                if subject: assert subject in str(err),str(err)
            else: raise AssertionError(cmd)
            assert not e._choices and not e.destination.exists()
            failures.append(code)

        e,_=start()
        assert e.act(seek(change))["바뀐예시"]==[[4,"6"],[6,"6"]]
        e,_=start()
        refused(e,seek(change,dict(keep,value="8")),"E_KEEP_BEFORE","실내요금(1)")
        assert not e._protected and e._target is None
        assert e.act(mixed)["유지예시"]==[3,5]
        e,_=start()
        refused(e,seek(change,dict(change,value="0",mode="keep")),"E_KEEP_CONFLICT","테라스요금(1)")
        for cmd,code in [(seek(keep),"E_KEEP_ONLY"),(seek(dict(change,value="0")),"E_UNCHANGED"),
                         (seek(dict(change,mode="guess")),"E_TOOL")]:
            e,_=start()
            refused(e,cmd,code)
        e,sites=start()
        e.act(mixed)
        wrong=dict(tool="edit",changes=[dict(site=sites["실내::일행요금"],old="0",new="6")])
        refused(e,wrong,"E_KEEP_CONFLICT","실내요금(1)")
        e,_=start()
        e.act(seek(change))
        refused(e,wrong,"E_GOAL_MISMATCH")
        e,_=start()
        refused(e,seek(change,dict(keep,value="4")),"E_KEEP_BEFORE")
        refused(e,wrong,"E_TOOL")
        e,_=start()
        cmd=commit(e.act(mixed))
        e._choices[cmd["candidate"]][0]["report"]["results"][2]["afterState"]="tampered"
        refused(e,cmd,"E_KEEP_CONFLICT","실내요금(1)")
        e,_=start()
        cmd=commit(e.act(mixed))
        original=package.read_bytes()
        new=home/"다른판본.ons"
        invoke(exe,"pack",new,ROOT/"examples/review/자리요금.omni")
        try:
            package.write_bytes(new.read_bytes())
            refused(e,cmd,"E_REVISION")
        finally:
            package.write_bytes(original)
        e,_=start()
        q="실내와 테라스 중 어느 쪽인가요?"
        assert e.act(dict(tool="ask",question=q))==dict(question=q) and not e.destination.exists()
        e,_=start(False)
        offer=e.act(seek(dict(mode="keep",cases=[1,3,5],value="0"),
                         dict(mode="change",cases=[4,6],value="6")))
        assert offer["유지예시"]==[1,3,5]
        e,_=start()
        receipt=e.act(commit(e.act(mixed)))
        assert digest(package)==before and digest(e.destination)==receipt["proof"]
        assert json.loads(e.destination.read_bytes())["revision"]==receipt["revision"]
        image=home/"검증.obc"
        invoke(exe,"build",e.destination,image)
        for n in [-3,0,1,2,8,19]:
            for name in ("실내요금","테라스요금"):
                want="6" if n>0 and name=="테라스요금" else "0"
                assert invoke(exe,"run",package,name,"--arg",n)=="0"
                assert invoke(exe,"run",e.destination,name,"--arg",n)==invoke(exe,"run",image,name,"--arg",n)==want
        return dict(refused=failures,behaviorChecks=12,hiddenChecks=6,originalPreserved=True)


if __name__=="__main__":
    print(check(Path(sys.argv[1]).resolve(strict=True)))
