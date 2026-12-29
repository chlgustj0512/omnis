"""Recover identities from an unchanged release before editing its split sources."""
import json
from hashlib import sha256
from pathlib import Path

from refactor_app import APP_EDITS
from refactor_app_inputs import Source
from refactor_ops import index, require, serialize
from refactor_scope import manifest


def options(parser, a):
    allowed = {"source", "action", "target", "extra_sources", "out", "expect", "exe", "json"}
    if a.then:
        allowed.update(("then", "order", "drop", "cases", "show", "run_memory",
                        "task_case", "task_quantum", "channel_bytes"))
    if (a.source.suffix != ".omni" or Path(a.target).suffix != ".ons" or
            any(step[0] not in APP_EDITS for step in a.then) or
            any(k not in allowed and v != parser.get_default(k) for k, v in vars(a).items())):
        parser.error("E_SCOPE 원문.omni anchor 기준.ons [--source 추가.omni] "
                     "[--then extract|signature|reorder … --case 또는 --task-case 함수 …] 형식입니다.")
    if a.out and not a.expect:
        parser.error("E_STALE 기준 패키지와 원문 목록을 먼저 검토한 뒤 --expect로 지문을 지정하세요.")
    a.anchor = Path(a.target)


def align(doc, rows):
    """Propose a bijection only. The native packer's byte comparison decides."""
    nodes = index(doc)
    roots = {}

    def declaration(node):
        attrs = node["attributes"]
        return node["kind"], attrs.get("module"), attrs["name"]

    for uid in doc["roots"]:
        key = declaration(nodes[uid])
        require(key not in roots, "E_AMBIGUOUS 기준 패키지에 같은 선언이 여러 개 있습니다.")
        roots[key] = uid
    matched = {}
    for key, row in rows.items():
        node = row["node"]
        path = row["path"]
        if "-" not in path:
            uid = roots.pop(declaration(node), None)
        else:
            uid = matched.get(key)
        where = f'{row["file"]} [{path}]'
        require(uid in nodes and nodes[uid]["kind"] == node["kind"],
                f"E_ANCHOR 기준 선언 또는 문장 종류가 다릅니다. {where}")
        require(key.startswith("$") or key == uid, f"E_ID 기존 고정 ID가 기준과 다릅니다. {where}")
        matched[key] = uid
        children = nodes[uid]["children"]
        require([c["positionKey"] for c in children] == [c["positionKey"] for c in node["children"]],
                f"E_ANCHOR 기준 문장과 자식의 위치가 다릅니다. {where}")
        for old, actual in zip(children, node["children"], strict=True):
            matched[actual["id"]] = old["id"]
    require(not roots and matched.keys() == rows.keys() and set(matched.values()) == nodes.keys(),
            "E_ANCHOR 원문 전체를 기준 패키지와 일대일로 연결할 수 없습니다.")
    return matched


def anchor(project):
    app = project.linked_app
    baseline = project.snapshots[project.anchor]
    unpacked = project.work/"release.omni"
    project.run("unpack", project.base/project.anchor, unpacked, "--lang", "ko", "--compact")
    doc = json.loads(baseline)
    source, options = app.command_inputs(project, project.base, [])
    app.inspect(project, project.base, [*source, *options])
    rows, _ = app.document()
    matched = align(doc, rows)
    by_file = {file: [] for file in project.sources}
    for row in rows.values():
        by_file[row["file"]].append(row)
    # Keep a header in its original file, including its extension data.
    has_header = any(project.snapshots[f].removeprefix(b"\xef\xbb\xbf").startswith(b"@package ")
                   for f in project.sources)
    counts, expected = {}, {project.anchor: project.checked[project.anchor]}
    for name, statements in by_file.items():
        source = Source(project.base/name, statements)
        require(source.bom + source.raw == project.snapshots[name], f"E_STALE 검사한 원문이 바뀌었습니다. {name}")
        if name == project.app and not has_header:
            header = unpacked.read_bytes().partition(b"\n")[0].rstrip(b"\r")
            source.replace(0, 0, header + source.nl)
        added = 0
        for row in statements:
            key = row["node"]["id"]
            if key.startswith("$"):
                _, end = source.declaration(row)
                source.replace(end, end, f' @id:"{matched[key]}"')
                added += 1
        counts[name] = dict(statements=len(statements), added=added)
        raw = source.render()
        expected[name] = sha256(raw).hexdigest()
        (project.after/name).write_bytes(raw)
    # Match types, literals, all resolved references, extensions and revision,
    # including code that no selected example would ever execute.
    repacked = project.after/project.anchor
    project.run("pack", repacked, *(project.after/name for name in project.sources))
    require(repacked.read_bytes() == baseline,
            "E_ANCHOR 원문을 다시 포장한 결과가 기준 패키지와 다릅니다. 편집 전 원문을 지정하세요.")
    require(manifest(project.after) == expected, "E_STALE 패키지를 대조하는 동안 편집 사본이 바뀌었습니다.")
    return doc, counts, expected


def edited(project, doc, pinned, next_step, prepare):
    a = project.a
    args = next_step(a, a.then[0])
    args.then = a.then[1:]
    args.source, *args.extra_sources = [project.after/f for f in project.sources]
    if not args.extra_sources:
        args.app_file = project.app
    work = project.work/"edit"
    work.mkdir()
    initial = type(project)(args, work)
    require(initial.tools == project.tools and initial.checked == {f: pinned[f] for f in project.sources},
            "E_STALE 고정 ID 연결 후 편집 도구나 원문이 달라졌습니다.")
    final, edit = prepare(initial)
    initial.freshness()
    final.freshness()
    files = final.after
    package = files/project.anchor
    # Assemble the expected package from the verified edit, never from
    # the output file. Canonical bytes also distinguish JSON true and 1.
    _, expected = final.linked_app.document()
    expected.update({k: doc[k] for k in ("packageId", "extensions", "formatVersion")})
    raw = serialize(expected)
    require(expected["revision"] != doc["revision"] and index(doc).keys() <= index(expected).keys(),
            "E_INVERSE 편집 후 기존 고정 ID나 새 판본을 확인할 수 없습니다.")
    project.run("pack", package, *(files/name for name in project.sources))
    require(package.read_bytes() == raw, "E_INVERSE 새 패키지가 검사한 편집 결과와 다릅니다.")
    expected_files = edit["after"] | {project.anchor: sha256(raw).hexdigest()}
    # Reorder may change the raw slot history. The existing edit checks
    # its alignment across revisions. Compare each image to its own source.
    for stage, directory, hashes, results in (
            (project.base, project.base, project.checked, initial.before_results),
            (project.after, files, expected_files, edit["results"])):
        require(manifest(directory) == hashes, "E_STALE 실행할 패키지나 원문이 달라졌습니다.")
        image = project.work/(stage.name+".obc")
        project.run("build", directory/project.anchor, image)
        actual = project.check_image(stage, image, project.anchor, None, a.cases)
        require(actual == results, "E_BEHAVIOR 패키지와 원문의 실행 결과 또는 상태가 다릅니다.")
    project.after = files
    return expected["revision"], edit, expected_files


def prepare_release(project, next_step, prepare):
    doc, counts, after = anchor(project)
    revision, edit = doc["revision"], None
    if project.a.then:
        revision, edit, after = edited(project, doc, after, next_step, prepare)
    require(manifest(project.after) == after, "E_STALE 검사한 사본이 달라졌습니다.")
    return dict(operation="anchor", basis=project.basis, package=project.anchor, sources=counts,
                change=dict(added=sum(row["added"] for row in counts.values()), preserved=len(doc["nodes"])),
                revisionTemporary=bool(edit and not project.a.out),
                packageId=doc["packageId"], beforeRevision=doc["revision"], afterRevision=revision,
                before=project.checked, after=after, changed=sorted(k for k in after if after[k] != project.checked[k]),
                compilerCalls=project.commands + (edit["compilerCalls"] if edit else 0),
                edit=edit, results=edit["results"] if edit else [])


def display(report, display_report):
    print(f'기준 패키지 일치  {report["package"]}  {report["beforeRevision"]}')
    for file, row in report["sources"].items():
        print(f'{file}  문장 {row["statements"]}개 · 고정 ID {row["added"]}개 추가')
    if report["edit"]:
        display_report(report["edit"])
        if report["revisionTemporary"]:
            print("새 문장의 ID는 저장 때 다시 만들어집니다. 최종 판본은 저장 결과에서 확인하세요.")
        else:
            print("편집한 패키지 판본  " + report["afterRevision"])
