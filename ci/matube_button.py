#!/usr/bin/env python3
"""1.26: does the play-in-system-player button actually work?

The internal player still sits at 0:00 / 0:00 with a file:// Uri (setVideoURI and setVideoPath
both), while the same clip plays fine through ACTION_VIEW. So the button is the path that has to
be proven. In 1.26 a file:// Uri goes out through the app's FileProvider as content://, which is
what makes ACTION_VIEW legal - and what this run taps and photographs.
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


def moved(a, b):
    try:
        from PIL import Image, ImageChops
    except Exception as e:
        log("PIL missing:", e)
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
    log("version:", adb("shell dumpsys package %s | grep -m1 versionCode" % PKG, 120))
    log("root:", adb("root", 120))
    time.sleep(3)
    adb("wait-for-device", 200)
    m = re.search(r"uid:(\d+)", adb("shell pm list packages -U | grep %s" % PKG, 120))
    uid = m.group(1) if m else ""

    ext = "/storage/emulated/0/Android/data/%s/files/clip.mp4" % PKG
    adb("push %s /data/local/tmp/clip.mp4" % CLIP, 180)
    adb('shell "mkdir -p /storage/emulated/0/Android/data/%s/files"' % PKG)
    log("copy:", adb('shell "cp /data/local/tmp/clip.mp4 %s && chmod 666 %s"' % (ext, ext), 120))
    if uid:
        adb("shell chown %s:%s %s" % (uid, uid, ext), 120)
    log("ls:", adb("shell ls -l %s" % ext, 60))

    adb("shell am force-stop " + PKG)
    time.sleep(2)
    log("player:", adb('shell am start -W -n %s/.Player --es uri "file://%s" --es title "clip.mp4"' % (PKG, ext), 180))
    time.sleep(4)
    nodes = dump("p0-player")
    shot("p0-player")

    # the button under the channel row
    btn = None
    for n in nodes:
        t = (n["text"] or "").strip()
        if t.startswith("\u0634\u063a") or "system" in t.lower():
            btn = n
            break
    if btn is None:
        log("no system-player button on the screen; dumping and stopping")
        log(adb("shell logcat -d -t 200 | grep -iE 'matube|AndroidRuntime|FileProvider' | tail -20", 120)[:2000])
        return
    log("tap button:", btn["text"][:40], btn["cx"], btn["cy"])
    adb("shell input tap %d %d" % (btn["cx"], btn["cy"]))
    time.sleep(5)
    shot("s0-system")
    nodes = dump("s0-system")
    log("top:", adb("shell dumpsys activity activities | grep -m2 topResumedActivity", 120))
    time.sleep(5)
    shot("s1-system")
    log("system player moved:", moved("s0-system", "s1-system"))
    log("errors:", adb("shell logcat -d -t 300 | grep -iE 'FileUriExposed|FileProvider|ActivityNotFound|SecurityException' | tail -20", 120)[:2000])
    log("crash:", adb("logcat -d -b crash -t 60", 120)[:1200])
    log("done")


main()
