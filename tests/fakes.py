"""Minimal stand-ins for the Anthropic SDK's batch objects, for testing without the API."""


class _Usage:
    def __init__(self, output_tokens):
        self.output_tokens = output_tokens
        self.input_tokens = 100

    def __repr__(self):     # stable (the default repr embeds a memory address)
        return f"Usage(input_tokens={self.input_tokens}, output_tokens={self.output_tokens})"


class _Block:
    type = "text"

    def __init__(self, text):
        self.text = text


class _Message:
    def __init__(self, text, stop_reason="end_turn", output_tokens=500):
        self.content = [_Block(text)]
        self.stop_reason = stop_reason
        self.usage = _Usage(output_tokens)


class _Inner:
    def __init__(self, rtype, text, stop_reason="end_turn", output_tokens=500):
        self.type = rtype
        self.message = _Message(text, stop_reason, output_tokens) if rtype == "succeeded" else None


class _Result:
    def __init__(self, custom_id, rtype, text, stop_reason="end_turn", output_tokens=500):
        self.custom_id = custom_id
        self.result = _Inner(rtype, text, stop_reason, output_tokens)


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
        for item in self._results:      # (custom_id, type, text[, stop_reason[, output_tokens]])
            yield _Result(*item)


class _Response:
    def __init__(self, text, stop_reason="end_turn", output_tokens=500):
        self.content = [_Block(text)]
        self.stop_reason = stop_reason
        self.usage = _Usage(output_tokens)


class _StreamCtx:
    def __init__(self, response):
        self._response = response

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False

    def get_final_message(self):
        return self._response


class _Messages:
    """Holds .batches and a real-time create() that replays queued responses in call order."""

    def stream(self, **params):
        self.create_calls.append(params)
        text, stop_reason, output_tokens = self._realtime.pop(0)
        return _StreamCtx(_Response(text, stop_reason, output_tokens))

    def __init__(self, batches, realtime):
        self.batches = batches
        self._realtime = list(realtime)
        self.create_calls = []     # params passed to create(), to check max_tokens etc.

    def create(self, **params):
        self.create_calls.append(params)
        text, stop_reason, output_tokens = self._realtime.pop(0)
        return _Response(text, stop_reason, output_tokens)


class FakeClient:
    """results: list of (custom_id, result_type, text); statuses: e.g. ["in_progress", "ended"];
    realtime: list of (text, stop_reason, output_tokens) answered, in order, by messages.create()."""

    def __init__(self, results=(), statuses=("ended",), realtime=()):
        self.messages = _Messages(_Batches(list(results), statuses), realtime)

    def with_options(self, **_options):
        return self
