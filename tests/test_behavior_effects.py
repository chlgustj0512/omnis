"""Check the Omnis relation engine independently over boundaries, signs and exact integers."""
from trial_behavior import *
from itertools import product

def verify():
    actor=app.Review(*paths(BASE/"0")[:2],paths(BASE/"0")[2:])
    count=0
    for shape in ([8,3,3,2,4],[0,-4,-4,5,-2],[-9,10**36,5,-9,10**43],[3,2,0,1,3],[3,2,0,2,0]):
        t=shape[0]
        for mode in ("단가","기본료","할인","기준","기타"):
            for band in (["전체"]if mode=="기준"else ["이상","미만"]):
                for shift in (-2,0,1):
                    oldval=t if mode=="기준"else shape[1]
                    new=oldval+shift
                    options=[shape,shape[:4],shape+[1]]
                    for j,inc in product(range(5),(-shift,shift)):
                        option=list(shape);option[j]+=inc;options.append(option)
                    def calculate(row,x):
                        return x*row[1]+row[2]if x>=row[0]else x*row[3]+row[4]
                    expectation=[]
                    if shift and mode!="기타":
                        inputs=range(t-5,t+6)
                        def desired(x):
                            if mode=="기준":return calculate([new,*shape[1:]],x)
                            delta=(x if mode=="단가"else -1 if mode=="할인"else 1)*shift
                            return calculate(shape,x)+(delta if (x>=t)==(band=="이상")else 0)
                        changed=any(desired(x)!=calculate(shape,x)for x in inputs)
                        for j,option in enumerate(options,1):
                            if len(option)==5 and changed and option[0]==(new if mode=="기준"else t)and all(
                                calculate(option,x)==desired(x)for x in inputs):
                                expectation.append(j)
                    result=actor.native("run",OUT/"behavior.obc","변화::일치",
                        *(s for v in [*shape,mode,band,oldval,new,options]for s in ("--arg",wire(v))))
                    assert result==expectation,(shape,mode,band,shift,result,expectation)
                    count+=1
    return dict(requests=count,candidates=count*len(options))
def test_exact():
    assert verify()==dict(requests=135,candidates=1755)
if __name__=="__main__":
    if not __debug__:raise SystemExit("no -O")
    print("PASS",verify())
