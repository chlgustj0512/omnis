"""Resolve one locally captured write, with a separate reviewed-ID check."""
from unicodedata import normalize
from member_selection import query_members
from history_selection import snapshot_maps
from write_selection import _rows, WriteReview


def destinations(report, revision, into, snapshot):
    """Accept only one direct sibling constant per write. Never discard
    competing uses, e.g. a second reader, a condition or a loop."""
    items = _rows(report, revision, into)
    if report.get("analysis") != "possible":
        raise ValueError("사용 위치를 조회해 주세요.")
    binding = report["matches"][0].get("binding")
    nodes, parents = snapshot_maps(snapshot, revision)
    choices = {}
    for item, row in zip(items, report["matches"], strict=True):
        uses = row.get("uses")
        if (not binding or binding != row.get("binding") or row.get("onPath") is not True
                or item.in_loop or item.role != "set" or not isinstance(uses, list) or len(uses) != 1):
            raise ValueError("실행 경로와 사용 위치를 한 곳으로 좁힐 수 없습니다.")
        use = uses[0]
        if (use.get("kind") != "const" or use.get("direct") is not True
                or not use.get("statement") or use.get("statement") != use.get("destination")
                or use.get("indices") != [0] or type(use["indices"][0]) is not int
                or not use.get("path") or use["path"].rpartition("-")[0] != item.path.rpartition("-")[0]):
            raise ValueError("같은 범위에서 값을 그대로 받는 상수만 지원합니다.")
        name = use.get("into")
        if not name or name in choices:
            raise ValueError("받는 이름이 없거나 중복됩니다.")
        # A conditional overwrite may cause two sources to reach a common
        # sink even if the first write has just one possible reader.
        block = parents[item.identity]
        seq = [n["id"] for n in block["children"]]
        following = seq[seq.index(item.identity)+1:]
        if (use["destination"] not in following
                or any(nodes[k]["kind"] not in ("const", "var", "set")
                       or nodes[k]["attributes"].get("target") == binding
                       for k in following[:following.index(use["destination"])])
                or nodes[use["destination"]]["attributes"].get("value") != ["ref",binding]):
            raise ValueError("값을 받기 전에 실행 경로가 나뉘거나 대입이 바뀝니다.")
        choices[name] = (use["destination"], item)
    return choices


def review_use(tool, package, revision, caller, kind, owner, member, *,
               into, value, scope=None, destination=None, destination_id=None,
               module=None, owner_module=None, form=None):
    if scope != "statement" or (destination is None and destination_id is None):
        return None
    if type(value) is not int or not into or (destination is not None and destination_id is not None):
        raise ValueError("받는 상수 한 곳과 정수를 지정해 주세요.")
    into = normalize("NFC", into)
    query = (caller, kind, owner, member)
    package, filters, data = query_members(tool, package, revision, query, module, owner_module, form,
                                            "--into", into, "--write", "set", "--uses")
    options = destinations(data, revision, into, package.read_bytes())
    wanted = normalize("NFC", destination) if destination is not None else None
    found = [item for name, (identity, item) in options.items()
             if name == wanted or identity == destination_id]
    if len(found) != 1:
        raise ValueError("받는 상수를 한 곳 지정해 주세요.")
    return WriteReview(package, revision, query, filters, into, found[0], value)
