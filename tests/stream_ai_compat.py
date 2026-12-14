"""Recount stored AI edit attempts. No model calls or new evaluation subjects."""
import count_diagnostics as audit
from text16_vectors import ROOT,PARENT,digest,read,save
from stream_edit import OUT,EXE

def check():
    past=audit.report()
    assert past==read(PARENT/"scores.json")
    cost=audit.cost
    image=ROOT/"output/draft-0.23"/cost.IMAGE.name
    csv=PARENT/"시도기록.csv"
    labels={}
    for g,label in cost.NAMES.items():
        labels[g]={}
        for arm,title in cost.ARMS.items():
            row=cost.query(EXE,image,csv,label,title,past["plans"][g])
            assert row==past["native"][g][arm]
            summary=past["groups"][g]["arms"][arm]
            cost.reconcile(row,summary)
            assert (summary["done"]==0)==(summary["perSuccess"] is None)
            labels[g][arm]={k:summary[k] for k in
                ("count","done","wrong","questions","totals","failed","perSuccess","allRepeatsCorrect")}
    assert set(labels)=={"open","located","ask"}
    return dict(trial=143,originalScores=digest(PARENT/"scores.json"),recountHost=digest(EXE),
                originalHost=digest(PARENT/"omnis.exe"),receipts=past["receipts"],
                sessions=len(past["sessions"]),currency=past["currency"],modelCallsAdded=0,
                taskGroups=labels,main="open",askMeans="question without saving, not validated wording")
if __name__=="__main__":
    if not __debug__:raise ValueError("Assertions required")
    data=check()
    save(OUT/"recount.json",data)
    print("PASS",data["sessions"],data["receipts"],data["modelCallsAdded"])
