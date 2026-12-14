"""Same trusted UI selection and approval in both arms. No model or guest in the client."""
import rem_release as rel
rel.setup()
from test_build_routes import ROOT,TOOL,FRESH,STRESS,tools,wire,Counts,ok,packed,save,sha,digest,json,tempfile,Path
from test_launch_edit import open_case,uid,refuse
from test_task_pc_edit import two_calls
from launch_slot import Selection,select,SCOPE
from unittest.mock import patch
from dataclasses import replace
import launch_edit

def source(n,m,op,slot=0,amount=7):
    prefix=two_calls().split("2-2 return")[0]
    expr=[]
    for j in range(1,m+1):
        a=amount if j==slot else 3
        args=f"b:3,a:{a}" if j%2 else f"a:{a},b:3"
        expr.append(f"propagate({op}(wrap({args})))")
    return prefix+"2-2 return ok(["+",".join(expr)+"])\n"+"".join(
        f"{k} 함수 예비{k}\n{k}-1 출력 정수\n{k}-2 반환 {k}\n" for k in range(3,n+1))

def trial(w):
    count=Counts();items={};blocked={}
    def no(k,f,*a,**kw):
        refuse(f,*a,**kw)
        blocked[k]=blocked.get(k,0)+1
    for n,m,op in [(3,2,"task.start"),(24,3,"task.scope"),(97,4,"작업.시작")]:
        tag=f"list{n}"
        root=w/tag
        p,flow,log,events,pins=open_case(root,tag,source(n,m,op))
        original=p.read_bytes();rev=pins.pop("revision")
        params={**pins,"target":"wrap","formal":"a","new":7}
        statement=uid("2-2",tag)
        path=flow["sites"][0]["start"]["path"]
        assert all(x["start"]["id"]==statement and x["start"]["path"]==path for x in flow["sites"])
        def get(a,**opts):return select(TOOL,p,log,selection=a,**{**params,**opts})
        previous=rel.previous(root)
        for k in range(1,m+1):
            a=Selection(rev,statement,path,k)
            view=get(a)
            with patch.object(type(view),"menu",side_effect=AssertionError("unnecessary list")):
                preview=view.preview()
            approval={k:v for k,v in preview.items() if k not in ("statement","operation","target","formal")}
            row=view.rows[k-1];neighbor=k%m+1
            other=view.rows[neighbor-1]
            assert (row.pc,row.statement)==(flow["sites"][k-1]["start"]["pc"],statement)
            wrong={**approval,"slot":neighbor}
            with patch.object(launch_edit,"run",side_effect=AssertionError("bad approval issued command")):
                no("list",view.pick,key=view.key,slot=neighbor)
                for key,value in [("slot",neighbor),("command",other.pc),("slot",True),("scope","문장 전체"),
                                  ("issued",True),("read",False),("new",8),("old",4),("key","0"*64),
                                  ("path","2-3"),("scope","특정 회차")]:
                    no("approval",view.confirm,**{**approval,key:value})
                no("card",replace(view,selection=replace(a,slot=neighbor)).confirm,**approval)
                no("reorder",replace(view,rows=view.rows[::-1]).confirm,**approval)
                p.write_bytes(original+b" ")
                no("stale",view.confirm,**approval);no("stalePreview",view.preview)
                p.write_bytes(original)
            twin=get(replace(a,slot=neighbor))
            no("sibling",view.confirm,**{**approval,"key":twin.key})
            # Deliberately route to another otherwise valid PC. The independent
            # full-tree check must reject the candidate before returning it.
            run=launch_edit.run
            def corrupt(tool,cmd,*args):
                args=list(args)
                if cmd=="replace-task-int":args[4]=other.pc
                return run(tool,cmd,*args)
            with patch.object(launch_edit,"run",side_effect=corrupt):
                no("wrongToolResult",view.confirm,**approval)
            with patch.object(launch_edit,"run",wraps=run) as calls:
                result=view.confirm(**approval)
                assert [x.args[1] for x in calls.call_args_list]==["replace-task-int","build"]
            pick=dict(key=view.key,slot=k)
            assert view.pick(**pick)==preview and view.confirm(**approval)==result
            d=root/str(k);d.mkdir()
            ref=packed(d,tag,source(n,m,op,k))
            assert ref.read_bytes()==result and p.read_bytes()==original
            for i,exe in enumerate((previous,FRESH,STRESS)):
                dest=d/f"other{i}.ons"
                ok(exe,"replace-task-int",p,rev,dest,statement,str(row.pc),view.target,view.formal,"3","7")
                assert dest.read_bytes()==result
            # Same policy, opening, preview, independently simulated approval
            # and result. Only the explicit redisplay of available calls varies.
            start=dict(open={**params,"selection":a.__dict__,"scope":SCOPE})
            done=[dict(approve=approval),dict(candidate=sha(result),build="checked")]
            retry=[dict(approve=wrong),dict(hold="호출 위치 불일치")]+done
            traces={}
            for mode,extra in (("menu",[view.menu(),dict(pick=pick)]),("direct",[])):
                head=[start,*extra,dict(preview=preview)]
                traces[mode]=head+done
                traces[mode+"Retry"]=head+retry
            items[f"{n}-{k}"]=dict(functions=n,slots=m,source=len(original),traces=traces,
                                    tokens={mode:count(wire(v)) for mode,v in traces.items()})
        for name,x in [("slot",None),("slot",True),("slot",0),("slot",m+1),("slot","1"),
                       ("path","2-3"),("revision","0"*64),("statement",uid("1-4",tag))]:
            no("selection",get,replace(a,**{name:x}))
        for name,x in (("image","0"*64),("stamp","1"*64),("old",4),("formal","c"),("target","main"),("new",True)):
            no("pin",get,a,**{name:x})
        no("truncated",select,TOOL,p,log[:-10],selection=a,**params)
        # A full expression cannot be selected by its first numeral. Also
        # refuse to skip it when a different slot is selected.
        b,_,raw,_,info=open_case(root/"nested",tag,source(n,m,op,1,"3+0"))
        for index in (1,2):
            no("computed",select,TOOL,b,raw,selection=Selection(info["revision"],statement,path,index),
               **{**params,"stamp":info["stamp"],"image":info["image"]})
    assert len(items)==9
    means={mode:{enc:round(sum(x["tokens"][mode][enc] for x in items.values())/len(items),2)
             for enc in row} for mode,row in items["3-1"]["tokens"].items()}
    return dict(toolSha256=tools(),prior=digest(rel.PRIOR),cases=items,blocked=blocked,
                perSuccess=means,modelCalls=0)
if __name__=="__main__":
    with tempfile.TemporaryDirectory(dir=ROOT/"tmp") as folder:
        data=trial(Path(folder));save("slots",data)
        print("PASS",len(data["cases"]),sum(data["blocked"].values()),data["perSuccess"])
