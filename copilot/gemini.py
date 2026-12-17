"""Gemini provider: same pipeline and safety checks, different model call."""
import json
import os
import urllib.error
import urllib.request

from .pipeline import Pipeline, PipelineError

URL = "https://generativelanguage.googleapis.com/v1beta/models/{}:generateContent"


def _part(block):
    if block["type"] == "image":
        return {"inline_data": {"mime_type": block["source"]["media_type"], "data": block["source"]["data"]}}
    return {"text": block["text"]}


class GeminiPipeline(Pipeline):
    def __init__(self):
        super().__init__(client=object())  # no Anthropic client needed
        self.key = os.environ["GEMINI_API_KEY"]
        self.extract_model = os.getenv("GEMINI_EXTRACT_MODEL", "gemini-3.1-flash-lite")
        self.solve_model = os.getenv("GEMINI_SOLVE_MODEL", "gemini-3.1-flash-lite")

    def _call(self, model, effort, system, content, schema):
        body = {"systemInstruction": {"parts": [{"text": system}]},
                "contents": [{"role": "user", "parts": [_part(b) for b in content]}],
                "generationConfig": {"responseFormat": {"text": {"mimeType": "APPLICATION_JSON", "schema": schema}}}}
        request = urllib.request.Request(URL.format(model), data=json.dumps(body).encode(),
                                         headers={"Content-Type": "application/json", "x-goog-api-key": self.key})
        try:
            with urllib.request.urlopen(request, timeout=30) as response:
                data = json.load(response)
        except urllib.error.HTTPError as e:
            try:
                detail = str(json.load(e)["error"]["message"])[:200]
            except Exception:
                detail = ""
            if e.code == 429:
                raise PipelineError("Gemini free limit reached. Wait a minute (or until tomorrow) and retry.")
            raise PipelineError(f"Gemini API error {e.code}. {detail}")
        except (urllib.error.URLError, TimeoutError, ConnectionError):
            raise PipelineError("Network problem or timeout reaching the Gemini API. Retry.")
        except ValueError:
            raise PipelineError("Malformed response from Gemini. Retry.")
        try:
            candidate = data["candidates"][0]
            if candidate.get("finishReason") != "STOP":
                raise PipelineError(f"Gemini stopped early ({candidate.get('finishReason')}). Retry.")
            text = "".join(p.get("text", "") for p in candidate["content"]["parts"] if not p.get("thought"))
            return json.loads(text)
        except (KeyError, IndexError, TypeError, ValueError):
            raise PipelineError("Gemini gave no usable answer. Retry.")


def make_pipeline():
    """A Gemini key, if set, takes priority over a Claude key."""
    if os.getenv("GEMINI_API_KEY"):
        return GeminiPipeline()
    if os.getenv("ANTHROPIC_API_KEY"):
        return Pipeline()
    raise SystemExit("No API key. Put GEMINI_API_KEY= (or ANTHROPIC_API_KEY=) in the .env file.")
