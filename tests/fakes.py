"""Minimal stand-ins for the Anthropic SDK's batch objects, for testing without the API."""


class _Block:
    type = "text"

    def __init__(self, text):
        self.text = text


class _Message:
    def __init__(self, text):
        self.content = [_Block(text)]


class _Inner:
    def __init__(self, rtype, text):
        self.type = rtype
        self.message = _Message(text) if rtype == "succeeded" else None


class _Result:
    def __init__(self, custom_id, rtype, text):
        self.custom_id = custom_id
        self.result = _Inner(rtype, text)


class _Batch:
    def __init__(self, status):
        self.processing_status = status
        self.request_counts = "RequestCounts(fake)"


class _Batches:
    def __init__(self, results, statuses):
        self._results, self._statuses = results, list(statuses)
        self.created = []          # requests passed to create(), for submit tests

    def create(self, requests):
        self.created.append(requests)
        b = _Batch("in_progress")
        b.id = "msgbatch_FAKE"
        return b

    def retrieve(self, batch_id):
        return _Batch(self._statuses.pop(0) if len(self._statuses) > 1 else self._statuses[0])

    def results(self, batch_id):
        for cid, rtype, text in self._results:
            yield _Result(cid, rtype, text)


class FakeClient:
    """results: list of (custom_id, result_type, text); statuses: e.g. ["in_progress", "ended"]."""

    def __init__(self, results, statuses=("ended",)):
        self.messages = type("M", (), {})()
        self.messages.batches = _Batches(results, statuses)
