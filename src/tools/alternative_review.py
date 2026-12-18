"""Read-only comparison of alternative edits against one pinned Omnis program.

The caller supplies no destination, files, oracle, or code. The host pins the
executable, example digest and original revision. Every alternative starts at
the original. IDs are expanded before executing the existing patch verifier.
"""
from hashlib import sha256
from itertools import combinations
import json
from pathlib import Path
from tempfile import TemporaryDirectory

from public_review import PinnedSession, Reject, WIDTH, fingerprint
from omnis_values import spelling

LIBRARY_SHA="aa246a69188f6ab5d0d9046e3829c244a3debacf60f1ee1a427ea5af4257abdc"
CURRENT_LIBRARY_SHA = "21c824dea3ca8319ca4f2a716a44a2a501656708efbb510b68fbbb9ad2d223d4"


def require(ok, code):
    if not ok:
        raise Reject(code)


def encoded(obj):
    return json.dumps(obj, ensure_ascii=False, sort_keys=True, separators=(",", ":"))


def digest_data(obj):
    return sha256(encoded(obj).encode("utf8")).hexdigest()


def select(engine, library, rows, *, expected_sha=None):
    """Verify the library and independently verify its witness on every pair."""
    library = Path(library).resolve(strict=True)
    pinned = fingerprint(library)
    require(pinned in (LIBRARY_SHA, CURRENT_LIBRARY_SHA), "E_WITNESS_IMAGE")
    require(expected_sha is None or pinned == expected_sha, "E_WITNESS_IMAGE")
    require(1 <= len(rows) <= 128 and 2 <= len(rows[0]) <= 16, "E_PAIR_SIZE")
    width = len(rows[0])
    require(all(len(r) == width for r in rows), "E_PAIR_WIDTH")
    reply = engine.run("run", library, "갈림::찾기", "--arg", encoded(rows))
    require(fingerprint(library) == pinned, "E_WITNESS_IMAGE")
    require(reply.startswith("성공(") and reply.endswith(")"), "E_PAIR_RESULT")
    keep = json.loads(reply[3:-1])
    require(isinstance(keep, list) and all(type(i) is int and 1 <= i <= len(rows) for i in keep)
            and keep == sorted(set(keep)), "E_PAIR_SELECTION")
    necessary = set()
    for a, b in combinations(range(width), 2):
        differing = {i for i, r in enumerate(rows, 1) if r[a] != r[b]}
        shown = differing.intersection(keep)
        require(bool(differing) == bool(shown), "E_PAIR_LOST")
        if len(shown) == 1:
            necessary.update(shown)
    require(necessary == set(keep), "E_PAIR_REDUNDANT")
    return keep


def partition(row):
    # Never compare labels across rows. The native state digest includes the
    # result tag, so an absent value cannot merge with a string rendering it.
    seen = {}
    return [seen.setdefault(value, len(seen)) for value in row]


def validate(session, changes):
    require(type(changes) is list and 1 <= len(changes) <= WIDTH, "E_CHANGES")
    positions = set()
    bound = []
    for c in changes:
        require(type(c) is dict and c.keys() == {"site", "old", "new"}, "E_CHANGE")
        at = c["site"]
        require(type(at) is int and 1 <= at <= len(session.known), "E_SITE")
        require(at not in positions, "E_DUPLICATE")
        positions.add(at)
        loc = session.known[at - 1]
        require(type(c["old"]) is str and type(c["new"]) is str, "E_VALUE")
        require(c["old"] == spelling(loc["before"]), "E_OLD")
        require(c["old"] != c["new"], "E_UNCHANGED")
        bound.append(dict(**c, function=loc["owner"]["id"], statement=loc["statement"]["id"],
                          ordinal=loc["at"], kind=loc["kind"]))
    return sorted(bound, key=lambda x: x["site"])


def compare(exe, library, package, revision, examples, examples_sha, alternatives, *, temp=None):
    """Return every result and a lossless index of distinguishing examples. No save action."""
    require(type(alternatives) is list and 1 <= len(alternatives) <= 15, "E_ALTERNATIVES")
    session = PinnedSession(exe, package, revision, examples, examples_sha)
    session.list()
    bound = [validate(session, changes) for changes in alternatives]
    require(len({encoded(b) for b in bound}) == len(bound), "E_REPEATED")
    baseline = session.observe_inputs()
    rows = [dict(case=i, entry=r["entry"], id=r["id"], args=r["args"], type=r["type"],
                 states=[r["beforeState"]], outputs=[r["before"]])
            for i, r in enumerate(baseline["results"], 1)]
    plans = [dict(column=0, revision=revision, changes=[], image=baseline["imageSha256"])]
    with TemporaryDirectory(dir=temp) as tmp:
        for col, changes in enumerate(bound, 1):
            current = [{k: c[k] for k in ("site", "old", "new")} for c in changes]
            receipt, args = session.plan_many(current)
            dest = Path(tmp) / f"candidate-{col}.ons"
            rev = session.materialize(dest, receipt, args)
            check = fingerprint(dest)
            report = session.observe_inputs(dest, rev)
            require(check == fingerprint(dest) and rev != revision, "E_EDIT_MISMATCH")
            plans.append(dict(column=col, changes=changes, revision=rev, image=report["afterImageSha256"]))
            for row, r in zip(rows, report["results"], strict=True):
                require((r["afterState"] != row["states"][0]) == r["changed"], "E_STATE")
                row["states"].append(r["afterState"])
                row["outputs"].append(r["after"])
    for row in rows:
        row["labels"] = partition(row["states"])
        # The same typed state must also have a consistent display.
        require(len(set(zip(row["states"], row["outputs"]))) == len(set(row["states"])), "E_DISPLAY")
    matrix = [row["labels"] for row in rows]
    library_sha = fingerprint(library)
    keep = select(session, library, matrix, expected_sha=library_sha)
    groups = {}
    for k in range(len(plans)):
        key = tuple(row[k] for row in matrix)
        groups.setdefault(key, []).append(k)
    session.current()
    data = dict(format="omnis-alternatives/1", packageId=session.package, revision=revision,
                examplesSha256=examples_sha, librarySha256=library_sha, columns=plans, rows=rows,
                witnesses=keep, minimumGuaranteed=len(rows) <= 10 and len(plans) <= 10,
                sameOnExamples=list(groups.values()), commands=session.calls)
    return dict(data, reportSha256=digest_data(data))


if __name__ == "__main__":
    import argparse
    parser = argparse.ArgumentParser(description="같은 원본의 수정안별 실제 예시 결과를 비교합니다.")
    for name in ("exe", "library", "package", "revision", "examples", "examples_sha", "proposals"):
        parser.add_argument(name)

    def unique(pairs):
        fields = dict(pairs)
        require(len(pairs) == len(fields), "E_DUPLICATE_KEY")
        return fields

    args = parser.parse_args()
    try:
        proposals = json.loads(Path(args.proposals).read_bytes(), object_pairs_hook=unique)
        print(encoded(compare(args.exe, args.library, args.package, args.revision,
                              args.examples, args.examples_sha, proposals)))
    except (OSError, ValueError, RuntimeError) as exc:
        parser.exit(1, str(exc) + "\n")
