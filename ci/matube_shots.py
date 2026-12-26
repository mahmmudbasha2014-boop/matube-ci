#!/usr/bin/env python3
"""matube on a real Android emulator: the four static screens, after the OpenTubeX numeric pass.

Nothing here plays a video, which is the only thing this emulator image cannot do. Every step
takes a screenshot it retries, logs the accessibility nodes it saw, and never counts a 0-byte
file as captured.
"""
import os, re, subprocess, time
import xml.etree.ElementTree as ET

PKG = "app.mahmoud.downloader"
APK = "/tmp/matube.apk"
OUT = "shots"
os.makedirs(OUT, exist_ok=True)
LOG = open("matube-log.txt", "a")


def log(*a):
    s = " ".join(str(x) for x in a)
    print(s, flush=True)
    LOG.write(s + "\n")
    LOG.flush()


def sh(c, t=240):
    try:
        r = subprocess.run(c, shell=True, capture_output=True, text=True, timeout=t)
        return (r.stdout or "") + (("\n[stderr] " + r.stderr) if r.stderr.strip() else "")
    except subprocess.TimeoutExpired:
        log("TIMEOUT", c)
        return ""


def adb(c, t=240):
    return sh("adb " + c, t)


def shot(n):
    p = os.path.join(OUT, n + ".png")
    for i in range(4):
        with open(p, "wb") as f:
            try:
                subprocess.run("adb exec-out screencap -p", shell=True, stdout=f, timeout=180)
            except subprocess.TimeoutExpired:
                log("screencap timeout", n)
        if os.path.exists(p) and os.path.getsize(p) > 5000:
            log("shot", n, os.path.getsize(p))
            return True
        log("empty screencap", n, "try", i + 1)
        time.sleep(4)
    return False


def dump(n):
    adb("shell uiautomator dump /sdcard/ui.xml", 120)
    adb("pull /sdcard/ui.xml %s/%s.xml" % (OUT, n), 120)
    try:
        root = ET.parse("%s/%s.xml" % (OUT, n)).getroot()
    except Exception as e:
        log("xml failed", n, e)
        return []
    out = []
    for nd in root.iter("node"):
        m = re.findall(r"\d+", nd.get("bounds") or "")
        if len(m) != 4:
            continue
        x1, y1, x2, y2 = map(int, m)
        out.append(dict(text=nd.get("text", ""), desc=nd.get("content-desc", ""),
                        clickable=nd.get("clickable") == "true",
                        cx=(x1 + x2) // 2, cy=(y1 + y2) // 2))
    log("--- %s (%d nodes)" % (n, len(out)))
    for i, x in enumerate(out):
        if x["text"] or x["desc"]:
            log("  [%d] %r %r c=(%d,%d)" % (i, x["text"][:60], x["desc"][:40], x["cx"], x["cy"]))
    return out


def tap(x, y, label):
    log("tap", label, x, y)
    adb("shell input tap %d %d" % (x, y))


def main():
    adb("wait-for-device", 400)
    for s in ("window_animation_scale", "transition_animation_scale", "animator_duration_scale"):
        adb("shell settings put global %s 0" % s)
    log("install:", adb("install -r -g " + APK, 500))
    log("start:", adb("shell am start -W -n %s/.Main" % PKG, 180))
    time.sleep(14)
    shot("m1-home")
    dump("m1-home")

    # search: the magnifier in the top bar, then a real query through NewPipe
    tap(400, 148, "search-icon")
    time.sleep(5)
    shot("m2-search")
    dump("m2-search")
    tap(500, 380, "search-field")
    time.sleep(2)
    adb("shell input text 'nature%sdocumentary'" % "\\ ")
    time.sleep(2)
    adb("shell input keyevent 66")
    time.sleep(25)
    shot("m3-results")
    dump("m3-results")

    # settings behind the gear
    tap(178, 160, "gear")
    time.sleep(6)
    shot("m4-settings")
    nodes = dump("m4-settings")
    if not any("الإعدادات" in (n["text"] or "") for n in nodes):
        log("gear tap did not open settings, going through the More sheet")
        tap(111, 2185, "more-tab")
        time.sleep(5)
        nodes = dump("m4b-more")
        for n in nodes:
            if n["clickable"] and "الإعدادات" in (n["text"] or ""):
                log("tap settings row at", n["cx"], n["cy"])
                adb("shell input tap %d %d" % (n["cx"], n["cy"]))
                time.sleep(6)
                shot("m4-settings")
                break

    # subscriptions, the second tab
    tap(734, 2185, "subs-tab")
    time.sleep(6)
    shot("m5-subs")
    dump("m5-subs")

    tap(111, 2185, "home-tab")
    time.sleep(5)
    shot("m6-home-again")
    log("done")


main()
