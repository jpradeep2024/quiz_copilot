"""Stand-in for the Claude API. It tests our code, NOT Claude's accuracy."""
import json
from types import SimpleNamespace as NS


def reply(payload, stop="end_turn"):
    return NS(stop_reason=stop, content=[NS(type="thinking", thinking=""), NS(type="text", text=json.dumps(payload))])


def question(text="What is 2 + 2?", options=("3", "4"), selection="single", status="ok", visual=False):
    return reply({"status": status, "question": text, "options": list(options),
                  "selection": selection, "needs_visual": visual})


def answer(indices=(1,), confidence="High", explanation="Basic arithmetic."):
    return reply({"answer_indices": list(indices), "confidence": confidence, "explanation": explanation})


class FakeClient:
    def __init__(self, *replies):
        self.replies, self.calls = list(replies), []
        self.messages = self

    def create(self, **kwargs):
        self.calls.append(kwargs)
        item = self.replies.pop(0)
        if isinstance(item, Exception):
            raise item
        return item
