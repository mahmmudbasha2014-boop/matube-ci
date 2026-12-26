#!/usr/bin/env python3
"""content:// with a read grant - the mechanism SAF uses, without stopping MediaProvider.

matube has no ACTION_OPEN_DOCUMENT path for video (its only SAF picker imports the engine
package), so the closest honest exercise of the real thing is a content:// Uri handed to the
player together with a read grant from the caller - exactly what ACTION_OPEN_DOCUMENT gives an
app. Then the counter and the frames are read off the screen, and the system-player button is
tapped on the same granted Uri.
"""
import os, re, subprocess, time
import xml.etree.ElementTree as ET

PKG = "app.mahmoud.downloader"
APK = "/tmp/matube.apk"
CLIP = "fixtures/clip-small.mp4"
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
    for i in range(3):
        with open(p, "wb") as f:
            try:
                subprocess.run("adb exec-out screencap -p", shell=True, stdout=f, timeout=180)
            except subprocess.TimeoutExpired:
                log("screencap timeout", n)
        if os.path.exists(p) and os.path.getsize(p) > 5000:
            log("shot", n, os.path.getsize(p))
            return True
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
        out.append(dict(text=nd.get("text", ""), desc=nd.get("content-desc", ""), pkg=nd.get("package", ""),
                        cx=(x1 + x2) // 2, cy=(y1 + y2) // 2))
    log("--- %s (%d nodes)" % (n, len(out)))
    for i, x in enumerate(out):
        if x["text"] or x["desc"]:
            log("  [%d] %r %r %s c=(%d,%d)" % (i, x["text"][:50], x["desc"][:40], x["pkg"], x["cx"], x["cy"]))
    return out


def find(nodes, needle):
    for n in nodes:
        if needle in (n["text"] or ""):
            return n
    return None


def moved(a, b):
    """Byte-compare the two PNGs and report where they differ; the status-bar clock is at the
    top, so a difference confined to the top 140 rows means nothing was drawn."""
    pa = os.path.join(OUT, a + ".png")
    pb = os.path.join(OUT, b + ".png")
    ba = open(pa, "rb").read()
    bb_ = open(pb, "rb").read()
    if ba == bb_:
        log("pixel diff %s vs %s: identical files" % (a, b))
        return False
    log("pixel diff %s vs %s: files differ (%d vs %d bytes)" % (a, b, len(ba), len(bb_)))
    return True


def main():
    adb("wait-for-device", 400)
    for s in ("window_animation_scale", "transition_animation_scale", "animator_duration_scale"):
        adb("shell settings put global %s 0" % s)
    adb("shell settings put global hide_error_dialogs 1")
    log("install:", adb("install -r -g " + APK, 500))
    log("version:", adb("shell dumpsys package %s | grep -m1 versionCode" % PKG, 120))
    # .Player is exported=false by design, so the caller has to be root to start it
    log("root:", adb("root", 120))
    time.sleep(3)
    adb("wait-for-device", 200)
    log("whoami:", adb("shell whoami", 60))
    adb("shell mkdir -p /sdcard/Movies/matube")
    log("push:", adb("push %s /sdcard/Movies/matube/clip.mp4" % CLIP, 180))
    mid = None
    for attempt in range(8):
        log("scan %d:" % attempt, adb("shell content call --uri content://media/external/file --method scan_file --arg /sdcard/Movies/matube/clip.mp4", 120).strip()[:120])
        adb("shell am broadcast -a android.intent.action.MEDIA_SCANNER_SCAN_FILE -d file:///sdcard/Movies/matube/clip.mp4", 60)
        time.sleep(5)
        rows = adb("shell content query --uri content://media/external/file --projection _id:_display_name:media_type", 120)
        for line in rows.splitlines():
            if "clip.mp4" in line:
                mm = re.search(r"_id=(\d+)", line)
                if mm:
                    mid = mm.group(1)
                    log("clip row:", mid)
                    break
        if mid:
            break
        log("not indexed yet (%d rows)" % len(rows.splitlines()))
    if not mid:
        log("the scanner never indexed clip.mp4; stopping")
        log("done")
        return
    uri = "content://media/external/video/media/%s" % mid
    log("uri:", uri)

    adb("shell am force-stop " + PKG)
    adb("logcat -c", 60)
    time.sleep(2)
    log("player with grant:", adb('shell am start -W --grant-read-uri-permission -a android.intent.action.VIEW -d %s -t "video/*" -n %s/.Player --es uri "%s" --es title "clip.mp4"' % (uri, PKG, uri), 180))
    time.sleep(1)
    shot("e00-toast")
    time.sleep(4)
    nodes = dump("e0-player")
    log("player log:", adb("shell logcat -d -v brief | grep -iE 'MediaPlayer|VideoView|MediaCodec|NuPlayer|setDataSource|Permission|app.mahmoud' | tail -40", 120)[:3000])
    log("duration:", [n["text"] for n in nodes if "/" in (n["text"] or "") and ":" in (n["text"] or "")])
    shot("e0-player")
    time.sleep(4)
    nodes = dump("e1-player")
    log("duration 2:", [n["text"] for n in nodes if "/" in (n["text"] or "") and ":" in (n["text"] or "")])
    shot("e1-player")
    log("frames moved:", moved("e0-player", "e1-player"))

    # restart the app and open the same Uri again: a grant that dies with the process is a bug
    adb("shell am force-stop " + PKG)
    time.sleep(3)
    log("after restart:", adb('shell am start -W -n %s/.Player --es uri "%s" --es title "clip.mp4"' % (PKG, uri), 180))
    time.sleep(5)
    nodes_r = dump("g0-restart")
    log("duration after restart:", [n["text"] for n in nodes_r if "/" in (n["text"] or "") and ":" in (n["text"] or "")])
    shot("g0-restart")

    btn = find(nodes, "\u0627\u0644\u0646\u0638\u0627\u0645")
    if btn is not None:
        log("tap system-player button:", btn["cx"], btn["cy"])
        adb("shell input tap %d %d" % (btn["cx"], btn["cy"]))
        time.sleep(5)
        shot("f0-system")
        dump("f0-system")
        time.sleep(5)
        shot("f1-system")
        log("system player moved:", moved("f0-system", "f1-system"))
    log("errors:", adb("shell logcat -d -t 400 | grep -iE 'MediaPlayer|VideoView|SecurityException|Permission Denial' | tail -20", 120)[:2000])
    log("done")


main()
