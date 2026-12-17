"""Real browser, real server, real dashboard. Screen share = a canvas; Claude = a fake."""
import base64
import os
import threading

import pytest
from playwright.sync_api import expect, sync_playwright

from copilot.pipeline import Pipeline
from copilot.server import make_server
from tests.fakes import FakeClient, answer, question

FAKE_SHARE = """
const c = document.createElement('canvas'); c.width = 1280; c.height = 720;
const x = c.getContext('2d');
window.screen_ = (q, opts, timer = 30) => { window.s = {q, opts, timer}; };
window.screen_('Join at menti.com', []);
setInterval(() => {
  x.fillStyle = '#fff'; x.fillRect(0, 0, 1280, 720); x.fillStyle = '#111';
  x.font = 'bold 48px sans-serif'; x.fillText(s.q, 80, 120);
  x.font = '36px sans-serif';
  s.opts.forEach((o, i) => { x.strokeRect(80, 200 + i*110, 1100, 80); x.fillText(o, 110, 252 + i*110); });
  x.fillText(String(s.timer), 1190, 60);
}, 100);
navigator.mediaDevices.getDisplayMedia = async () => c.captureStream(10);
"""


@pytest.fixture
def app():
    fake = FakeClient()
    server = make_server(Pipeline(fake), 0)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    with sync_playwright() as p:
        browser = p.chromium.launch()
        page = browser.new_page(viewport={"width": 440, "height": 800})
        errors = []
        page.on("pageerror", lambda e: errors.append(str(e)))
        page.add_init_script(FAKE_SHARE)
        page.goto(f"http://127.0.0.1:{server.server_address[1]}")
        yield page, fake
        assert not errors
        browser.close()
    server.shutdown()


def show(page, q, opts, timer=30):
    page.evaluate("([q, o, t]) => screen_(q, o, t)", [q, opts, timer])
    page.wait_for_timeout(1600)


def test_full_flow(app):
    page, fake = app
    status = page.locator("#status")
    page.click("#share")
    show(page, "Which planet is largest?", ["Mars", "Jupiter", "Venus"])
    expect(status).to_have_text("Screen ready. Press Analyze.")
    assert fake.calls == []  # detection alone sends nothing

    fake.replies += [question("Which planet is largest?", ("Mars", "Jupiter", "Venus")),
                     answer((1,), "High", "Jupiter is the largest planet.")]
    page.click("#analyze")
    expect(page.locator("#answer")).to_have_text("B. Jupiter")
    expect(page.locator("#confidence")).to_have_text("High confidence")
    expect(page.locator("#confirm")).to_be_disabled()
    assert page.locator("#options input:checked").count() == 0  # nothing pre-selected
    page.keyboard.press("2")
    page.click("#confirm")
    expect(page.locator("#confirmed")).to_have_text("Now tap B in the quiz.")
    if os.getenv("SHOT"):
        page.screenshot(path=os.environ["SHOT"], full_page=True)

    show(page, "Which planet is largest?", ["Mars", "Jupiter", "Venus"], timer=17)
    expect(status).to_have_text("Ready")  # countdown alone is not a new question

    show(page, "Which of these are prime numbers?", ["2", "3", "4"])
    expect(status).to_have_text("Screen changed. Press Analyze.")
    expect(page.locator("#confirm")).to_be_disabled()
    assert len(fake.calls) == 2

    fake.replies += [question("Which of these are prime numbers?", ("2", "3", "4"), "multiple"), answer((0, 1))]
    page.click("#analyze")
    expect(page.locator("#answer")).to_have_text("A. 2 + B. 3")
    assert page.locator("#options input[type=checkbox]").count() == 3


def test_unreadable_then_recovery_and_xss(app):
    page, fake = app
    page.click("#share")
    show(page, "blurred", ["?", "??"])
    fake.replies += [question(status="unreadable")]
    page.click("#analyze")
    expect(page.locator("#notice")).to_contain_text("not clearly readable")
    expect(page.locator("#result")).to_be_hidden()

    nasty = "<img src=x onerror=alert(1)>"
    fake.replies += [question(nasty, ("True", "False"), "true_false"), answer((0,), "Low")]
    show(page, "Sky is blue?", ["True", "False"])
    page.click("#analyze")
    expect(page.locator("#question")).to_have_text(nasty)
    assert page.locator("#result img").count() == 0


def test_screen_changes_while_waiting(app):
    page, fake = app
    page.click("#share")
    show(page, "First question here?", ["Alpha", "Beta"])
    page.evaluate("""() => { const f = window.fetch; window.fetch = async (...a) => {
        const r = await f(...a); await new Promise(done => setTimeout(done, 2500)); return r; }; }""")
    fake.replies += [question("First question here?", ("Alpha", "Beta")), answer()]
    page.click("#analyze")
    show(page, "A completely different second question?", ["Gamma ray", "Delta wave"])
    expect(page.locator("#status")).to_have_text("Screen changed. Press Analyze.", timeout=8000)
    page.keyboard.press("1")
    expect(page.locator("#confirm")).to_be_disabled()


def test_second_press_rechecks(app):
    page, fake = app
    page.click("#share")
    show(page, "Recheck me?", ["Yes", "No"])
    fake.replies += [question("Recheck me?", ("Yes", "No")), answer((0,)),
                     question("Recheck me?", ("Yes", "No")), answer((1,), "Low")]
    page.click("#analyze")
    expect(page.locator("#answer")).to_have_text("A. Yes")
    page.click("#analyze")
    expect(page.locator("#answer")).to_have_text("B. No")


def test_float_window(app):
    page, fake = app
    if not page.evaluate("!!window.documentPictureInPicture"):
        pytest.skip("No Document Picture-in-Picture in this browser")
    page.click("#share")
    show(page, "Floating question?", ["Yes", "No"])
    page.click("#float")
    page.wait_for_function("documentPictureInPicture.window?.document.querySelector('#dash')")
    fake.replies += [question("Floating question?", ("Yes", "No")), answer((0,))]
    page.evaluate("documentPictureInPicture.window.document.querySelector('#analyze').click()")
    page.wait_for_function(
        "documentPictureInPicture.window.document.querySelector('#answer').textContent === 'A. Yes'")
    page.evaluate("documentPictureInPicture.window.close()")
    expect(page.locator("#slot #dash")).to_be_visible()
