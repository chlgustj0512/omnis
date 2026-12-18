"""An opt-in, revision-bound guard for mixed change and keep requests."""
from pathlib import Path

from aim_review import AimReview, KINDS, Reject, encoded, fingerprint, require, scalar, spelling
from where_review import WhereReview

GUARD_SHA = "812f2cf4541a2a44eba52efef3805decfab994fa61052b0f056d7835a60c62d5"
CURRENT_GUARD_SHA = "a0ca84c0949ee0353c4962d61b8a79e660c5e9e17e8b118705cfa9e53eb769c3"


def partition_goals(engine, image, flags, locks):
    """0 = unspecified, 1 = keep, 2 = change. Check the native result independently."""
    require(len(flags) == len(locks) and 1 <= len(flags) <= 128, "E_KEEP_ROWS")
    require(all(type(x) is int and x in (0, 1, 2) for x in flags)
            and all(type(x) is int and x in (0, 1) for x in locks), "E_KEEP_CODE")
    change = [i for i, flag in enumerate(flags, 1) if flag == 2]
    keep = [i for i, flag in enumerate(flags, 1) if flag == 1 or locks[i-1]]
    conflict = set(change).intersection(keep)
    error = "E_KEEP_CONFLICT" if conflict else (None if change else "E_KEEP_ONLY")
    pinned = fingerprint(image)
    require(pinned in (GUARD_SHA, CURRENT_GUARD_SHA), "E_KEEP_IMAGE")
    raw = engine.run("run", image, "유지계약::분리", "--arg", encoded(flags), "--arg", encoded(locks))
    require(fingerprint(image) == pinned, "E_KEEP_IMAGE")
    expected = f'실패("{error}")' if error else f"성공({[change, keep]})"
    require(raw == expected, "E_KEEP_RESULT")
    if error:
        raise Reject(error)
    return change, keep


class GuardReview(WhereReview):
    """Explicit keeps in a valid mixed request survive retries in this session."""

    def __init__(self, *args, guard, **kwargs):
        super().__init__(*args, **kwargs)
        self.guard = Path(guard).resolve(strict=True)
        self._protected = {}

    def _split(self, expanded):
        rows = self.engine.first["results"]
        flags = [0] * len(rows)
        changes = []
        for goal in expanded:
            cases = []
            for i in goal["cases"]:
                require(not flags[i-1], "E_DUPLICATE_CASE")
                row = rows[i-1]
                new = spelling(KINDS.get(row["type"]), goal["value"])
                if new == scalar(row, row["before"]):
                    flags[i-1] = 1
                else:
                    flags[i-1] = 2
                    cases.append(i)
            if cases:
                changes.append(dict(cases=cases, value=goal["value"]))
        change, keep = partition_goals(self.engine, self.guard, flags,
                                      [int(i in self._protected) for i in range(1, len(rows)+1)])
        # Check aliases and all input identities before accepting any new locks.
        require(sorted(self._goals(changes)) == change, "E_KEEP_RESULT")
        for i in keep:
            self._protected.setdefault(i, rows[i-1]["beforeState"])
        return changes, keep

    def _seek(self, goals):
        expanded = [self._expand(g) for g in goals] if self.by_condition else goals
        self.expansions.append(expanded)
        changes, keep = self._split(expanded)
        answer = AimReview._seek(self, changes)
        answer["선택예시"] = [g["cases"][:] for g in expanded]
        if keep:
            self.audit[-1]["protected"] = keep[:]
        return answer

    def _check(self, plan):
        for i, state in self._protected.items():
            row = plan["report"]["results"][i-1]
            require(row["beforeState"] == row["afterState"] == state, "E_KEEP_CONFLICT")

    def _offer(self, eligible, tried, witnesses, mode):
        # Temporary exploratory plans may violate the contract. No such offer
        # may escape through either the condition tool or a direct site edit.
        for plan in eligible:
            self._check(plan)
        answer = super()._offer(eligible, tried, witnesses, mode)
        if self._protected:
            answer["유지예시"] = sorted(self._protected)
        return answer

    def _apply(self, number):
        require(number in self._choices, "E_CHOICE")
        self._check(self._choices[number][0])
        return super()._apply(number)
