#!/usr/bin/env python3
"""OpenTubeX reference, take 4: the three screens still missing - search results, the player, dark mode.
The emulator hung right after typing text in the last three runs, so every IME is disabled first and the
text is injected as key events with no keyboard on screen. Screencaps are retried."""
import os, re, subprocess, time
import xml.etree.ElementTree as ET

PKG = "org.opentubex.app"; APK = "/tmp/otx.apk"; OUT = "shots"
os.makedirs(OUT, exist_ok=True)
LOG = open("otx-log.txt", "a")

def log(*a):
    s = " ".join(str(x) for x in a); print(s, flush=True); LOG.write(s + "\n"); LOG.flush()

def sh(c, t=240):
    try:
        r = subprocess.run(c, shell=True, capture_output=True, text=True, timeout=t)
        return (r.stdout or "") + (("\n[stderr] " + r.stderr) if r.stderr.strip() else "")
    except subprocess.TimeoutExpired:
        log("TIMEOUT", c); return ""

def adb(c, t=240): return sh("adb " + c, t)

def shot(n):
    p = os.path.join(OUT, n + ".png")
    for i in range(4):
        with open(p, "wb") as f:
            subprocess.run("adb exec-out screencap -p", shell=True, stdout=f, timeout=240)
        if os.path.exists(p) and os.path.getsize(p) > 5000:
            log("shot", n, os.path.getsize(p)); return True
        log("screencap empty for", n, "attempt", i + 1); time.sleep(6)
    return False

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
        out.append(dict(text=nd.get("text", ""), desc=nd.get("content-desc", ""),
                        clickable=nd.get("clickable") == "true", cx=(x1 + x2) // 2, cy=(y1 + y2) // 2))
    log("--- nodes %s (%d)" % (n, len(out)))
    for i, x in enumerate(out):
        if x["text"] or x["desc"]:
            log("  [%d] %r %r c=(%d,%d)" % (i, x["text"][:70], x["desc"][:40], x["cx"], x["cy"]))
    return out

def tap(nodes, pat):
    r = re.compile(pat, re.I)
    for x in nodes:
        if x["clickable"] and (r.search(x["text"]) or r.search(x["desc"])):
            log("tap %r" % (x["text"][:40] or x["desc"][:40]))
            adb("shell input tap %d %d" % (x["cx"], x["cy"])); return True
    return False

def tapxy(fx, fy, label, W=1080, H=2340):
    log("tapxy", label); adb("shell input tap %d %d" % (int(W * fx), int(H * fy)))

def main():
    adb("wait-for-device", 300)
    for s in ("window_animation_scale", "transition_animation_scale", "animator_duration_scale"):
        adb("shell settings put global %s 0" % s)
    log("install:", adb("install -r -g " + APK, 400))

    # no keyboard on screen: the last three runs died right after the first typed character
    imes = [l.strip() for l in adb("shell ime list -s").splitlines() if l.strip()]
    log("imes:", imes)
    for ime in imes:
        log("disable ime:", ime, adb("shell ime disable " + ime))
    adb("shell settings put secure show_ime_with_hard_keyboard 0")

    log("start:", adb("shell am start -W -n %s/.MainActivity" % PKG))
    time.sleep(10)
    nodes = dump("a-launch")
    if not tap(nodes, r"start fresh"): tapxy(0.5, 0.611, "start-fresh")
    time.sleep(6); nodes = dump("a2-wizard")
    for _ in range(3):
        if tap(nodes, r"^skip$"): time.sleep(6); break
        if tap(nodes, r"^next$"): time.sleep(4); nodes = dump("a3-wizard"); continue
        break
    time.sleep(5)
    shot("a-home")

    # search: type with key events only, then photograph the results
    tapxy(0.376, 0.094, "search"); time.sleep(5)
    shot("b-search-empty"); dump("b-search-empty")
    for ch in "quran":
        adb("shell input keyevent " + str({"q": 45, "u": 49, "r": 46, "a": 29, "n": 42}[ch]))
        time.sleep(0.6)
    adb("shell input keyevent 66")
    time.sleep(18)
    ok = shot("c-search-results"); dump("c-search-results")
    log("search results captured:", ok)

    # first result -> the player
    tapxy(0.5, 0.40, "first-result")
    time.sleep(20)
    shot("d-player"); dump("d-player")
    time.sleep(8); shot("d2-player-later")

    # dark mode, which is the theme matube actually uses
    adb("shell cmd uimode night yes"); time.sleep(6)
    adb("shell am force-stop %s" % PKG); time.sleep(2)
    adb("shell am start -W -n %s/.MainActivity" % PKG); time.sleep(14)
    shot("e-home-dark"); dump("e-home-dark")
    tapxy(0.645, 0.094, "gear-dark"); time.sleep(7)
    shot("f-settings-dark"); dump("f-settings-dark")
    adb("shell cmd uimode night no")
    log("done")

main()
