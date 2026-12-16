import glob
import os
import subprocess
import urllib.request


def run(cmd):
    print(f"$ {cmd}", flush=True)
    r = subprocess.run(cmd, shell=True, capture_output=True, text=True)
    print(r.stdout, r.stderr, flush=True)


print("WEBVIEW2 env in this shell:", {k: v for k, v in os.environ.items() if "WEBVIEW2" in k})
run(
    "powershell -NoProfile -Command \"Get-CimInstance Win32_Process | "
    "Where-Object { $_.Name -in 'msedgewebview2.exe','KolibriApp.exe' } | "
    "ForEach-Object { '{0} ppid={1} {2}' -f $_.ProcessId, $_.ParentProcessId, $_.CommandLine }\""
)
run("netstat -ano -p tcp | findstr LISTENING")
for path in ("/json/version", "/json/list"):
    try:
        with urllib.request.urlopen(f"http://127.0.0.1:9222{path}", timeout=5) as r:
            print(path, r.status, r.read()[:2000], flush=True)
    except Exception as e:
        print(path, "ERROR", repr(e), flush=True)
run("reg query HKLM\\SOFTWARE\\Policies\\Microsoft\\Edge /s")
run("reg query HKCU\\SOFTWARE\\Policies\\Microsoft\\Edge /s")
run("reg query \"HKLM\\SOFTWARE\\Policies\\Microsoft\\Edge\\WebView2\" /s")
run("reg query \"HKCU\\Software\\Policies\\Microsoft\\Edge\\WebView2\" /s")
run("reg query \"HKLM\\SOFTWARE\\WOW6432Node\\Microsoft\\EdgeUpdate\\Clients\\{F3017226-FE2A-4295-8BDF-00C3A9A7E4C5}\"")
local = os.environ.get("LOCALAPPDATA", "")
for p in glob.glob(os.path.join(local, "**", "DevToolsActivePort"), recursive=True):
    print("DevToolsActivePort:", p, open(p).read(), flush=True)
for p in glob.glob(os.path.join(local, "*", "EBWebView")):
    print("EBWebView dir:", p, flush=True)
    ls = os.path.join(p, "Local State")
    print("  Local State exists:", os.path.exists(ls))
