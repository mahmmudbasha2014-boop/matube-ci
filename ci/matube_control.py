#!/usr/bin/env python3
"""Control test: can this emulator image decode the clip at all?

The matube player screen renders but the video stays at 0:00 / 0:00 from both the app's
external files dir and its private dir. Before blaming matube, play the same clip in whatever
system app handles video on this image. If the system player shows frames, the decoder is fine
and the bug is matube's. If it also stays black, the emulator image cannot decode video and the
player has to be verified on a real phone.
"""
import os, re, subprocess, time
import xml.etree.ElementTree as ET

PKG = "app.mahmoud.downloader"
APK = "/tmp/matube.apk"
CLIP = "fixtures/clip.mp4"
PUB = "/sdcard/Movies/matube/clip.mp4"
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
        out.append(dict(text=nd.get("text", ""), desc=nd.get("content-desc", ""), cls=nd.get("class", ""),
                        pkg=nd.get("package", ""), cx=(x1 + x2) // 2, cy=(y1 + y2) // 2))
    log("--- %s (%d nodes)" % (n, len(out)))
    for i, x in enumerate(out):
        if x["text"] or x["desc"]:
            log("  [%d] %r %r %s c=(%d,%d)" % (i, x["text"][:50], x["desc"][:40], x["pkg"], x["cx"], x["cy"]))
    return out


def main():
    adb("wait-for-device", 400)
    for s in ("window_animation_scale", "transition_animation_scale", "animator_duration_scale"):
        adb("shell settings put global %s 0" % s)
    adb("shell settings put global hide_error_dialogs 1")
    log("install:", adb("install -r -g " + APK, 500))
    log("root:", adb("root", 120))
    time.sleep(3)
    adb("wait-for-device", 200)

    adb("shell mkdir -p /sdcard/Movies/matube")
    log("push:", adb("push %s %s" % (CLIP, PUB), 180))
    adb('shell am broadcast -a android.intent.action.MEDIA_SCANNER_SCAN_FILE -d file://%s' % PUB, 120)
    time.sleep(4)
    log("resolvers:", adb('shell cmd package query-activities -a android.intent.action.VIEW -t video/* 2>&1 | grep -E "packageName|name=" | head -20', 120))

    # ---- control: the same clip in the system's own video app ----
    log("control intent:", adb('shell am start -W -a android.intent.action.VIEW -d "file://%s" -t "video/*"' % PUB, 180))
    time.sleep(6)
    shot("c0-system-player")
    nodes = dump("c0-system-player")
    log("top activity:", adb("shell dumpsys activity activities | grep -m2 -E 'topResumedActivity'", 120))
    time.sleep(4)
    shot("c1-system-player")
    log("media logs:", adb("shell logcat -d -t 600 | grep -iE 'MediaPlayer|NuPlayer|OMX|CCodec|codec|VideoView|AwesomePlayer' | tail -40", 120)[:4000])
    adb("shell input keyevent 4")

    # ---- matube's player with an explicit play tap ----
    time.sleep(3)
    adb('shell am force-stop %s' % PKG)
    time.sleep(2)
    uri = "file://%s" % PUB
    log("matube player:", adb('shell am start -W -n %s/.Player --es uri "%s" --es title "clip.mp4"' % (PKG, uri), 180))
    time.sleep(4)
    nodes = dump("m0-player")
    for n in nodes:
        if (n["text"] or "").strip() == "\u25b6":
            log("tap play", n["cx"], n["cy"])
            adb("shell input tap %d %d" % (n["cx"], n["cy"]))
            break
    for i, wait in enumerate((3, 3, 4)):
        time.sleep(wait)
        shot("m%d-player" % (i + 1))
    nodes = dump("m3-player")
    log("duration readout:", [n["text"] for n in nodes if "/" in (n["text"] or "") and ":" in (n["text"] or "")])
    log("matube media logs:", adb("shell logcat -d -t 400 | grep -iE 'MediaPlayer|NuPlayer|CCodec|VideoView|matube|AndroidRuntime' | tail -30", 120)[:3000])
    log("crash:", adb("logcat -d -b crash -t 80", 120)[:1500])
    log("done")


main()
