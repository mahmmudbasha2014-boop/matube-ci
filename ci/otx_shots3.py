#!/usr/bin/env python3
"""OpenTubeX reference, take 3: settings, the More sheet, a real search, the player, and dark mode.
Order matters: the emulator went unresponsive after the search screen last time, so the light-weight
screens are captured first and every screencap is retried."""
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
        log("screencap empty for", n, "attempt", i + 1); time.sleep(5)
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
        out.append(dict(text=nd.get("text", ""), desc=nd.get("content-desc", ""), cls=nd.get("class", ""),
                        clickable=nd.get("clickable") == "true", cx=(x1 + x2) // 2, cy=(y1 + y2) // 2))
    log("--- nodes %s (%d)" % (n, len(out)))
    for i, x in enumerate(out):
        if x["text"] or x["desc"]:
            log("  [%d] %r %r %s c=(%d,%d)" % (i, x["text"][:70], x["desc"][:40], x["cls"].split(".")[-1], x["cx"], x["cy"]))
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

def swipe(fy1, fy2, label, W=1080, H=2340):
    log("swipe", label); adb("shell input swipe %d %d %d %d 400" % (W // 2, int(H * fy1), W // 2, int(H * fy2)))

def main():
    adb("wait-for-device", 300)
    for s in ("window_animation_scale", "transition_animation_scale", "animator_duration_scale"):
        adb("shell settings put global %s 0" % s)
    adb("shell settings put secure show_ime_with_hard_keyboard 0")
    log("install:", adb("install -r -g " + APK, 400))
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
    shot("a-home"); dump("a-home")

    # settings behind the gear
    tapxy(0.645, 0.094, "gear"); time.sleep(6)
    shot("b-settings"); dump("b-settings")
    swipe(0.75, 0.25, "settings-scroll"); time.sleep(3)
    shot("b2-settings-scrolled"); dump("b2-settings-scrolled")
    adb("shell input keyevent 4"); time.sleep(4)

    # the counter next to the gear
    tapxy(0.776, 0.094, "badge"); time.sleep(5)
    shot("c-badge"); dump("c-badge")
    adb("shell input keyevent 4"); time.sleep(4)

    # More: a bottom sheet, so scroll inside it
    tapxy(0.892, 0.928, "more"); time.sleep(5)
    shot("d-more-sheet"); dump("d-more-sheet")
    swipe(0.85, 0.35, "more-sheet-scroll"); time.sleep(3)
    shot("d2-more-sheet-scrolled"); dump("d2-more-sheet-scrolled")
    adb("shell input keyevent 4"); time.sleep(4)

    # a real search, then the player
    tapxy(0.376, 0.094, "search"); time.sleep(5)
    shot("e-search-empty"); dump("e-search-empty")
    adb('shell input text "quran"'); time.sleep(3)
    adb("shell input keyevent 66"); time.sleep(15)
    shot("f-search-results"); dump("f-search-results")
    tapxy(0.5, 0.38, "first-result"); time.sleep(18)
    shot("g-player"); dump("g-player")
    time.sleep(8); shot("g2-player-later")
    adb("shell input keyevent 4"); time.sleep(4)

    # dark mode: matube is dark, so the reference has to be seen dark too
    adb("shell cmd uimode night yes"); time.sleep(5)
    adb("shell am force-stop %s" % PKG); time.sleep(2)
    adb("shell am start -W -n %s/.MainActivity" % PKG); time.sleep(12)
    shot("h-home-dark"); dump("h-home-dark")
    tapxy(0.645, 0.094, "gear-dark"); time.sleep(6)
    shot("i-settings-dark"); dump("i-settings-dark")
    tapxy(0.892, 0.928, "more-dark"); time.sleep(5)
    shot("j-more-dark"); dump("j-more-dark")
    adb("shell cmd uimode night no")
    log("done")

main()
