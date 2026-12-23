#!/usr/bin/env python3
"""Install OpenTubeX on the emulator, open it, and photograph every screen it can reach.
Writes PNGs and uiautomator XMLs to shots/, and a running log to otx-log.txt.
Nothing here decides what is 'right'; it only records what the app shows."""
import os, re, subprocess, sys, time
import xml.etree.ElementTree as ET

PKG = "org.opentubex.app"
APK = "/tmp/otx.apk"
OUT = "shots"
os.makedirs(OUT, exist_ok=True)
LOG = open("otx-log.txt", "a")

def log(*a):
    s = " ".join(str(x) for x in a)
    print(s, flush=True)
    LOG.write(s + "\n"); LOG.flush()

def sh(cmd, timeout=180):
    try:
        r = subprocess.run(cmd, shell=True, capture_output=True, text=True, timeout=timeout)
        return (r.stdout or "") + (("\n[stderr] " + r.stderr) if r.stderr.strip() else "")
    except subprocess.TimeoutExpired:
        log("TIMEOUT", cmd)
        return ""

def adb(cmd, timeout=180):
    return sh("adb " + cmd, timeout)

def shot(name):
    p = os.path.join(OUT, name + ".png")
    with open(p, "wb") as f:
        subprocess.run("adb exec-out screencap -p", shell=True, stdout=f, timeout=180)
    log("shot", name, os.path.getsize(p) if os.path.exists(p) else "MISSING")

def parse(path):
    try:
        root = ET.parse(path).getroot()
    except Exception as e:
        log("xml parse failed", path, e)
        return []
    out = []
    for n in root.iter("node"):
        m = re.findall(r"\d+", n.get("bounds") or "")
        if len(m) != 4:
            continue
        x1, y1, x2, y2 = map(int, m)
        out.append(dict(text=n.get("text", ""), desc=n.get("content-desc", ""),
                        cls=n.get("class", ""), pkg=n.get("package", ""),
                        clickable=n.get("clickable") == "true",
                        scrollable=n.get("scrollable") == "true",
                        cx=(x1 + x2) // 2, cy=(y1 + y2) // 2, x1=x1, y1=y1, x2=x2, y2=y2))
    return out

def dump(name):
    adb("shell uiautomator dump /sdcard/ui.xml")
    adb("pull /sdcard/ui.xml %s/%s.xml" % (OUT, name))
    return parse("%s/%s.xml" % (OUT, name))

def show(nodes, label):
    log("--- nodes %s (%d)" % (label, len(nodes)))
    for i, n in enumerate(nodes):
        if n["text"] or n["desc"] or n["clickable"]:
            log("  [%d] text=%r desc=%r cls=%s click=%s c=(%d,%d)" % (
                i, n["text"][:50], n["desc"][:50], n["cls"].split(".")[-1], n["clickable"], n["cx"], n["cy"]))

def find(nodes, pat, clickable_only=True):
    r = re.compile(pat, re.I)
    return [n for n in nodes
            if (not clickable_only or n["clickable"]) and (r.search(n["text"]) or r.search(n["desc"]))]

def tap(n, label=""):
    log("tap", label, "at", n["cx"], n["cy"], "text=%r desc=%r" % (n["text"][:30], n["desc"][:30]))
    adb("shell input tap %d %d" % (n["cx"], n["cy"]))

def tapxy(x, y, label=""):
    log("tapxy", label, x, y)
    adb("shell input tap %d %d" % (x, y))

def back(n=1):
    for _ in range(n):
        adb("shell input keyevent 4"); time.sleep(1.5)

def main():
    adb("wait-for-device", timeout=300)
    for s in ("window_animation_scale", "transition_animation_scale", "animator_duration_scale"):
        adb("shell settings put global %s 0" % s)
    size = adb("shell wm size")
    log("wm size:", size.strip())
    m = re.search(r"(\d+)x(\d+)", size)
    W, H = (int(m.group(1)), int(m.group(2))) if m else (1080, 2340)
    log("screen %dx%d" % (W, H))

    log("install:", adb("install -r -g " + APK, timeout=300))
    log("version:", adb("shell dumpsys package %s | grep -E 'versionName|versionCode' | head -4" % PKG))
    log("webview:", adb("shell dumpsys webviewupdate | grep -iE 'Current WebView package|versionName' | head -4"))
    act = adb("shell cmd package resolve-activity --brief %s" % PKG).strip().splitlines()[-1].strip()
    log("activity:", act)
    adb("logcat -c")
    log("start:", adb('shell am start -W -n %s' % act))
    time.sleep(15)
    shot("00-first-screen")
    nodes = dump("00-first-screen"); show(nodes, "00-first-screen")

    # opentubex refuses to run on an old system webview; record that instead of guessing
    old = find(nodes, r"webview.*(old|update|outdated)", clickable_only=False)
    if old:
        log("WEBVIEW TOO OLD for opentubex:", old[0]["text"][:120])
        log("webview state:", adb("shell dumpsys webviewupdate | grep -iE 'Current WebView package|versionName|valid' | head -6"))

    # an onboarding sheet, if the app shows one
    for pat in (r"accept|agree|continue|get started|i understand|skip|done|ok|next|allow"):
        hits = find(nodes, pat)
        if hits:
            tap(hits[0], "onboarding")
            time.sleep(4)
            shot("01-after-onboarding")
            nodes = dump("01-after-onboarding"); show(nodes, "01-after-onboarding")
            break

    # the bottom bar: clickable nodes in the lowest band, left to right
    bar = [n for n in nodes if n["clickable"] and n["cy"] > H * 0.86]
    bar.sort(key=lambda n: n["cx"])
    log("bottom bar candidates:", [(n["cx"], n["cy"], n["desc"] or n["text"]) for n in bar])
    tabs = []
    for i, n in enumerate(bar):
        tap(n, "tab%d" % i)
        time.sleep(5)
        shot("1%d-tab%d" % (i, i))
        dump("1%d-tab%d" % (i, i))
        tabs.append(i)
    if not bar:
        log("no text nodes in the bottom bar: treating the UI as opaque and tapping a five-way bar by position")
        for i in range(5):
            x = int(W * (i + 0.5) / 5); y = H - int(H * 0.03)
            tapxy(x, y, "opaque-tab%d" % i)
            time.sleep(5)
            shot("2%d-opaque-tab%d" % (i, i))

    # search: an icon in the top bar, or a tab
    nodes = dump("20-after-tabs")
    hits = find(nodes, r"search|بحث")
    if hits:
        tap(hits[0], "search")
        time.sleep(4)
        shot("30-search-empty")
        nodes = dump("30-search-empty"); show(nodes, "30-search-empty")
        adb('shell input text "lofi"')
        time.sleep(2)
        adb("shell input keyevent 66")
        time.sleep(8)
        shot("31-search-results")
        nodes = dump("31-search-results"); show(nodes, "31-search-results")
        # the first result opens the player
        cards = [n for n in nodes if n["clickable"] and n["cy"] > H * 0.2 and n["cy"] < H * 0.8
                 and n["x1"] < W * 0.5]
        if cards:
            tap(cards[0], "first-result")
            time.sleep(15)
            shot("32-player")
            nodes = dump("32-player"); show(nodes, "32-player")
            time.sleep(5)
            shot("33-player-later")
            back(2)
        else:
            log("no result card found to open the player")

    # settings
    nodes = dump("40-before-settings")
    hits = find(nodes, r"settings|more|menu|إعدادات")
    if hits:
        tap(hits[0], "settings")
        time.sleep(4)
        shot("41-settings")
        nodes = dump("41-settings"); show(nodes, "41-settings")
        adb("shell input swipe %d %d %d %d 300" % (W // 2, int(H * 0.8), W // 2, int(H * 0.3)))
        time.sleep(2)
        shot("42-settings-scrolled")
        dump("42-settings-scrolled")
    else:
        log("no settings entry found in the current screen")

    log("logcat lines:", adb("logcat -d | wc -l"))
    with open("shots/logcat.txt", "w") as f:
        f.write(adb("logcat -d", timeout=120))
    log("done")

if __name__ == "__main__":
    main()
