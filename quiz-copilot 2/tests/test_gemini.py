"""Simulated Gemini: checks our request and response handling, not the real service."""
import io
import json
import urllib.error

import pytest

from copilot import gemini
from copilot.pipeline import PipelineError
from tests.test_pipeline import jpg

Q = {"status": "ok", "question": "2+2?", "options": ["3", "4"], "selection": "single", "needs_visual": False}
A = {"answer_indices": [1], "confidence": "High", "explanation": "Sum."}


def ok(payload, finish="STOP"):
    return io.BytesIO(json.dumps({"candidates": [{"finishReason": finish, "content": {"parts": [
        {"text": "hmm", "thought": True}, {"text": json.dumps(payload)}]}}]}).encode())


@pytest.fixture
def setup(monkeypatch):
    monkeypatch.setenv("GEMINI_API_KEY", "k")
    replies, seen = [], []

    def fake(request, timeout):
        seen.append(request)
        item = replies.pop(0)
        if isinstance(item, Exception):
            raise item
        return item

    monkeypatch.setattr(gemini.urllib.request, "urlopen", fake)
    return gemini.make_pipeline(), replies, seen


def test_flow(setup):
    pipeline, replies, seen = setup
    replies += [ok(Q), ok(A)]
    assert pipeline.analyze(jpg())["answer_indices"] == [1]
    first, second = (json.loads(r.data) for r in seen)
    assert "inline_data" in first["contents"][0]["parts"][0]
    assert list(second["contents"][0]["parts"][0]) == ["text"]
    assert seen[0].get_header("X-goog-api-key") == "k" and "key=" not in seen[0].full_url


@pytest.mark.parametrize("failure", [
    urllib.error.HTTPError("u", 429, "x", {}, io.BytesIO(b"{}")),
    urllib.error.HTTPError("u", 400, "x", {}, io.BytesIO(b'{"error":{"message":"API key not valid"}}')),
    urllib.error.URLError("down"),
    TimeoutError(),
    ok(Q, finish="SAFETY"),
    io.BytesIO(b"{}"),
    io.BytesIO(b"not json"),
])
def test_failures_are_readable(setup, failure):
    pipeline, replies, _ = setup
    replies.append(failure)
    with pytest.raises(PipelineError):
        pipeline.analyze(jpg())
