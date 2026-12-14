"""One-file, offline view of measured task pairs and costs."""
from pathlib import Path
import json
import sys

import trial_reconsider as first
import trial_labels as second
from trial_reconsider import digest, driver, lines, read
OUT = second.OUT
PAGE = OUT / "OMNIS_편집비용.html"
TEMPLATE = Path(__file__).with_name("reconsider.html")


def study(trial):
    result = read(trial.OUT / "trial.json")
    rows = lines(trial.LOG)
    projects = read(trial.PROJECTS)["projects"]
    cases = read(trial.SUITE)["cases"]
    comparisons = []
    for i, case in enumerate(cases):
        job, = case["steps"]
        c = projects[i]
        pair = []
        for arm in trial.ARMS:
            row, = [r for r in rows if (r["project"], r["route"]) == (i, arm)]
            trace = row["trace"]
            rules = trace.get("catalog", {}).get("기준", [])

            def selection(choice):
                if choice["status"] != "chosen":
                    return choice.get("question", "선택하지 못함")
                return choice["role"].split("::")[-1] + " · " + rules[choice["rule"] - 1]

            pair.append(dict(
                first=selection(trace["first"]), last=selection(row["choice"]),
                notice=trace["retry"], ok=row["complete"], asked=row.get("answered"), saved=row["saved"],
                reason=row["reason"], input=row["inputTokens"], output=row["outputTokens"],
                ms=row["ms"] + c["setup"]["ms"], calls=len(row["calls"]) + c["setup"]["calls"],
                models=row["modelCalls"], checks=len(row.get("observed", [])),
            ))
        expected = {"ask-target": "바꿀 사용처를 질문", "ask-basis": "계산 기준을 질문"}.get(job.get("question"))
        if not expected:
            dimension = ["한 번만", *[x+"에 비례" for x in c["axes"]], "두 수량의 곱에 비례"][job["index"]]
            expected = c["roles"][job["side"]] + " · " + dimension
        comparisons.append(dict(id=i+1, group=case["group"], text=job["request"], expected=expected, pair=pair))
    return dict(groups=result["groups"], tasks=comparisons, arms=trial.ARMS)


def render():
    payload = [study(second), study(first)]
    data = json.dumps(payload, ensure_ascii=False, separators=(",", ":")).replace("<", r"\u003c")
    return TEMPLATE.read_text("utf8").replace("__PAYLOAD__", data).encode()


def check():
    from playwright.sync_api import sync_playwright
    events, urls = [], []
    assert PAGE.read_bytes() == render()
    with sync_playwright() as pw:
        browser = pw.chromium.launch(executable_path="C:/Program Files (x86)/Microsoft/Edge/Application/msedge.exe",
                                     headless=True, chromium_sandbox=True)
        tab = browser.new_page(offline=True)
        tab.on("pageerror", lambda err: events.append(str(err)))
        tab.on("request", lambda req: urls.append(req.url))
        tab.set_default_timeout(3500)
        for width in (360, 1080):
            tab.set_viewport_size({"width": width, "height": 970})
            tab.goto(PAGE.as_uri())
            for k, trial in enumerate((second, first)):
                tab.locator(f'#study{k}').click()
                summary = read(trial.OUT / 'trial.json')
                rows = lines(trial.LOG)
                for group in ("single", "located", "ask"):
                    tab.locator("#" + group).click()
                    group_stats = summary["groups"][group]
                    for arm in trial.ARMS:
                        k = "asked" if group == "ask" else "success"
                        assert tab.locator("#" + arm).text_content() == f'{group_stats[arm][k]} / {group_stats[arm]["tasks"]}'
                    tasks = tab.locator("#list button")
                    assert tasks.count() == group_stats["names"]["tasks"]
                    for j in range(tasks.count()):
                        tasks.nth(j).click()
                        i = int(tasks.nth(j).get_attribute("data-id")) - 1
                        assert tab.locator("#request").text_content() == read(trial.SUITE)["cases"][i]["steps"][0]["request"]
                        assert tab.locator("#details article").count() == 2
                        assert tab.locator("#details .example").count() == sum(
                            r["retries"] for r in rows if r["project"] == i and r["route"] == "difference")
                        assert tab.evaluate("document.documentElement.scrollWidth<=innerWidth")
                    if group != "ask":
                        tab.locator("#total").click()
                        assert tab.locator("#duration td").first.text_content() == f'{group_stats["names"]["totals"]["includingSetupMs"]/1000:.2f}초'
                        tab.locator("#unit").click()
    assert not events and all(url.startswith("file:") for url in urls), (events, urls)
    return dict(page=digest(PAGE), widths=[360, 1080], tasks=28, external=0)


if __name__ == "__main__":
    if not __debug__:
        raise RuntimeError("Assertions required")
    if "--write" in sys.argv:
        if not PAGE.exists():
            PAGE.write_bytes(render())
        assert PAGE.read_bytes() == render()
    if "--test" in sys.argv:
        value = check()
        driver.sealed(OUT/"screen.json", value)
        print(value)
