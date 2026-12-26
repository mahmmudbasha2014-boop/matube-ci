#!/usr/bin/env python3
"""The matube player on a real emulator, playing a real local file ("player verification").

Why it is done this way:
  * matube downloads with the youtube-dl engine, which ships arm64-v8a binaries only, so a real
    download cannot complete on an x86_64 emulator. That is why the download route was dropped.
  * The app has no READ_MEDIA_* permission on purpose (its files tab lists only what it saved
    itself), so a clip pushed into Movies/matube is invisible to it.
  * .Player is android:exported="false" by design, so the shell uid cannot start it.
So: adb root, drop the clip into the app's own private files dir, and start .Player as root with
the same extras Main.openMedia() passes ("uri", "title"). The activity, the layout and the video
decoding are the shipped ones - only the caller differs.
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
                        cls=nd.get("class", ""),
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
    # the emulator is slow enough at boot that the launcher ANRs and its dialog covers the screen
    adb("shell settings put global hide_error_dialogs 1")
    log("install:", adb("install -r -g " + APK, 500))

    # root: the emulator is a google_apis image, adbd can restart as root
    log("root:", adb("root", 120))
    time.sleep(3)
    adb("wait-for-device", 200)
    log("whoami:", adb("shell whoami", 60))

    uid = ""
    d = adb("shell dumpsys package %s | grep -m1 userId=" % PKG, 120)
    m = re.search(r"userId=(\d+)", d)
    if m:
        uid = m.group(1)
    log("app uid:", uid or "unknown")

    adb("push %s /data/local/tmp/clip.mp4" % CLIP, 180)
    # Two candidate locations. MediaPlayer hands the fd to the media server, which cannot read
    # another app's /data/data, so the app's own *external* files dir is the one that should work;
    # the internal dir is kept as the fallback that at least proves the screen renders.
    ext = "/storage/emulated/0/Android/data/%s/files/clip.mp4" % PKG
    inn = "/data/data/%s/files/clip.mp4" % PKG
    log("copy ext:", adb('shell "mkdir -p /storage/emulated/0/Android/data/%s/files && cp /data/local/tmp/clip.mp4 %s && chmod 660 %s"' % (PKG, ext, ext), 180))
    log("copy inn:", adb('shell "mkdir -p /data/data/%s/files && cp /data/local/tmp/clip.mp4 %s && chmod 660 %s"' % (PKG, inn, inn), 180))
    if uid:
        log("chown:", adb("shell chown %s:%s %s %s" % (uid, uid, ext, inn), 120))
    log("ls ext:", adb("shell ls -l %s" % ext, 60))
    log("ls inn:", adb("shell ls -l %s" % inn, 60))
    uri = "file://" + ext

    # open the player the way Main.openMedia() does, but from root (the activity is not exported)
    start = 'shell am start -W -n %s/.Player --es uri "%s" --es title "clip.mp4"' % (PKG, uri)
    log("start player:", adb(start, 180))
    time.sleep(3)
    # clear any system dialog that landed on top (the launcher ANRs on this image)
    for k in range(3):
        nodes = dump("d%d-check" % k)
        hit = None
        for n in nodes:
            if "isn't responding" in (n["text"] or "") or "responding" in (n["text"] or ""):
                hit = n
                break
        if hit is None:
            log("no system dialog on top")
            break
        log("dialog on top:", hit["text"][:40])
        for n in nodes:
            if (n["text"] or "").strip() in ("Wait", "Close app"):
                log("tap", n["text"], n["cx"], n["cy"])
                adb("shell input tap %d %d" % (n["cx"], n["cy"]))
                break
        time.sleep(3)
    # replay from the start so the shots land on frames, not on a finished clip
    log("restart player:", adb(start, 180))
    time.sleep(4)
    nodes = dump("p-duration-check")
    dur = [n["text"] for n in nodes if "/" in (n["text"] or "") and ":" in (n["text"] or "")]
    log("duration readout:", dur)
    if not any(not t.strip().startswith("0:00 / 0:00") for t in dur):
        log("still 0:00 / 0:00 with the external path; trying the internal one")
        adb('shell am force-stop %s' % PKG)
        time.sleep(2)
        adb('shell am start -W -n %s/.Player --es uri "file://%s" --es title "clip.mp4"' % (PKG, inn), 180)
        time.sleep(4)
        nodes = dump("p-duration-check2")
        log("duration readout 2:", [n["text"] for n in nodes if "/" in (n["text"] or "") and ":" in (n["text"] or "")])
    for i, wait in enumerate((2, 2, 2, 3)):
        time.sleep(wait)
        shot("p%d-player" % i)
        if i == 0:
            dump("p0-player")
        if not alive():
            log("device gone after opening the clip")
            break
    log("== top activity ==")
    log(adb("shell dumpsys activity activities | grep -m3 -E 'mResumedActivity|topResumedActivity'", 120))
    log("== crash buffer ==")
    log(adb("logcat -d -b crash -t 120", 120)[:3000])
    log("== media player errors ==")
    log(adb("logcat -d -t 400 | grep -iE 'MediaPlayer|VideoView|Player|AndroidRuntime|SecurityException'", 120)[:3000])
    log("done")


main()
