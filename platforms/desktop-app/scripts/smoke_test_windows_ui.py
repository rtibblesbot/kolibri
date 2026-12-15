import ctypes
import glob
import json
import locale
import logging
import os
import subprocess
import time
import urllib.request
from urllib.parse import urlparse

from PIL import ImageGrab
from playwright.sync_api import sync_playwright

logger = logging.getLogger(__name__)

APP_EXE = r"C:\Program Files\Kolibri\KolibriApp.exe"
LOG_DIR = r"C:\ProgramData\kolibri\logs"
SERVER_LOG = "kolibri-app-server.txt"
CDP_PORT = 9222
CDP_URL = f"http://127.0.0.1:{CDP_PORT}"
STARTUP_TIMEOUT = 120  # seconds
SCREENSHOT_PATH = os.environ.get("SCREENSHOT_PATH", "screenshot.png")
CURRENT_USER = f"{os.environ['USERDOMAIN']}\\{os.environ['USERNAME']}"
UI_LOG_ERRORS = (
    "Native ShowPrintUI failed",
    "Failed to register kolibriBridge script handler",
    "Shell_NotifyIcon NIM_ADD failed",
    "Failed to show notification",
    # Begins every exception wxPython prints from an event handler.
    "Traceback (most recent call last):",
)


def check(condition, message):
    if not condition:
        raise AssertionError(message)


def wait_until(probe, what, interval=1):
    deadline = time.monotonic() + STARTUP_TIMEOUT
    while time.monotonic() < deadline:
        result = probe()
        if result:
            return result
        time.sleep(interval)
    raise TimeoutError(f"{what} within {STARTUP_TIMEOUT}s")


def ui_log_paths():
    return [
        path
        for path in glob.glob(os.path.join(LOG_DIR, "kolibri-app-*.txt"))
        if os.path.basename(path) != SERVER_LOG
    ]


def ui_log_sizes():
    return {path: os.path.getsize(path) for path in ui_log_paths()}


def read_ui_log_since(sizes):
    text = ""
    for path in ui_log_paths():
        with open(path, encoding="utf-8", errors="replace") as f:
            f.seek(sizes.get(path, 0))
            text += f.read()
    return text


def user_webview_running():
    output = subprocess.run(
        [
            "tasklist",
            "/NH",
            "/FI",
            f"USERNAME eq {CURRENT_USER}",
            "/FI",
            "IMAGENAME eq msedgewebview2.exe",
        ],
        capture_output=True,
        text=True,
        check=True,
    ).stdout
    return "msedgewebview2.exe" in output.lower()


def stop_user_app():
    # taskkill exits non-zero when no process matches.
    subprocess.run(
        [
            "taskkill",
            "/F",
            "/T",
            "/FI",
            f"USERNAME eq {CURRENT_USER}",
            "/IM",
            "KolibriApp.exe",
        ],
        check=False,
    )
    wait_until(
        lambda: not user_webview_running(),
        "msedgewebview2.exe did not exit",
    )


def start_app():
    env = os.environ.copy()
    env["WEBVIEW2_ADDITIONAL_BROWSER_ARGUMENTS"] = f"--remote-debugging-port={CDP_PORT}"
    return subprocess.Popen([APP_EXE], env=env)


def cdp_ready(process):
    ret = process.poll()
    if ret is not None:
        raise RuntimeError(f"KolibriApp.exe exited with code {ret}")
    # The browser serves DevTools before WebView2 creates the page target, and
    # Playwright's sync Browser.contexts does not pick up pages created after
    # connect_over_cdp while the script polls.
    try:
        return any(target["type"] == "page" for target in cdp_targets())
    except OSError:
        return False


def cdp_targets():
    with urllib.request.urlopen(f"{CDP_URL}/json/list", timeout=5) as response:
        return json.load(response)


def cdp_target_urls():
    return [target["url"] for target in cdp_targets()]


# Chromium's print preview is the WebUI page chrome://print (edge://print in
# Edge), which DevTools lists as a target while it is open.
def print_preview_url():
    return next((url for url in cdp_target_urls() if "://print" in url), None)


def first_page(browser):
    pages = [page for context in browser.contexts for page in context.pages]
    return pages[0] if pages else None


def is_kolibri_url(url):
    parsed = urlparse(url)
    return parsed.scheme == "http" and parsed.hostname in ("localhost", "127.0.0.1")


def windows_display_language():
    lcid = ctypes.windll.kernel32.GetUserDefaultUILanguage()
    return locale.windows_locale[lcid].replace("_", "-")


def webview_browser_command_line():
    # The browser process is the msedgewebview2.exe with no --type= switch.
    query = (
        "Get-CimInstance Win32_Process -Filter \"Name = 'msedgewebview2.exe'\" | "
        "Where-Object { $_.CommandLine -like "
        f"'*--remote-debugging-port={CDP_PORT}*' -and "
        "$_.CommandLine -notlike '*--type=*' } | "
        "Select-Object -ExpandProperty CommandLine"
    )
    return subprocess.run(
        ["powershell", "-NoProfile", "-Command", query],
        capture_output=True,
        text=True,
        check=True,
    ).stdout.strip()


def first_language_tag(accept_language):
    return accept_language.split(",")[0].split(";")[0].strip()


def check_page(page):
    page.wait_for_url(is_kolibri_url, timeout=STARTUP_TIMEOUT * 1000)
    page.wait_for_function("document.readyState === 'complete'")
    logger.info("Page URL: %s", page.url)

    bridge_type = page.evaluate("typeof window.kolibriBridge?.postMessage")
    print_source = page.evaluate("window.print.toString()")
    logger.info("typeof kolibriBridge.postMessage: %s", bridge_type)
    logger.info("window.print: %s", print_source)
    check(bridge_type == "function", "window.kolibriBridge.postMessage is missing")
    check("kolibriBridge" in print_source, "window.print is not the bridge override")

    display_language = windows_display_language()
    expected = display_language.lower()
    navigator_language = page.evaluate("navigator.language")
    logger.info("Windows display language: %s", display_language)
    logger.info("navigator.language: %s", navigator_language)
    logger.info("navigator.languages: %s", page.evaluate("navigator.languages"))
    command_line = webview_browser_command_line()
    logger.info("msedgewebview2.exe browser command line: %s", command_line)
    check(
        f"--lang={expected}" in command_line.lower(),
        f"WebView2 was not started with --lang={display_language}",
    )
    check(
        navigator_language.lower() == expected,
        f"navigator.language {navigator_language!r} is not {display_language!r}",
    )

    response = page.reload()
    accept_language = response.request.all_headers().get("accept-language", "")
    logger.info("accept-language: %s", accept_language)
    check(
        first_language_tag(accept_language).lower() == expected,
        f"accept-language {accept_language!r} does not start with {display_language!r}",
    )

    page.evaluate("window.print()")
    try:
        logger.info(
            "Print preview: %s", wait_until(print_preview_url, "No print preview")
        )
    finally:
        logger.info("DevTools targets: %s", cdp_target_urls())


def run_smoke_test():
    stop_user_app()
    log_sizes = ui_log_sizes()
    process = start_app()
    try:
        wait_until(lambda: cdp_ready(process), "No WebView2 DevTools page", 2)
        with sync_playwright() as p:
            browser = p.chromium.connect_over_cdp(CDP_URL)
            check_page(
                wait_until(lambda: first_page(browser), "WebView2 opened no page")
            )
        ui_log = read_ui_log_since(log_sizes)
        errors = [
            line
            for line in ui_log.splitlines()
            if any(e in line for e in UI_LOG_ERRORS)
        ]
        check(not errors, "UI log has errors:\n" + "\n".join(errors))
    except Exception:
        logger.info("=== UI log since restart ===\n%s", read_ui_log_since(log_sizes))
        raise
    finally:
        try:
            ImageGrab.grab().save(SCREENSHOT_PATH)
            logger.info("Desktop capture saved to %s", SCREENSHOT_PATH)
        except Exception:
            logger.exception("Desktop capture failed")


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO, format="%(message)s")
    run_smoke_test()
