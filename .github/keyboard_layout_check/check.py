"""Record the keydown `key` each OS keyboard layout gives each browser."""

import json
import logging
import os
import shutil
import sys
import tempfile
import threading
import time
from http.server import BaseHTTPRequestHandler
from http.server import ThreadingHTTPServer

CHARACTERS = "\u066a\u2212\u03c0\u00d7\u00f7:\u00b7\u221a\u2260\u2264\u2265\u03b8"

logger = logging.getLogger(__name__)

FIREFOX_PREFS = """
user_pref("browser.shell.checkDefaultBrowser", false);
user_pref("browser.startup.homepage_override.mstone", "ignore");
user_pref("browser.aboutwelcome.enabled", false);
user_pref("datareporting.policy.dataSubmissionEnabled", false);
user_pref("toolkit.telemetry.reportingpolicy.firstRun", false);
user_pref("browser.startup.firstrunSkipsHomepage", true);
user_pref("ui.key.menuAccessKeyFocuses", false);
"""


def write_firefox_prefs(profile):
    with open(os.path.join(profile, "user.js"), "w") as f:
        f.write(FIREFOX_PREFS)


PAGE = """<!doctype html>
<meta charset="utf-8">
<title>keyboard layout check</title>
<style>html, body, textarea { margin: 0; width: 100%; height: 100%; font-size: 32px; }</style>
<textarea id="field" autofocus></textarea>
<script>
  const field = document.getElementById('field');
  let queue = Promise.resolve();
  function post(path, body) {
    queue = queue.then(() => fetch(path, { method: 'POST', body: JSON.stringify(body) })).catch(() => {});
  }
  field.addEventListener('keydown', event => {
    event.preventDefault();
    post('/event', {
      key: event.key,
      code: event.code,
      shiftKey: event.shiftKey,
      ctrlKey: event.ctrlKey,
      altKey: event.altKey,
      metaKey: event.metaKey,
      altGraph: event.getModifierState('AltGraph'),
    });
  });
  setInterval(() => {
    field.focus();
    post('/focus', { focused: document.hasFocus() && document.activeElement === field });
  }, 250);
</script>
"""


class Recorder:
    def __init__(self):
        self.lock = threading.Lock()
        self.events = []
        self.focused = False
        self.focus_seen_at = 0.0

    def handler(self):
        recorder = self

        class Handler(BaseHTTPRequestHandler):
            def do_GET(self):
                body = PAGE.encode()
                self.send_response(200)
                self.send_header("Content-Type", "text/html; charset=utf-8")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)

            def do_POST(self):
                data = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
                with recorder.lock:
                    if self.path == "/event":
                        recorder.events.append(data)
                    else:
                        recorder.focused = data["focused"]
                        recorder.focus_seen_at = time.monotonic()
                self.send_response(204)
                self.end_headers()

            def log_message(self, *args):
                pass

        return Handler

    def count(self):
        with self.lock:
            return len(self.events)

    def since(self, mark):
        with self.lock:
            return list(self.events[mark:])

    def is_focused(self):
        with self.lock:
            return self.focused and time.monotonic() - self.focus_seen_at < 1


def wait_for(predicate, timeout):
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if predicate():
            return True
        time.sleep(0.2)
    return False


def focus_page(driver, recorder, browser):
    for attempt in range(6):
        if wait_for(recorder.is_focused, 5):
            return True
        driver.activate(browser)
        if attempt % 2:
            driver.click_center()
    return False


def run_batch(driver, recorder, keys, modifiers):
    mark = recorder.count()
    driver.press_all(keys, modifiers)
    escaped = wait_for(
        lambda: any(e["code"] == "Escape" for e in recorder.since(mark)), 20
    )
    sent = {driver.code_name(key) for key in keys}
    events = [e for e in recorder.since(mark) if e["code"] in sent]
    return escaped, events


def check(driver, out_dir):
    recorder = Recorder()
    server = ThreadingHTTPServer(("127.0.0.1", 0), recorder.handler())
    threading.Thread(target=server.serve_forever, daemon=True).start()
    url = f"http://127.0.0.1:{server.server_port}/"
    results = []
    layouts = driver.layouts()
    logger.info("Layouts: %s", ", ".join(name for name, _ in layouts))
    for browser in driver.browsers():
        if not browser.available():
            results.append({"browser": browser.name, "error": "not installed"})
            continue
        profile = tempfile.mkdtemp()
        app = browser.launch(url, profile)
        try:
            if not focus_page(driver, recorder, browser):
                results.append(
                    {"browser": browser.name, "error": "page never had focus"}
                )
                continue
            for layout_name, layout_id in layouts:
                active = driver.select_layout(layout_id)
                focus_page(driver, recorder, browser)
                for state, modifiers in driver.states:
                    focus_page(driver, recorder, browser)
                    escaped, events = run_batch(
                        driver, recorder, driver.keys, modifiers
                    )
                    results.append(
                        {
                            "browser": browser.name,
                            "layout": layout_name,
                            "layout_id": layout_id,
                            "active_layout": active,
                            "state": state,
                            "complete": escaped,
                            "events": events,
                        }
                    )
                    logger.info(
                        "%s %s %s: %d keydowns%s active=%s",
                        browser.name,
                        layout_name,
                        state,
                        len(events),
                        "" if escaped else " (no Escape seen)",
                        active,
                    )
        finally:
            browser.close(app)
            shutil.rmtree(profile, ignore_errors=True)
    server.shutdown()
    with open(os.path.join(out_dir, "events.json"), "w", encoding="utf-8") as f:
        json.dump(results, f, ensure_ascii=False, indent=1)
    summary = summarize(driver, results)
    with open(os.path.join(out_dir, "summary.md"), "w", encoding="utf-8") as f:
        f.write(summary)
    sys.stdout.write(summary)


def summarize(driver, results):
    title = f"## {driver.platform}: keydown `key` per layout and browser"
    header = (
        "| Layout | Browser | Layout active | Keydowns | "
        + " | ".join(CHARACTERS)
        + " |"
    )
    lines = [
        title,
        "",
        "Each cell: the keys that reported the character. `!AltGraph`: "
        "AltGr held but `getModifierState('AltGraph')` false.",
        "",
        header,
        "|" + " --- |" * (4 + len(CHARACTERS)),
    ]
    errors = [r for r in results if "error" in r]
    rows = {}
    for result in results:
        if "error" in result:
            continue
        row = rows.setdefault(
            (result["layout"], result["browser"]),
            {
                "active": set(),
                "keydowns": 0,
                "incomplete": False,
                "cells": {c: [] for c in CHARACTERS},
            },
        )
        row["active"].add(str(result["active_layout"]))
        row["keydowns"] += len(result["events"])
        row["incomplete"] |= not result["complete"]
        for event in result["events"]:
            if event["key"] in row["cells"]:
                press = f"{result['state']}+{event['code']}".removeprefix("none+")
                if "AltGr" in result["state"] and not event["altGraph"]:
                    press += " !AltGraph"
                row["cells"][event["key"]].append(press)
    for (layout, browser), row in rows.items():
        keydowns = str(row["keydowns"]) + (" (incomplete)" if row["incomplete"] else "")
        expected = len(driver.keys) * len(driver.states)
        cells = [", ".join(row["cells"][c]) for c in CHARACTERS]
        lines.append(
            f"| {layout} | {browser} | {' '.join(sorted(row['active']))} "
            f"| {keydowns}/{expected} | " + " | ".join(cells) + " |"
        )
    for error in errors:
        lines.append(f"\n- {error['browser']}: {error['error']}")
    return "\n".join(lines) + "\n"


def main(driver_class):
    logging.basicConfig(level=logging.INFO, format="%(message)s")
    out_dir = sys.argv[1]
    os.makedirs(out_dir, exist_ok=True)
    check(driver_class(), out_dir)
