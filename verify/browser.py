import json
import pathlib
import subprocess
import sys
import time
import traceback

from playwright.sync_api import sync_playwright

URLS = dict(line.split(" ", 1) for line in open("served").read().splitlines())
WEB, ZIP = URLS["8000"], URLS["8001"]
failed = []


def shell(code, *prefix):
    prefix = prefix or ("ac", "run", TARGET, "--", "kolibri", "manage")
    out = subprocess.run([*prefix, "shell", "-c", code], capture_output=True, text=True)
    if out.returncode:
        raise RuntimeError(out.stderr[-2000:])
    return out.stdout.strip().splitlines()[-1]


def check(name, function, page):
    try:
        print(f"EVIDENCE PASS {name}: {function(page)}", flush=True)
    except Exception:
        failed.append(name)
        print(f"EVIDENCE FAIL {name} at {page.url}", flush=True)
        traceback.print_exc()
        print(page.locator("body").aria_snapshot()[:4000], flush=True)


def sign_in(page):
    page.goto(WEB)
    page.get_by_label("Username").fill("admin")
    page.get_by_role("button", name="Next").click()
    page.get_by_label("Password").fill("admin")
    page.get_by_role("button", name="Sign in").click()
    page.wait_for_url(lambda url: "/auth/" not in url, timeout=60000)
    return page.url


def node(page, kind):
    found = page.request.get(f"{WEB}/api/content/contentnode/?kind={kind}&max_results=5").json()
    found = found.get("results", found) if isinstance(found, dict) else found
    return next(n for n in found if n["available"])


def html5(page):
    n = node(page, "html5")
    page.goto(f"{WEB}/en/learn/#/topics/c/{n['id']}")
    deadline = time.time() + 90
    while time.time() < deadline:
        for frame in page.frames:
            if frame.url.startswith(ZIP):
                size = frame.evaluate("document.body ? document.body.innerHTML.length : 0")
                inner = [f.url for f in frame.child_frames]
                if size and inner and all(f.evaluate("document.body.innerHTML.length") for f in frame.child_frames):
                    return f"{n['title']!r} in {frame.url[:80]} holding {inner[0][:120]}"
        page.wait_for_timeout(1000)
    raise AssertionError([f.url for f in page.frames])


def video(page):
    n = node(page, "video")
    page.goto(f"{WEB}/en/learn/#/topics/c/{n['id']}")
    element = page.locator("video").first
    element.wait_for(state="attached", timeout=60000)
    element.evaluate("v => { v.muted = true; return v.play() }")
    page.wait_for_function("document.querySelector('video').currentTime > 2", timeout=60000)
    return f"{n['title']!r} played past 2 s"


def live_reload(page):
    page.goto(f"{WEB}/en/auth/")
    page.get_by_role("button", name="Next").wait_for(timeout=60000)
    source = pathlib.Path("kolibri/plugins/user_auth/frontend/views/SignInPage/index.vue")
    text = source.read_text()
    assert ":text=\"$tr('nextLabel')\"" in text
    source.write_text(text.replace(":text=\"$tr('nextLabel')\"", 'text="Reloaded by the watcher"'))
    try:
        start = time.time()
        page.get_by_role("button", name="Reloaded by the watcher").wait_for(timeout=240000)
        return f"the open page showed the edit after {time.time() - start:.0f} s, with no navigation"
    finally:
        source.write_text(text)


def lod(page):
    learner = json.loads(shell(
        "import json; from kolibri.core.auth.models import FacilityUser; "
        "u = FacilityUser.objects.filter(roles__isnull=True, devicepermissions__isnull=True).first(); "
        "print(json.dumps([u.id, u.username]))"
    ))
    go = page.get_by_role("button", name="Continue")
    page.goto(URLS["lod:8081"])
    page.get_by_text("Group learning").click()
    go.click()
    page.wait_for_url(lambda url: "language" in url)
    go.click()
    page.get_by_role("textbox").first.fill("lod")
    go.click()
    page.get_by_text("Learn-only device", exact=True).click()
    go.click()
    page.get_by_text("Import one or more existing user accounts from an existing facility").click()
    go.click()
    page.get_by_role("button", name="Add new device").click()
    page.get_by_label("Full network address").fill("http://web:8000")
    page.get_by_label("Name", exact=True).fill("web")
    page.get_by_role("button", name="Add", exact=True).click()
    dialog = page.get_by_role("dialog")
    dialog.get_by_text("http://web:8000").wait_for(timeout=60000)
    dialog.get_by_role("radio").first.check(force=True)
    dialog.get_by_role("button", name="Continue").click()
    page.get_by_label("Username").wait_for(timeout=60000)
    page.get_by_label("Username").fill(learner[1])
    page.get_by_role("button", name="Import").click()
    page.get_by_role("button", name="Finish").click(timeout=180000)
    page.wait_for_url(lambda url: "/setup" not in url, timeout=180000)
    shell(f"from kolibri.core.auth.models import FacilityUser; u = FacilityUser.objects.get(id='{learner[0]}'); "
          "u.full_name = 'Renamed on web'; u.save(); print('saved')")
    name = subprocess.check_output(["docker", "ps", "--format", "{{.Names}}"], text=True)
    container = next(n for n in name.split() if "lod" in n)
    ask = ("docker", "exec", container, "python", "-m", "kolibri", "manage")
    read = f"from kolibri.core.auth.models import FacilityUser; print(FacilityUser.objects.get(id='{learner[0]}').full_name)"
    start = time.time()
    while shell(read, *ask) != "Renamed on web":
        assert time.time() - start < 420, "lod never synced the new name"
        time.sleep(10)
    return f"set up with {learner[1]!r} at {page.url}; a rename on web reached it after {time.time() - start:.0f} s"


def csv_export(page):
    token = next(c["value"] for c in page.context.cookies() if c["name"] == "kolibri_csrftoken")
    headers = {"X-CSRFToken": token}
    facility = page.request.get(f"{WEB}/api/auth/facility/").json()[0]["id"]
    job = page.request.post(f"{WEB}/api/tasks/tasks/", headers=headers, data={
        "type": "kolibri.core.auth.tasks.exportuserstocsv", "facility": facility, "locale": "en"}).json()
    for _ in range(60):
        state = page.request.get(f"{WEB}/api/tasks/tasks/{job['id']}/").json()
        if state["status"] in ("COMPLETED", "FAILED"):
            break
        time.sleep(2)
    assert state["status"] == "COMPLETED", state
    listed = subprocess.check_output(
        ["ac", "run", "server", "--", "curl", "--noproxy", "*", "-s", "http://gcs:4443/storage/v1/b/kolibri/o"], text=True)
    names = [item["name"] for item in json.loads(listed)["items"]]
    assert any(n.endswith(".csv") for n in names), names
    return names


TARGET = sys.argv[1]
CHECKS = {"web": [sign_in, html5, live_reload, lod], "server": [sign_in, video, html5, csv_export]}[TARGET]
with sync_playwright() as p:
    browser = p.chromium.launch(channel="chrome")
    signed_in = browser.new_context().new_page()
    for each in CHECKS:
        page = browser.new_context().new_page() if each in (live_reload, lod) else signed_in
        page.set_default_timeout(45000)
        check(each.__name__, each, page)
sys.exit(bool(failed))
