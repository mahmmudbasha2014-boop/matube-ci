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
    # get the clip into the media store: try every scan route and keep the one that lands
    log("scan broadcast:", adb('shell am broadcast -a android.intent.action.MEDIA_SCANNER_SCAN_FILE -d file:///sdcard/Movies/matube/clip.mp4', 120))
    log("scan call:", adb("shell content call --uri content://media/external/file --method scan_file --arg /sdcard/Movies/matube/clip.mp4", 120))
    log("scan cmd:", adb("shell cmd media_provider scan /sdcard/Movies/matube/clip.mp4", 120))
    time.sleep(6)
    q = adb("shell content query --uri content://media/external/video/media --projection _id:_display_name", 120)
    log("query:", q.strip()[:600])

    # The app has no READ_MEDIA_* permission, so الملفات only ever lists what matube itself saved.
    # So: hand the app a direct link, let it download the clip, then play it from الملفات.
    CLIP_URL = "https://raw.githubusercontent.com/mahmmudbasha2014-boop/matube-ci/ci/player/fixtures/clip.mp4"
    log("view intent:", adb('shell am start -W -a android.intent.action.VIEW -d "%s" -n %s/.Main' % (CLIP_URL, PKG), 180))
    time.sleep(10)
    shot("v0-sheet")
    nodes = dump("v0-sheet")
    tapped = False
    for n in nodes:
        t = (n["text"] or "")
        # the sheet also has "تحميل الترجمة": only the red button is exactly "تحميل"
        # the sheet's buttons are plain views in the dump: text match only
        if t.strip() == "تحميل":
            log("tap download:", t[:40], n["cx"], n["cy"])
            adb("shell input tap %d %d" % (n["cx"], n["cy"]))
            tapped = True
            break
    if not tapped:
        log("no تحميل node, falling back to its position in the sheet")
        adb("shell input tap 677 1679")
    time.sleep(90)
    shot("v1-after-download")
    adb("shell input keyevent 4")   # close the sheet if it is still up
    time.sleep(3)

    log("files tab:", adb("shell am start -W -n %s/.Main --es shortcut files" % PKG, 180))
    time.sleep(10)
    shot("f0-files")
    nodes = dump("f0-files")
    hit = None
    for n in nodes:
        if "clip" in (n["text"] or "").lower():
            hit = n
            break
    if hit is None:
        log("the clip is still not listed in الملفات; stopping")
        log(adb("logcat -d -t 300 | grep -iE 'matube|downloader|youtube-dl|AndroidRuntime'", 120)[:3000])
        return
    log("tap the clip:", hit["text"][:40], hit["cx"], hit["cy"])
    adb("shell input tap %d %d" % (hit["cx"], hit["cy"]))
    for i, wait in enumerate((8, 5, 6, 8)):
        time.sleep(wait)
        shot("p%d-player" % i)
        dump("p%d-player" % i)
        if not alive():
            log("device gone after opening the clip")
            break
    log("== crash buffer ==")
    log(adb("logcat -d -b crash -t 120", 120)[:3000])
    log("done")


main()
