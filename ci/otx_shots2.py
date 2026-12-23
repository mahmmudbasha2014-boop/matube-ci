#!/usr/bin/env python3
"""Photograph the real OpenTubeX screens on the emulator, in light and dark mode.
Coordinates come from the first run's screenshot (1080x2340, pixel 5): bottom bar at y=0.928H,
top bar icons at y=0.094H, tabs at x = 0.107 / 0.304 / 0.500 / 0.696 / 0.892 of the width."""
import os, re, subprocess, time
import xml.etree.ElementTree as ET

PKG = "org.opentubex.app"
APK = "/tmp/otx.apk"
OUT = "shots"
os.makedirs(OUT, exist_ok=True)
LOG = open("otx-log.txt", "a")

def log(*a):
    s = " ".join(str(x) for x in a); print(s, flush=True); LOG.write(s + "\n"); LOG.flush()

def sh(cmd, timeout=200):
    try:
        r = subprocess.run(cmd, shell=True, capture_output=True, text=True, timeout=timeout)
        return (r.stdout or "") + (("\n[stderr] " + r.stderr) if r.stderr.strip() else "")
    except subprocess.TimeoutExpired:
        log("TIMEOUT", cmd); return ""

def adb(c, timeout=200): return sh("adb " + c, timeout)

def shot(n):
    p = os.path.join(OUT, n + ".png")
    with open(p, "wb") as f:
        subprocess.run("adb exec-out screencap -p", shell=True, stdout=f, timeout=200)
    log("shot", n, os.path.getsize(p) if os.path.exists(p) else "MISSING")

def dump(n):
    adb("shell uiautomator dump /sdcard/ui.xml"); adb("pull /sdcard/ui.xml %s/%s.xml" % (OUT, n))
    try: root = ET.parse("%s/%s.xml" % (OUT, n)).getroot()
    except Exception as e:
        log("xml failed", n, e); return []
    out = []
    for nd in root.iter("node"):
        m = re.findall(r"\d+", nd.get("bounds") or "")
        if len(m) != 4: continue
        x1, y1, x2, y2 = map(int, m)
        out.append(dict(text=nd.get("text", ""), desc=nd.get("content-desc", ""), cls=nd.get("class", ""),
                        clickable=nd.get("clickable") == "true", cx=(x1 + x2) // 2, cy=(y1 + y2) // 2))
    log("--- nodes %s (%d)" % (n, len(out)))
    for i, x in enumerate(out):
        if x["text"] or x["desc"]:
            log("  [%d] text=%r desc=%r cls=%s click=%s c=(%d,%d)" % (i, x["text"][:60], x["desc"][:40],
                                                                     x["cls"].split(".")[-1], x["clickable"], x["cx"], x["cy"]))
    return out

def tap(nodes, pat):
    r = re.compile(pat, re.I)
    for x in nodes:
        if x["clickable"] and (r.search(x["text"]) or r.search(x["desc"])):
            log("tap %r at %d,%d" % (x["text"][:30] or x["desc"][:30], x["cx"], x["cy"]))
            adb("shell input tap %d %d" % (x["cx"], x["cy"])); return True
    return False

def tapxy(fx, fy, label, W=1080, H=2340):
    x, y = int(W * fx), int(H * fy)
    log("tapxy", label, x, y); adb("shell input tap %d %d" % (x, y))

def main():
    adb("wait-for-device", timeout=300)
    for s in ("window_animation_scale", "transition_animation_scale", "animator_duration_scale"):
        adb("shell settings put global %s 0" % s)
    log("webview:", adb("shell dumpsys webviewupdate | grep -iE 'Current WebView package' | head -2"))
    log("install:", adb("install -r -g " + APK, timeout=400))
    adb("logcat -c")
    log("start:", adb('shell am start -W -n %s/.MainActivity' % PKG))
    time.sleep(10)
    nodes = dump("a-launch")
    shot("a-launch")

    # the welcome sheet: start fresh, not import
    if not tap(nodes, r"start fresh"):
        tapxy(0.5, 0.611, "start-fresh-fallback")
    time.sleep(8)
    nodes = dump("a2-wizard")
    shot("a2-wizard")
    # first run walks through a setup wizard (theme, region, landing page); skip it
    for step in range(4):
        if tap(nodes, r"^skip$"):
            time.sleep(6); break
        if tap(nodes, r"^next$"):
            time.sleep(4); nodes = dump("a3-wizard-next"); continue
        log("no skip/next button on step", step); break
    time.sleep(6)
    shot("b-home-light"); nodes = dump("b-home-light")

    # the five tabs of the bottom bar, left to right
    import hashlib
    seen = {}
    for name, fx in (("subs", 0.304), ("playlists", 0.500), ("history", 0.696), ("more", 0.892)):
        tapxy(fx, 0.928, name)
        time.sleep(8)
        shot("c-tab-" + name); dump("c-tab-" + name)
        h = hashlib.md5(open(os.path.join(OUT, "c-tab-" + name + ".png"), "rb").read()).hexdigest()
        if h in seen:
            log("WARNING: tab %s looks identical to %s (same md5)" % (name, seen[h]))
        seen[h] = name
    tapxy(0.107, 0.928, "home")
    time.sleep(6)

    # search, with a real query, then the first result in the player
    tapxy(0.376, 0.094, "search-icon")
    time.sleep(5); shot("d-search-empty"); dump("d-search-empty")
    adb('shell input text "quran"'); time.sleep(3)
    adb("shell input keyevent 66"); time.sleep(12)
    shot("e-search-results"); dump("e-search-results")
    tapxy(0.5, 0.40, "first-result")
    time.sleep(14); shot("f-player"); dump("f-player")
    time.sleep(6); shot("f2-player-later")
    adb("shell input keyevent 4"); time.sleep(4)

    # settings, and the queue icon next to it
    tapxy(0.645, 0.094, "gear")
    time.sleep(5); shot("g-settings"); dump("g-settings")
    adb("shell input swipe 540 1800 540 700 300"); time.sleep(3)
    shot("g2-settings-scrolled"); dump("g2-settings-scrolled")
    adb("shell input keyevent 4"); time.sleep(3)
    tapxy(0.776, 0.094, "badge-1")
    time.sleep(5); shot("h-badge"); dump("h-badge")
    adb("shell input keyevent 4"); time.sleep(3)

    # dark mode, because matube is dark: the reference has to be seen in the theme matube uses
    adb("shell cmd uimode night yes"); time.sleep(6)
    tapxy(0.107, 0.928, "home-dark"); time.sleep(6)
    shot("i-home-dark"); dump("i-home-dark")
    tapxy(0.645, 0.094, "gear-dark"); time.sleep(5)
    shot("j-settings-dark"); dump("j-settings-dark")
    adb("shell cmd uimode night no"); time.sleep(3)
    with open("shots/logcat.txt", "w") as f:
        f.write(adb("logcat -d", timeout=150))
    log("done")

if __name__ == "__main__":
    main()
