"""Development data only, before preparing the blind tasks."""
import trial_spaced as t
import spacing_approval as dev

def check():
    cfg=t.protocol()
    prior=t.read(t.last.LOCK)
    for k in ("prompt","options","split","schema","turns","edits","seeds","hash"):
        assert cfg[k]==prior[k]
    assert t.language is dev.prior.last.prior.before
    assert dev.check()==t.read(t.last.OUT/"spacing.json")
    assert cfg["question"] is None and t.guard.question("변경해 줘.") is None
    for q in ["밤 배송을 올려 줘.","밤 배송소를 올려 줘.","밤 배송. 낮 배송."]:
        roles=["앱::밤배송","앱::낮배송"]
        assert t.recovery.resolve(q,roles,[])==dev.reader.SpacedRoles(t.language.revised).resolve(q,roles,[])
    print("PASS protocol and archived development cases")

if __name__=="__main__":
    if not __debug__: raise ValueError("Assertions required")
    check()
