"""Uses YOUR API key and real model calls: renders mock quiz screens and reports accuracy and latency."""
import base64
import html

from playwright.sync_api import sync_playwright

from copilot.gemini import make_pipeline
from copilot.pipeline import PipelineError
from copilot.server import load_env

CASES = [("What is the largest planet in our solar system?", ["Mars", "Jupiter", "Venus", "Saturn"], [1]),
         ("Which of these are prime numbers? Select all that apply.", ["2", "4", "7", "9"], [0, 2]),
         ("True or false: HTTP status 404 means Not Found.", ["True", "False"], [0]),
         ("Which data structure is first-in, first-out?", ["Stack", "Queue", "Tree", "Hash map"], [1])]

load_env()
pipeline, passed = make_pipeline(), 0
with sync_playwright() as p:
    browser = p.chromium.launch()
    page = browser.new_page(viewport={"width": 1280, "height": 720})
    for text, options, expected in CASES:
        items = "".join(f"<div style='border:2px solid #999;margin:14px;padding:18px'>{html.escape(o)}</div>" for o in options)
        page.set_content(f"<body style='font:32px sans-serif;padding:40px'><h1>{html.escape(text)}</h1>{items}</body>")
        try:
            r = pipeline.analyze(base64.b64encode(page.screenshot(type="jpeg", quality=85)).decode())
        except PipelineError as e:
            print("ERROR", e)
            continue
        ok = r.get("answer_indices") == expected
        passed += ok
        print("PASS" if ok else "FAIL", f"{r['ms']} ms", r["status"], r.get("answer_indices"), r.get("confidence"), text)
    browser.close()
print(f"{passed}/{len(CASES)} correct")
