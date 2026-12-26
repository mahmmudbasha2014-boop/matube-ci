#!/usr/bin/env python3
"""Which clip can this emulator image decode, if any?

Run on api 31 / google_apis / swiftshader, the image the emulator path was built on.
Two clips, same content, different sizes: 320x180 Constrained Baseline and 720x1280 High.
Each one is played twice - once by whatever system app handles video/*, once by matube's own
player - and every attempt is judged by pixels, not by file size: two shots a few seconds apart
that differ only in the status-bar clock mean nothing was drawn.
"""
import os, re, subprocess, time
import xml.etree.ElementTree as ET

PKG = "app.mahmoud.downloader"
APK = "/tmp/matube.apk"
CLIPS = [("small", "fixtures/clip-small.mp4"), ("big", "fixtures/clip.mp4")]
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


def frames_moved(a, b):
    """Compare two screenshots by pixel content, ignoring the status-bar clock."""
    try:
        from PIL import Image, ImageChops
    except Exception as e:
        log("PIL missing, cannot compare pixels:", e)
        return None
    ia = Image.open(os.path.join(OUT, a + ".png")).convert("RGB").crop((0, 140, 1080, 2340))
    ib = Image.open(os.path.join(OUT, b + ".png")).convert("RGB").crop((0, 140, 1080, 2340))
    bb = ImageChops.difference(ia, ib).getbbox()
    log("pixel diff %s vs %s: %s" % (a, b, bb))
    return bb is not None


def main():
    adb("wait-for-device", 400)
    for s in ("window_animation_scale", "transition_animation_scale", "animator_duration_scale"):
        adb("shell settings put global %s 0" % s)
    adb("shell settings put global hide_error_dialogs 1")
    log("sdk:", adb("shell getprop ro.build.version.sdk", 60))
    log("install:", adb("install -r -g " + APK, 500))
    log("root:", adb("root", 120))
    log("uid:", adb("shell pm list packages -U | grep %s" % PKG, 120))
    time.sleep(3)
    adb("wait-for-device", 200)

    adb("shell mkdir -p /sdcard/Movies/matube")
    for name, path in CLIPS:
        log("push %s:" % name, adb("push %s /sdcard/Movies/matube/clip-%s.mp4" % (path, name), 180))
        adb('shell am broadcast -a android.intent.action.MEDIA_SCANNER_SCAN_FILE -d file:///sdcard/Movies/matube/clip-%s.mp4' % name, 120)
    time.sleep(4)

    # ---- control: system player, both clips ----
    for name, _ in CLIPS:
        adb("shell am force-stop com.google.android.apps.photos")
        time.sleep(2)
        log("control %s:" % name, adb('shell am start -W -a android.intent.action.VIEW -d "file:///sdcard/Movies/matube/clip-%s.mp4" -t "video/*"' % name, 180))
        time.sleep(5)
        shot("c-%s-1" % name)
        time.sleep(5)
        shot("c-%s-2" % name)
        log("control %s moved:" % name, frames_moved("c-%s-1" % name, "c-%s-2" % name))
        adb("shell input keyevent 4")
        time.sleep(2)

    # ---- matube's own player, both clips, from the app's external files dir ----
    for name, _ in CLIPS:
        ext = "/storage/emulated/0/Android/data/%s/files/clip-%s.mp4" % (PKG, name)
        adb('shell "mkdir -p /storage/emulated/0/Android/data/%s/files"' % PKG)
        # mode 666 and an explicit chown: a root-owned 660 file is unreadable by the app, which
        # is the most likely reason the last run sat at 0:00 / 0:00 while the system player played
        uid = ""
        m = re.search(r"uid:(\d+)", adb("shell pm list packages -U | grep %s" % PKG, 120))
        if m:
            uid = m.group(1)
        log("copy %s:" % name, adb('shell "cp /sdcard/Movies/matube/clip-%s.mp4 %s && chmod 666 %s"' % (name, ext, ext), 120))
        if uid:
            log("chown %s:" % name, adb("shell chown %s:%s %s" % (uid, uid, ext), 120))
        log("ls %s:" % name, adb("shell ls -l %s" % ext, 60))
        adb("shell am force-stop " + PKG)
        time.sleep(2)
        log("matube %s:" % name, adb('shell am start -W -n %s/.Player --es uri "file://%s" --es title "clip-%s.mp4"' % (PKG, ext, name), 180))
        time.sleep(4)
        nodes = dump("m-%s-0" % name)
        for n in nodes:
            if (n["text"] or "").strip() == "\u25b6":
                adb("shell input tap %d %d" % (n["cx"], n["cy"]))
                break
        shot("m-%s-1" % name)
        time.sleep(4)
        shot("m-%s-2" % name)
        nodes = dump("m-%s-2" % name)
        log("matube %s duration:" % name, [n["text"] for n in nodes if "/" in (n["text"] or "") and ":" in (n["text"] or "")])
        log("matube %s moved:" % name, frames_moved("m-%s-1" % name, "m-%s-2" % name))

    log("codec logs:", adb("shell logcat -d -t 800 | grep -iE 'OMX|CCodec|MediaCodec|NuPlayer|MediaPlayer|decoder' | tail -40", 120)[:4000])
    log("crash:", adb("logcat -d -b crash -t 80", 120)[:1500])
    log("done")


main()
