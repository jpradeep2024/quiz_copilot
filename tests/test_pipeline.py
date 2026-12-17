import base64
import json
import threading
import urllib.error
import urllib.request

import anthropic
import httpx2 as httpx
import pytest

from copilot.pipeline import Pipeline, PipelineError
from copilot.server import make_server
from tests.fakes import FakeClient, answer, question, reply


def jpg(n=0):
    return base64.b64encode(b"\xff\xd8" + bytes([n])).decode()


def test_two_stage_and_solver_gets_text_only():
    c = FakeClient(question(), answer())
    r = Pipeline(c).analyze(jpg())
    assert r["status"] == "ok" and r["answer_indices"] == [1] and r["confidence"] == "High"
    assert [b["type"] for b in c.calls[0]["messages"][0]["content"]] == ["image", "text"]
    assert [b["type"] for b in c.calls[1]["messages"][0]["content"]] == ["text"]


def test_visual_question_sends_image_to_solver():
    c = FakeClient(question(visual=True), answer())
    Pipeline(c).analyze(jpg())
    assert c.calls[1]["messages"][0]["content"][0]["type"] == "image"


def test_same_image_makes_no_calls():
    c = FakeClient(question(), answer())
    p = Pipeline(c)
    p.analyze(jpg())
    assert p.analyze(jpg())["cached"] and len(c.calls) == 2


def test_same_question_shuffled_reuses_answer_at_new_index():
    c = FakeClient(question(), answer(), question(options=("4", "3")))
    p = Pipeline(c)
    p.analyze(jpg(1))
    r = p.analyze(jpg(2))
    assert r["cached"] and r["answer_indices"] == [0] and len(c.calls) == 3


def test_punctuation_is_not_deduplicated_away():
    c = FakeClient(question(options=("C", "C++")), answer())
    assert Pipeline(c).analyze(jpg())["status"] == "ok"


def test_force_asks_again():
    c = FakeClient(question(), answer(), question(), answer((0,), "Low"))
    p = Pipeline(c)
    p.analyze(jpg())
    assert p.analyze(jpg(), force=True)["answer_indices"] == [0]


@pytest.mark.parametrize("extracted,expected", [
    (question(status="unreadable"), "unreadable"),
    (question(status="incomplete"), "incomplete"),
    (question(status="no_question", text="", options=()), "no_question"),
    (question(options=("only one",)), "incomplete"),
    (question(options=("a", " ")), "incomplete"),
    (question(options=("Same", "same ")), "unreadable"),
])
def test_never_guesses_on_bad_extraction(extracted, expected):
    c = FakeClient(extracted)
    assert Pipeline(c).analyze(jpg())["status"] == expected
    assert len(c.calls) == 1  # solver never called


def test_multiple_answers():
    c = FakeClient(question(options=("2", "3", "4"), selection="multiple"), answer((1, 0, 1)))
    assert Pipeline(c).analyze(jpg())["answer_indices"] == [0, 1]


def test_no_suggestion_is_forced_low():
    c = FakeClient(question(), answer((), "High"))
    assert Pipeline(c).analyze(jpg())["confidence"] == "Low"


@pytest.mark.parametrize("bad", [answer((5,)), answer((-1,)), answer((0, 1))])
def test_inconsistent_answer_rejected(bad):
    with pytest.raises(PipelineError):
        Pipeline(FakeClient(question(), bad)).analyze(jpg())


req = httpx.Request("POST", "https://api.anthropic.com/v1/messages")


@pytest.mark.parametrize("failure", [
    anthropic.APITimeoutError(request=req),
    anthropic.RateLimitError("x", response=httpx.Response(429, request=req), body=None),
    anthropic.AuthenticationError("x", response=httpx.Response(401, request=req), body=None),
    anthropic.InternalServerError("x", response=httpx.Response(529, request=req), body=None),
    reply({}, stop="refusal"),
    reply({}, stop="max_tokens"),
])
def test_api_failures_become_readable_errors_and_are_not_cached(failure):
    c = FakeClient(failure, question(), answer())
    p = Pipeline(c)
    with pytest.raises(PipelineError):
        p.analyze(jpg())
    assert p.analyze(jpg())["status"] == "ok"


def test_rejects_non_jpeg():
    for bad in ("!!!", base64.b64encode(b"PNG").decode()):
        with pytest.raises(PipelineError):
            Pipeline(FakeClient()).analyze(bad)


def test_real_sdk_serialises_our_request():
    """Real SDK, fake network: checks the request shape we send (not that the API accepts it)."""
    seen = []
    payloads = [json.loads(question().content[1].text), json.loads(answer().content[1].text)]

    def handler(request):
        seen.append(json.loads(request.content))
        return httpx.Response(200, json={"id": "m", "type": "message", "role": "assistant", "model": "x",
            "content": [{"type": "text", "text": json.dumps(payloads.pop(0))}], "stop_reason": "end_turn",
            "usage": {"input_tokens": 1, "output_tokens": 1}})

    http = anthropic.DefaultHttpxClient(transport=httpx.MockTransport(handler))
    client = anthropic.Anthropic(api_key="test", http_client=http)
    assert Pipeline(client).analyze(jpg())["status"] == "ok"
    assert [b["model"] for b in seen] == ["claude-haiku-5-5", "claude-sonnet-5-5"]
    assert seen[1]["output_config"]["format"]["type"] == "json_schema"
    assert seen[1]["output_config"]["effort"] == "medium"


def test_server_security():
    server = make_server(Pipeline(FakeClient(question(), answer())), 0)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    base = f"http://127.0.0.1:{server.server_address[1]}"

    def status(path, data=None, headers=None):
        try:
            return urllib.request.urlopen(urllib.request.Request(base + path, data=data, headers=headers or {})).status
        except urllib.error.HTTPError as e:
            return e.code

    body = json.dumps({"image": jpg()}).encode()
    good = {"Origin": base, "Content-Type": "application/json"}
    assert status("/") == 200
    assert status("/../pipeline.py") == 404 and status("/.env") == 404
    assert status("/", headers={"Host": "evil.example"}) == 404
    assert status("/api/analyze", body, {**good, "Origin": "https://evil.example"}) == 403
    assert status("/api/analyze", body, {**good, "Content-Type": "text/plain"}) == 403
    assert status("/api/analyze", b"{}", good) == 400
    assert status("/api/analyze", body, good) == 200
    server.shutdown()
