"""Independent binary and four-state gate tables, without historical build tools."""
from itertools import product

DOMAIN = "01xz"
TRUTH = (
    ("0000","01xx","0xxx","0xxx"),
    ("01xx","1111","x1xx","x1xx"),
    ("01xx","10xx","xxxx","xxxx"),
)


def gate(op,a,b):
    return TRUTH[op][DOMAIN.index(a)][DOMAIN.index(b)]


def choose(s,a,b):
    if s=="0":
        return b
    if s=="1" or a==b:
        return a
    return "x"


def operations(a,b):
    return [("0","0"),("0","1"),("0",b),("1","1"),("1",b),(a,a),(a,b),("1",gate(2,"1",b))]


def recipe(row,a,b,c):
    slots=["0","1",a,b,c]
    assert len(row)%4==0
    for j in range(0,len(row),4):
        op,i,k,m=row[j:j+4]
        assert 0<=op<=4 and all(0<=v<len(slots) for v in (i,k,m))
        if op==4:
            assert j+4 == len(row)
            return slots[i],slots[k]
        slots.append(choose(slots[i],slots[k],slots[m]) if op==3 else gate(op,slots[i],slots[k]))
    raise AssertionError("unterminated recipe")


def table(words):
    assert len(words)==13
    counts=[0,0,0]
    for offset,domain in [(0,"01"),(4,DOMAIN)]:
        for a,b in product(domain,repeat=2):
            for op in range(3):
                assert len(words[offset+op])==8
                for i,(x,y) in enumerate(operations(a,b)):
                    if i==7 and op!=2:
                        # Only XOR with one receives the extra fact that its other operand is inverted.
                        y=b
                    answer=gate(op,x,y)
                    assert answer == gate(op,y,x)
                    code=words[offset+op][i]
                    assert 0<=code<=5 and (code!=4 or (i==7 and op==2))
                    assert ("0","1",x,y,b,answer)[code]==answer, (offset,op,i,a,b)
                    counts[0]+=1
        for s,a,b in product(domain,repeat=3):
            for same in (0,1):
                if same and a!=b:
                    continue
                assert len(words[offset+3])==6
                mode=words[offset+3][2*min(2,DOMAIN.index(s))+same]
                assert mode in (0,1,2,3)
                value=(a,b,recipe(words[8],s,a,b)[0],choose(s,a,b))[mode]
                assert value==choose(s,a,b), (s,a,b,mode)
                counts[1]+=1
        if offset==0:
            for a,b,c in product("01",repeat=3):
                for is_sub in (0,1):
                    total=int(a)+(1-int(b) if is_sub else int(b))+int(c)
                    assert recipe(words[9+is_sub],a,b,c)==(str(total%2),str(total//2))
                    counts[2]+=1
                for signed in (0,1):
                    assert recipe(words[11+signed],a,b,c)[0]==(c if a==b else a if signed else b)
                    counts[2]+=1
    return dict(gateChecks=counts[0],selectorChecks=counts[1],bitChecks=counts[2])
