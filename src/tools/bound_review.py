"""Optional protection against a direct retry silently changing the prior goal."""
from guard_review import GuardReview, require


class BoundReview(GuardReview):
    """A valid seek binds the observed changes, even if it found no implementation.

    A new valid seek may correct the target subject to the existing keep locks.
    A session starting with edit has no prior goal to enforce.
    """

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self._target = None

    def _split(self, expanded):
        changes, keep = super()._split(expanded)
        self._target = {i:g["value"] for g in changes for i in g["cases"]}
        return changes, keep

    def _check(self, plan):
        super()._check(plan)
        if self._target is not None:
            # Exact changed set also excludes unrequested changes in other rows.
            # GuardReview still checks the unmodified typed states separately.
            require(plan["changed"] == self._target, "E_GOAL_MISMATCH")
