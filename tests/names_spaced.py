"""Unscored Korean boundary and contradiction tests. No model or filesystem edits."""
import sys
import trial_spaced as t

def check():
    tests=[]
    def example(names,text,expected=None):
        roles=["앱::"+s for s in names]
        got=t.recovery.resolve(text,roles,[])
        if expected is None:
            assert not got,(text,got)
        else:
            assert got and got[0]==roles[expected] and not got[1]
            assert all(text[start:end]==phrase for start,end,phrase in got[2])
        tests.append(dict(roles=names,request=text,chosen=got[0] if got else None))
    names=["밤배송","낮배송"]
    example(names,"밤 배송은 그대로 두고 낮 배송을 올려 줘.",1)
    example(names,"밤 배송을 올려 줘. 낮 배송은 건드리지 마.",0)
    for q in ["밤 배만 바꿔 줘.","밤 배송소를 올려 줘.","밤 배송이랑 낮 배송을 올려 줘.",
              "밤 배송을 지금 올려. 아니, 낮 배송을 올려.","밤 배송은 올려. 밤 배송은 건드리지 마.",
              "밤 배송 올리지 마.","밤 배송을 올려 줘. 올리지는 마.","밤 배송을 올리는 안은 보류야.",
              "밤 배송을 올려 줘. 아니 취소야.","지금 적용하지 마. 밤 배송을 올려 줘.",
              "밤 배송은 유지하지 말고 바꿔 줘.","밤 배송을 낮춰. 낮 배송은 올려.",
              "밤 배송을 바꿔 줘. 낮 배송은 건드리지 마. 아니, 그대로 둬."]:
        example(names,q)
    nested=["밤배송","밤배송소"]
    example(nested,"밤 배송 비용을 올려 줘.",0)
    example(nested,"밤 배송소 비용을 올려 줘.",1)
    # Both a label and a shorter label with a particle are plausible.
    example(["낮배","낮배는"],"낮 배는 비용을 올려 줘.")
    return dict(onlyRegression=True,modelCalls=0,saved=0,tests=tests)

if __name__=="__main__":
    if not __debug__: raise ValueError("Assertions required")
    result=check()
    dest=t.OUT/"names.json"
    if "--record" in sys.argv:t.seal(dest,result)
    assert t.read(dest)==result
    print(len(result["tests"]))
