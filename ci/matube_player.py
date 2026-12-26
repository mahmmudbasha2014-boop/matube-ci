#!/usr/bin/env python3
"""The matube player on a real emulator, playing a real local file.

The emulator image dies when a network video is decoded; a 4-second local clip in matube's own
folder is the smallest thing that answers "does the player work". The file is pushed into
Movies/matube, scanned, and then the player is opened the way the app opens it - an explicit
intent with the content URI and the title.
"""
import os, re, subprocess, time
import xml.etree.ElementTree as ET

PKG = "app.mahmoud.downloader"
APK = "/tmp/matube.apk"
CLIP = "fixtures/clip.mp4"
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


def alive():
    return adb("get-state", 30).strip() == "device"


def shot(n):
    p = os.path.join(OUT, n + ".png")
    for i in range(3):
        with open(p, "wb") as f:
            try:
                subprocess.run("adb exec-out screencap -p", shell=True, stdout=f, timeout=180)
            except subprocess.TimeoutExpired:
                log("screencap timeout", n)
        if os.path.exists(p) and os.path.getsize(p) > 5000:
            log("shot", n, os.path.getsize(p))
            return True
        log("empty screencap", n, "try", i + 1)
        if not alive():
            log("device gone while shooting", n)
            return False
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


def main():
    adb("wait-for-device", 400)
    for s in ("window_animation_scale", "transition_animation_scale", "animator_duration_scale"):
        adb("shell settings put global %s 0" % s)
    log("install:", adb("install -r -g " + APK, 500))

    adb("shell mkdir -p /sdcard/Movies/matube")
    log("push:", adb("push %s /sdcard/Movies/matube/clip.mp4" % CLIP, 180))
    log("scan:", adb('shell am broadcast -a android.intent.action.MEDIA_SCANNER_SCAN_FILE -d file:///sdcard/Movies/matube/clip.mp4', 120))
    time.sleep(4)
    # no --where: the quotes do not survive adb's shell, so read every video row and take the last
    q = adb("shell content query --uri content://media/external/video/media --projection _id:_display_name", 120)
    log("query:", q.strip()[:600])
    ids = re.findall(r"_id=(\d+)", q)
    uri = "content://media/external/video/media/%s" % ids[-1] if ids else ""
    log("uri:", uri)
    if not uri:
        log("the clip never reached the media store; stopping")
        return

    # every extra stays ASCII and space-free: an Arabic title with spaces split the intent line
    adb("logcat -c", 60)
    log("player:", adb("shell am start -W -n %s/.Player --es uri %s --es title clip_2s" % (PKG, uri), 180))
    time.sleep(3)
    log("current activity:", adb("shell dumpsys activity activities | grep -m1 mResumedActivity", 60).strip()[:200])
    for i, wait in enumerate((10, 6, 6, 8)):
        time.sleep(wait)
        ok = shot("p%d-player" % i)
        dump("p%d-player" % i)
        if not alive():
            log("device gone after opening the player")
            break
    log("== crash buffer ==")
    log(adb("logcat -d -b crash -t 120", 120)[:4000])
    log("== app log ==")
    log(adb("logcat -d -t 400 | grep -iE 'matube|downloader|AndroidRuntime|MediaPlayer|VideoView'", 120)[:4000])
    log("done")


main()
