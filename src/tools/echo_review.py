"""Optional verbatim user request beside a verified source, never a guessed target."""
from diagnostic_review import DiagnosticReview
from omnis_values import Reject


class RequestReview(DiagnosticReview):
    def __init__(self, *args, request, repeat=False, **kwargs):
        if type(request) is not str or not request.strip() or type(repeat) is not bool:
            raise Reject("E_REQUEST")
        super().__init__(*args, **kwargs)
        self._request = request if repeat else None

    def act(self, action):
        # Base class checks the revision, supplied arguments and tool state first.
        result = super().act(action)
        if self._request is None or action["tool"] != "source":
            return result
        if result.keys() != {"원문"} or type(result["원문"]) is not str:
            self.pending = None
            raise Reject("E_SOURCE")
        return dict(원문=result["원문"], 사용자요청=self._request)
