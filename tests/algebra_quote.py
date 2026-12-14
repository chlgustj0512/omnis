"""Independent post-trial scope check, restricted to the signed integer subtotal in this suite."""
from collections import defaultdict
from trial_quote import BASE, SUITE, PROJECTS, LOG, read, lines, score, digest

# Monomials are pairs of powers of x and y. Unsupported nodes fail closed.
ONE, X, Y, XY = (0,0), (1,0), (0,1), (1,1)


def combine(op,left,right):
    raw = defaultdict(int)
    if op == "*":
        for (i,j),a in left.items():
            for (k,l),b in right.items():
                raw[i+k,j+l] += a*b
    else:
        assert op in ("+","-")
        raw.update(left)
        for key,b in right.items():
            raw[key] += b if op == "+" else -b
    return {key:v for key,v in raw.items() if v}


def polynomial(expr,refs,literals,path="$",replace=None):
    kind = expr[0]
    if kind == "ref":
        return {refs[expr[1]]:1}
    if kind == "integer":
        literals.append((path,expr[1]))
        n = int(replace[1]) if replace and replace[0] == path else int(expr[1])
        return {ONE:n} if n else {}
    assert kind == "binary" and len(expr) == 4
    return combine(expr[1],polynomial(expr[2],refs,literals,path+".L",replace),
                   polynomial(expr[3],refs,literals,path+".R",replace))


def sites(i,side,project,job):
    directory = BASE/str(i)
    filename = directory/f"unit{side}.ons"
    library = read(filename)
    alias = project["names"][side]
    link, = [x for x in read(directory/"omnis.lock")["imports"] if x["alias"]==alias]
    assert all(library[key]==link[key] for key in ("packageId","revision"))
    nodes = {n["id"]:n for n in library["nodes"]}
    fn, = [n for n in nodes.values() if n["kind"]=="function" and n["attributes"]["name"]==project["func"]]
    children = [nodes[row["id"]] for row in fn["children"]]
    inputs = [n for n in children if n["kind"]=="input"]
    assert [n["attributes"]["name"] for n in inputs] == project["axes"]
    refs = {n["id"]:key for n,key in zip(inputs,(X,Y),strict=True)}
    stmt, = [n for n in children if n["kind"]=="const"]
    expr = stmt["attributes"]["value"]
    literals = []
    before = polynomial(expr,refs,literals)
    assert before == {key:job["old"] for key in (ONE,X,Y,XY)}
    desired = {(ONE,X,Y,XY)[job["index"]]:job["new"]-job["old"]}
    for pos,(path,old) in enumerate(literals,1):
        assert old==str(job["old"])
        after = polynomial(expr,refs,[],replace=(path,job["new"]))
        is_match = combine("-",after,before)==desired
        change = dict(alias=alias,function=project["func"],functionId=fn["id"],packageId=library["packageId"],
                      position=pos,literalPath=path,old=old,new=str(job["new"]))
        yield dict(side=side,site=change,match=is_match,revision=library["revision"],
                   statementId=stmt["id"],sha256=digest(filename))


def check():
    results, evaluated, wrong, alternatives, verified = [], 0, 0, 0, 0
    rows = lines(LOG)
    for i,(case,c) in enumerate(zip(read(SUITE)["cases"],read(PROJECTS)["projects"],strict=True)):
        if case["group"] == "ask":
            continue
        job, = case["steps"]
        expected = read(BASE/str(i)/f'unit{job["side"]}.ons')["packageId"]
        allowed, twins = [], []
        pool = [item for side in (0,1) for item in sites(i,side,c,job)]
        for item in pool:
            evaluated += 1
            target = item["side"]==job["side"]
            ok = target and item["match"]
            assert score.in_scope(c,job,item["site"],expected)==ok
            if ok:
                allowed.append(item)
            if not target and item["match"]:
                twins.append(item)
        assert len(twins)==len(allowed) and len(allowed) in (1,2)
        wrong += len(twins)
        alternatives += int(len(allowed)==2)
        for r in rows:
            if r["project"]!=i or not r["saved"]:
                continue
            actual, = r["review"]["plan"]["changes"]
            found, = [it for it in allowed if all(actual[k]==v for k,v in it["site"].items())]
            evidence = r["evidence"]["source"]
            assert evidence["fileSha256"]==found["sha256"] and evidence["revision"]==found["revision"]
            assert evidence["scope"]["id"]==actual["statement"]["id"]==found["statementId"]
            assert evidence["scope"]["parent"]["id"]==actual["functionId"]
            assert evidence["packageId"]==expected and evidence["results"][0]["text"]==actual["old"]
            assert r["diffs"]==[[job["side"],actual["position"]-1,job["new"]]]
            verified += 1
        results.append(dict(project=i,group=case["group"],valid=[a["site"]["position"] for a in allowed],
                            rejectedTwins=[a["site"]["position"] for a in twins]))
    return dict(tasks=results,sites=evaluated,rejectedTwins=wrong,twoValid=alternatives,savesChecked=verified)


if __name__=="__main__":
    if not __debug__:
        raise SystemExit("Assertions required")
    print(check())
