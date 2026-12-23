#!/usr/bin/env python3
"""OpenTubeX reference, take 5: the player through a deep link instead of the search box, then dark mode.
Typing in the search field killed the emulator in four runs even with every IME disabled, so the player is
opened the way Android shares a video into the app: a VIEW intent on a youtube.com URL, which the manifest
declares. Screenshots are retried; an empty one is reported, never counted as captured."""
import os, re, subprocess, time
import xml.etree.ElementTree as ET

PKG = "org.opentubex.app"; APK = "/tmp/otx.apk"; OUT = "shots"
VIDEO = "https://www.youtube.com/watch?v=jNQXAC9IVRw"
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
    log("start:", adb("shell am start -W -n %s/.MainActivity" % PKG))
    time.sleep(10)
    nodes = dump("a-launch")
    if not tap(nodes, r"start fresh"): tapxy(0.5, 0.611, "start-fresh")
    time.sleep(6); nodes = dump("a2-wizard")
    for _ in range(3):
        if tap(nodes, r"^skip$"): time.sleep(6); break
        if tap(nodes, r"^next$"): time.sleep(4); nodes = dump("a3-wizard"); continue
        break
    time.sleep(6)
    shot("a-home"); dump("a-home")

    # the player, opened the way Android hands a video link to the app
    log("deeplink (explicit activity):", adb('shell am start -W -n org.opentubex.app/.ExternalMediaLinkActivity -a android.intent.action.VIEW -d "%s"' % VIDEO))
    time.sleep(20)
    ok = shot("b-player"); dump("b-player")
    log("player captured:", ok)
    time.sleep(10); shot("b2-player-later")
    # if it opened a details page rather than the player, press the biggest play control
    nodes = dump("b3-after")
    tap(nodes, r"play|تشغيل")
    time.sleep(14); shot("b4-player-played"); dump("b4-player-played")

    # dark mode, which is the theme matube actually uses
    adb("shell cmd uimode night yes"); time.sleep(6)
    adb("shell am force-stop %s" % PKG); time.sleep(2)
    adb("shell am start -W -n %s/.MainActivity" % PKG); time.sleep(14)
    shot("c-home-dark"); dump("c-home-dark")
    tapxy(0.645, 0.094, "gear-dark"); time.sleep(8)
    shot("d-settings-dark"); dump("d-settings-dark")
    tapxy(0.892, 0.928, "more-dark"); time.sleep(6)
    shot("e-more-dark"); dump("e-more-dark")
    adb("shell cmd uimode night no")
    log("done")

main()
