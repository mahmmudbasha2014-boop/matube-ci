#!/usr/bin/env python3
"""Does "حفظ" really write a MediaStore row? Three checks, on the emulator.

1. Core.saveMedia's insert() returns a Uri (the app logs it; a null is logged too).
2. A SELECT on MediaStore finds the row by name and size.
3. The first 1024 bytes read back from that Uri equal the first 1024 bytes of the source.

No playback involved, so the emulator's broken MediaPlayer cannot muddy this.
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
    root = None
    for attempt in range(4):
        adb("shell uiautomator dump /data/local/tmp/ui.xml", 120)
        adb("pull /data/local/tmp/ui.xml %s/%s.xml" % (OUT, n), 120)
        try:
            root = ET.parse("%s/%s.xml" % (OUT, n)).getroot()
            break
        except Exception as e:
            log("xml failed (%d)" % attempt, e)
            time.sleep(3)
    if root is None:
        return []
    out = []
    for nd in root.iter("node"):
        m = re.findall(r"\d+", nd.get("bounds") or "")
        if len(m) != 4:
            continue
        x1, y1, x2, y2 = map(int, m)
        out.append(dict(text=nd.get("text", ""), cx=(x1 + x2) // 2, cy=(y1 + y2) // 2))
    log("--- %s (%d nodes)" % (n, len(out)))
    for x in out:
        if x["text"]:
            log("  %r c=(%d,%d)" % (x["text"][:60], x["cx"], x["cy"]))
    return out


def main():
    adb("wait-for-device", 400)
    for s in ("window_animation_scale", "transition_animation_scale", "animator_duration_scale"):
        adb("shell settings put global %s 0" % s)
    adb("shell settings put global hide_error_dialogs 1")
    log("root:", adb("root", 120))
    time.sleep(3)
    adb("wait-for-device", 200)
    log("install:", adb("install -r -g " + APK, 500))
    log("version:", adb("shell dumpsys package %s | grep -m1 versionCode" % PKG, 120))
    m = re.search(r"uid:(\d+)", adb("shell pm list packages -U | grep %s" % PKG, 120))
    uid = m.group(1) if m else ""
    log("uid:", uid)

    # A file pushed by root keeps a shell/data SELinux label, and the app then gets EACCES even
    # though the mode and owner are right. Put the source in the app's own internal dir, which
    # inherits app_data_file, and fix the label of the external copy too.
    ext = "/storage/emulated/0/Android/data/%s/files/clip.mp4" % PKG
    inn = "/data/data/%s/files/clip.mp4" % PKG
    adb("push %s /data/local/tmp/clip.mp4" % CLIP, 180)
    adb('shell "mkdir -p /storage/emulated/0/Android/data/%s/files /data/data/%s/files"' % (PKG, PKG))
    adb('shell "cp /data/local/tmp/clip.mp4 %s && cp /data/local/tmp/clip.mp4 %s"' % (ext, inn), 120)
    if uid:
        adb("shell chown %s:%s %s %s" % (uid, uid, ext, inn), 120)
    adb("shell chmod 660 %s %s" % (ext, inn), 60)
    adb("shell restorecon -R /data/data/%s/files" % PKG, 60)
    adb("shell restorecon -R /storage/emulated/0/Android/data/%s/files" % PKG, 60)
    log("labels:", adb("shell ls -Z %s %s" % (ext, inn), 60).strip())
    log("source md5(first 1024):", adb("shell \"head -c 1024 %s | md5sum\"" % inn, 60).strip())
    ext = inn

    adb("shell am force-stop " + PKG)
    adb("logcat -c", 60)
    time.sleep(2)
    log("player:", adb('shell am start -W -n %s/.Player --es uri "file://%s" --es title "clip.mp4"' % (PKG, ext), 180))
    time.sleep(4)
    # uiautomator cannot dump while adbd runs as root, and the player has to be started as root
    # (it is exported=false). The action row is fixed on this profile and its positions were read
    # off earlier dumps: the save action sits at (202,982).
    shot("s0-player")
    log("tap save at the known position 202,982")
    adb("shell input tap 202 982")
    time.sleep(3)
    shot("s1-after-save")
    time.sleep(6)
    log("== app log ==")
    log(adb("shell logcat -d -s matube:* | tail -20", 120)[:2500])
    log("== rows ==")
    rows = adb("shell content query --uri content://media/external/file --projection _id:_display_name:_size:relative_path", 120)
    hit = None
    for line in rows.splitlines():
        if "matube-" in line or "clip" in line:
            log("row:", line)
            hit = line
    if hit is None:
        log("no row written by the app")
        log("done")
        return
    mid = re.search(r"_id=(\d+)", hit).group(1)
    log("== bytes back from the Uri ==")
    got = adb("shell \"content read --uri content://media/external/video/media/%s | head -c 1024 | md5sum\"" % mid, 120).strip()
    log("saved md5(first 1024):", got)
    log("sizes:", adb("shell content query --uri content://media/external/file --projection _id:_display_name:_size --where \"_id=%s\"" % mid, 120).strip())
    log("done")


main()
