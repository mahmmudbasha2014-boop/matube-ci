#!/usr/bin/env python3
"""Is it the emulator, the permissions, or matube? The smallest MediaPlayer consumer decides.

fixtures/mp-test.apk is a 6 KB app that does nothing but MediaPlayer.setDataSource(uri) +
prepareAsync() and print the result. It is run three ways on the same clip:
  A. content://media/external/video/media/<id> with a read grant  (what a share/SAF hand-over gives)
  B. file:// inside the test app's own private dir                (permissions cannot be the reason)
  C. file:// inside matube's private dir                          (same file matube was given)
If all three fail, the platform player does not work on this image and matube is not the suspect.
If B or C works and A fails, it is permissions. If all three work, it is matube.
"""
import os, re, subprocess, time
import xml.etree.ElementTree as ET

PKG = "app.mahmoud.downloader"
TST = "app.test.mp"
APK = "/tmp/matube.apk"
TAPK = "fixtures/mp-test.apk"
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


def texts(n):
    adb("shell uiautomator dump /sdcard/ui.xml", 120)
    adb("pull /sdcard/ui.xml %s/%s.xml" % (OUT, n), 120)
    try:
        root = ET.parse("%s/%s.xml" % (OUT, n)).getroot()
    except Exception as e:
        log("xml failed", n, e)
        return []
    out = []
    for nd in root.iter("node"):
        t = nd.get("text") or ""
        if t.strip():
            out.append(t)
    log("--- %s: %r" % (n, out[:6]))
    return out


def uid_of(pkg):
    m = re.search(r"uid:(\d+)", adb("shell pm list packages -U | grep %s" % pkg, 120))
    return m.group(1) if m else ""


def main():
    adb("wait-for-device", 400)
    for s in ("window_animation_scale", "transition_animation_scale", "animator_duration_scale"):
        adb("shell settings put global %s 0" % s)
    adb("shell settings put global hide_error_dialogs 1")
    log("root first:", adb("root", 120))
    time.sleep(3)
    adb("wait-for-device", 200)
    log("whoami:", adb("shell whoami", 60))
    log("install matube:", adb("install -r -g " + APK, 500))
    log("install test:", adb("install -r -g " + TAPK, 300))
    log("root:", adb("root", 120))
    time.sleep(3)
    adb("wait-for-device", 200)
    muid, tuid = uid_of(PKG), uid_of(TST)
    log("uids:", muid, tuid)

    adb("shell mkdir -p /sdcard/Movies/matube")
    log("push:", adb("push %s /sdcard/Movies/matube/clip.mp4" % CLIP, 180))
    # B: the test app's own private dir
    adb("push %s /data/local/tmp/clip.mp4" % CLIP, 120)
    adb('shell "mkdir -p /data/data/%s/files && cp /data/local/tmp/clip.mp4 /data/data/%s/files/clip.mp4 && chmod 660 /data/data/%s/files/clip.mp4"' % (TST, TST, TST), 120)
    if tuid:
        adb("shell chown %s:%s /data/data/%s/files/clip.mp4" % (tuid, tuid, TST), 120)
    # C: matube's own private dir
    adb('shell "mkdir -p /data/data/%s/files && cp /data/local/tmp/clip.mp4 /data/data/%s/files/clip.mp4 && chmod 660 /data/data/%s/files/clip.mp4"' % (PKG, PKG, PKG), 120)
    if muid:
        adb("shell chown %s:%s /data/data/%s/files/clip.mp4" % (muid, muid, PKG), 120)

    mid = None
    for attempt in range(8):
        adb("shell content call --uri content://media/external/file --method scan_file --arg /sdcard/Movies/matube/clip.mp4", 120)
        time.sleep(4)
        rows = adb("shell content query --uri content://media/external/file --projection _id:_display_name", 120)
        for line in rows.splitlines():
            if "clip.mp4" in line:
                mm = re.search(r"_id=(\d+)", line)
                if mm:
                    mid = mm.group(1)
        if mid:
            break
    log("media row:", mid)
    curi = "content://media/external/video/media/%s" % mid if mid else ""

    # ---- A: content:// with a read grant ----
    if curi:
        adb("shell am force-stop " + TST)
        time.sleep(2)
        log("A start:", adb('shell am start -W --grant-read-uri-permission -a android.intent.action.VIEW -d %s -t "video/*" -n %s/.Main --es uri "%s"' % (curi, TST, curi), 180))
        time.sleep(5)
        shot("A-content")
        texts("A-content")

    # ---- B: file:// in the test app's own dir ----
    adb("shell am force-stop " + TST)
    time.sleep(2)
    buri = "file:///data/data/%s/files/clip.mp4" % TST
    log("B start:", adb('shell am start -W -n %s/.Main --es uri "%s"' % (TST, buri), 180))
    time.sleep(5)
    shot("B-private")
    texts("B-private")

    # ---- C: file:// in matube's dir ----
    adb("shell am force-stop " + TST)
    time.sleep(2)
    curi2 = "file:///data/data/%s/files/clip.mp4" % PKG
    log("C start:", adb('shell am start -W -n %s/.Main --es uri "%s"' % (TST, curi2), 180))
    time.sleep(5)
    shot("C-matube-dir")
    texts("C-matube-dir")

    log("crash:", adb("logcat -d -b crash -t 80", 120)[:2000])
    log("test app log:", adb("shell logcat -d -t 300 | grep -iE 'app.test.mp|AndroidRuntime' | tail -25", 120)[:2500])
    log("mediaplayer logs:", adb("shell logcat -d -t 500 | grep -iE 'MediaPlayer|MPEG4|OMX|CCodec|setDataSource' | tail -25", 120)[:2500])
    log("done")


main()
