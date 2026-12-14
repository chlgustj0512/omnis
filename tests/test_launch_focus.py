"""Paired comparison when the editor already has an exact selection and new quantity."""
import demand_release as rel
rel.setup()
from test_launch_location import (SPECS,TOOL,ROOT,OUT,prepare,locate,Counts,sha,wire,tools,digest,
                                  json,tempfile,Path,replace,refuse,patch,launch_edit,Facts)
from test_build_routes import read,save
from launch_focus import Selection,focus
from review_task_audit import uid

def compare(w):
    count=Counts();blocked={};cases={}
    def no(name,fn,*args,**opts):
        refuse(fn,*args,**opts)
        blocked[name]=blocked.get(name,0)+1
    suite=read("locations")
    for n,tag,order,pat,word,facts in SPECS:
        fixture=OUT/"siblings"/(tag+".ons")
        path=w/fixture.name;orig=fixture.read_bytes();path.write_bytes(orig)
        log=fixture.with_suffix(".jsonl").read_bytes()
        case=suite["cases"][str(n)]
        data=case["edits"]
        opening=data["1"]["traces"]["compact"][0]
        opts=opening["open"];base=opts["revision"]
        entries=cases[str(n)]={}
        panel=locate(prepare(TOOL,path,log,**opts),facts,"일부")
        assert panel.display(compact=True)==data["1"]["traces"]["compact"][1]
        for index,expected in data.items():
            source=expected["traces"]["compact"]
            reference=source[3]["preview"]
            selected=Selection(base,uid("3-"+reference["path"].split("-")[1]+"-1",tag),reference["path"])
            with patch.object(type(panel),"display",side_effect=AssertionError("list requested")):
                choice=focus(panel,selected)
                preview=choice.preview()
            assert preview=={**{k:v for k,v in reference.items() if k!="index"},"key":choice.key}
            ack={**source[4]["approve"],"key":choice.key}
            j=str(int(index)%len(data)+1)
            other=data[j]["traces"]["compact"][3]["preview"]
            sibling=Selection(base,other["statement"],other["path"])
            twin=focus(panel,sibling);assert twin.key!=choice.key
            wrong={**ack,"path":other["path"]}
            with patch.object(launch_edit,"run",side_effect=AssertionError("invalid selection launched a command")):
                for k,v in (("revision","0"*64),("statement",other["statement"]),("path",other["path"]),
                            ("statement",True),("path",None),("path",reference["path"]+" ")):
                    no("click",focus,panel,replace(selected,**{k:v}))
                no("outside",focus,locate(panel.request,Facts(read=99)),selected)
                no("preview",replace(choice,card=twin.card).confirm,**ack)
                no("wrongSelection",replace(choice,selection=sibling).confirm,**ack)
                no("siblingKey",choice.confirm,**{**ack,"key":twin.key})
                no("differentScope",choice.confirm,**{**ack,"scope":"특정 회차"})
                no("panelKey",choice.confirm,**{**ack,"key":panel.key})
                no("wrongPath",choice.confirm,**wrong)
                for k,v in (("read",True),("issued",0),("old",4),("new",5)):
                    no("quantity",choice.confirm,**{**ack,k:v})
                no("filter",replace(choice,panel=locate(panel.request)).confirm,**ack)
                no("quantity",replace(choice,panel=locate(replace(panel.request,new=5),facts,"일부")).confirm,**ack)
                path.write_bytes(orig+b" ")
                no("stale",choice.confirm,**ack);no("staleClick",focus,panel,selected)
                path.write_bytes(orig)
            with patch.object(launch_edit,"run",wraps=launch_edit.run) as calls:
                result=choice.confirm(**ack)
                assert [call.args[1] for call in calls.call_args_list]==["replace-task-int","build"]
            assert sha(result)==expected["candidate"] and path.read_bytes()==orig
            # Both arms get the SAME click. No hidden metadata discount.
            start={**opening,"selection":selected.__dict__}
            traces={k:[start]+v[1:] for k,v in expected["traces"].items() if k.startswith("compact")}
            head=[start,dict(preview=preview)]
            tail=[dict(approve=ack),dict(candidate=sha(result),build="checked")]
            traces["direct"]=head+tail
            traces["directRetry"]=head+[dict(approve=wrong),dict(hold="확인 위치 불일치")]+tail
            entries[index]=dict(traces=traces,tokens={k:count(wire(r)) for k,r in traces.items()})
    rows=[v for group in cases.values() for v in group.values()]
    assert len(rows)==7
    avg={m:{k:round(sum(x["tokens"][m][k] for x in rows)/len(rows),2) for k in values}
         for m,values in rows[0]["tokens"].items()}
    return dict(toolSha256=tools(),cases=cases,blocked=blocked,perSuccess=avg,modelCalls=0)

if __name__=="__main__":
    with tempfile.TemporaryDirectory(dir=ROOT/"tmp") as folder:
        report=compare(Path(folder))
        save("focus",report);print(sum(report["blocked"].values()),report["perSuccess"])
