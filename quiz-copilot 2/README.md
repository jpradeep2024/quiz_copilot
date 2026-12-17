# Quiz Copilot

Answer suggestions for quizzes, **for sessions where your trainer permits AI assistance**.

## Why it does not control Mentimeter
Mentimeter's [Acceptable Use Policy](https://mentimeter.com/trust/legal/acceptable-use-policy) (updated 9 Dec 2026)
prohibits unauthorised automated programs that access or interact with a Menti, or collect information
from it automatically. So this app has no connection to menti.com: it reads pixels you choose to share,
only when you press Analyze, and you tap the answer yourself. That is our reading of the policy, not a
ruling from Mentimeter. Ask them or your trainer if in doubt. Do not add auto-clicking or page scraping.

## Architecture
    menti.com tab --(browser screen share)--> dashboard (static/app.js)
                                                | local change detection, no network
                                                | Analyze: one JPEG
                                                v
                                    server.py on 127.0.0.1 (holds the API key)
                                                v
          pipeline.py: extract (Haiku 5.5, image) -> validate -> solve (Sonnet 5.5, text) -> dashboard

| File | Job |
|---|---|
| copilot/static/app.js | Capture, change detection, dashboard, floating window, confirmation |
| copilot/server.py | Local server, request checks, .env loading |
| copilot/pipeline.py | Claude calls, structured output, validation, caching |
| tests/ | Unit, server and real-browser tests with a simulated Claude |
| live_check.py | Accuracy and latency check with your real key |

The image goes to the solver only when the question depends on a picture or diagram.
Repeat screenshots and repeat questions (even with shuffled options) are served from memory.
Pressing Analyze again on an unchanged screen asks Claude afresh.

## Free option: Google Gemini
Put `GEMINI_API_KEY=your-key` in `.env` (create the key at https://aistudio.google.com). When set, Gemini is used
instead of Claude; the rest of this guide applies unchanged.
- You must be 18 or older. [Terms](https://ai.google.dev/gemini-api/terms)
- On the free tier Google uses what you send to improve its products and human reviewers may read it.
  Share only the quiz tab and check your trainer agrees.
- Optional: `GEMINI_EXTRACT_MODEL`, `GEMINI_SOLVE_MODEL` (default `gemini-3.1-flash-lite`).
- Tested only against a simulated Gemini. Run `python live_check.py` with your key first.

## Permissions needed
- Trainer's permission for AI help, and for sending slide screenshots to the Claude API.
- Screen sharing, granted by you each session. **Share the quiz tab only**, so nothing private is sent.
- Your own Claude API key (usage is billed to it; a Claude chat plan does not include a key).

## Install
Requires Python 3.10+ and desktop Chrome or Edge.

    cd quiz-copilot
    python3 -m venv .venv
    source .venv/bin/activate          # Windows: .venv\Scripts\activate
    pip install -r requirements.txt

## Configure the Claude API
1. Create a key at https://platform.claude.com.
2. Copy `.env.example` to `.env` and set `ANTHROPIC_API_KEY=`. Never share or commit `.env`.

Optional: `EXTRACT_MODEL`, `SOLVE_MODEL`, `SOLVE_EFFORT` (low is faster; high is slower, for hard questions), `PORT`.
API docs: https://docs.claude.com

## Run
    python -m copilot.server

1. Open http://127.0.0.1:8765 in Chrome or Edge.
2. Join the quiz at menti.com in another tab of the same browser.
3. In the dashboard press **Share quiz tab** and pick that tab. No extensions or browser flags are needed.
   On macOS, if sharing is blocked, allow the browser under System Settings > Privacy & Security > Screen Recording.
4. Press **Float** to keep the dashboard on top.
5. When it says *Screen ready* or *Screen changed*, press **Analyze** (or `A`).
6. Tick your choice (`1`-`9`), press **Confirm**, then tap it in Mentimeter.

Shortcuts work only while the dashboard has focus. If you join on a phone, this cannot see your screen.

## Error handling
| Situation | What happens |
|---|---|
| Lobby, countdown, leaderboard | "No question on screen yet" |
| Options cut off or text unclear | No answer is given; zoom in or wait, then Analyze again |
| Screen changes before or after the answer arrives | Result dimmed, Confirm disabled |
| Timeout, network, rate limit, API error | Message shown; the SDK retries twice first; press Analyze again |
| Bad key, refusal, cut-off or inconsistent reply | Message shown; nothing cached |

"Never guess when unreadable" relies on the model reporting it honestly, backed by simple checks in code.
Compare the displayed question and options with the real screen. Confidence is the model's own estimate.
If a multiple-answer question does not say so on screen, it may be treated as unknown or single.

## Testing
    pip install -r requirements-dev.txt
    python -m playwright install chromium
    python -m pytest -q          # no key needed
    python live_check.py         # needs your key; makes real, billed calls

### Verified (31 tests, Linux, headless Chromium, simulated Claude and screen)
Two-stage flow, request serialisation through the real SDK, validation and error messages, caching,
server origin/host checks, dashboard flow, countdown ignored, new question detected, stale answers,
manual confirmation, hostile on-screen text, floating window.

### NOT verified yet
- Real Claude responses: reading accuracy, answer accuracy and speed. Run `live_check.py`.
- That the live API accepts these requests (only a rejected-key call reached it).
- A real Mentimeter screen or a real screen-share prompt. Change-detection thresholds were tuned on mock
  screens; animated themes may need `NEW_SCREEN` adjusted in app.js.
- Windows, macOS, Edge, and detection while the dashboard tab is in the background (use Float).

Do a practice run with your own test quiz before relying on it.
