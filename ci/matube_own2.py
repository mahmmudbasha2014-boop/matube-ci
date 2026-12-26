#!/usr/bin/env python3
"""The real path, done right: a public media file whose MediaStore row the app owns.

The last run found no media row at all - the clip had been pushed into Android/data/<pkg>/files,
which the media scanner ignores, so there was nothing to patch. This time the clip goes into
/sdcard/Movies/matube (a folder the app's own files tab matches), gets scanned into MediaStore,
and only then has owner_package_name set to the app. Opening it from الملفات hands the player
content://media/external/video/media/<id> - the exact Uri a real download produces.
"""
import os, re, subprocess, time
import xml.etree.ElementTree as ET

PKG = "app.mahmoud.downloader"
APK = "/tmp/matube.apk"
CLIP = "fixtures/clip-small.mp4"
OUT = "shots"
DB = "/data/data/com.android.providers.media.module/databases/external.db"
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
    log("install:", adb("install -r -g " + APK, 500))
    log("version:", adb("shell dumpsys package %s | grep -m1 versionCode" % PKG, 120))
    log("root:", adb("root", 120))
    time.sleep(3)
    adb("wait-for-device", 200)
    m = re.search(r"uid:(\d+)", adb("shell pm list packages -U | grep %s" % PKG, 120))
    uid = m.group(1) if m else ""
    log("app uid:", uid)

    pub = "/sdcard/Movies/matube/clip.mp4"
    adb("shell mkdir -p /sdcard/Movies/matube")
    log("push:", adb("push %s %s" % (CLIP, pub), 180))
    # the broadcast is ignored on api 31; the content provider's own scan_file is what works
    log("scan:", adb("shell content call --uri content://media/external/file --method scan_file --arg %s" % pub, 120))
    time.sleep(3)
    adb('shell am broadcast -a android.intent.action.MEDIA_SCANNER_SCAN_FILE -d file://%s' % pub, 120)
    time.sleep(5)
    mid = None
    for attempt in range(4):
        rows = adb("shell content query --uri content://media/external/file --projection _id:_display_name:owner_package_name", 120)
        log("rows try %d:" % attempt, rows.strip()[:500])
        for line in rows.splitlines():
            if "clip.mp4" in line:
                mm = re.search(r"_id=(\d+)", line)
                if mm:
                    mid = mm.group(1)
                    break
        if mid:
            break
        time.sleep(4)
    if not mid:
        log("the scanner never produced a row for clip.mp4; stopping")
        return
    log("clip row:", mid)

    # make the app the owner of that row, from outside
    adb("shell am force-stop com.android.providers.media.module", 120)
    time.sleep(2)
    log("patch:", adb("shell sqlite3 %s \"UPDATE files SET owner_package_name='%s' WHERE _id=%s;\"" % (DB, PKG, mid), 120))
    adb("shell am startservice -n com.android.providers.media.module/.MediaService", 60)
    time.sleep(4)
    log("rows after patch:", adb("shell content query --uri content://media/external/video/media --projection _id:_display_name:owner_package_name", 120).strip()[:400])

    # open it from الملفات - the app's own path to the player
    adb("shell am force-stop " + PKG)
    time.sleep(2)
    adb("shell am start -W -n %s/.Main --es shortcut files" % PKG, 180)
    time.sleep(6)
    shot("c0-files")
    nodes = dump("c0-files")
    hit = None
    for n in nodes:
        if "clip" in (n["text"] or "").lower():
            hit = n
            break
    if hit is None:
        log("clip still not listed in الملفات")
        log("done")
        return
    log("tap clip:", hit["text"][:40], hit["cx"], hit["cy"])
    adb("shell input tap %d %d" % (hit["cx"], hit["cy"]))
    time.sleep(5)
    nodes = dump("c1-player")
    log("duration:", [n["text"] for n in nodes if "/" in (n["text"] or "") and ":" in (n["text"] or "")])
    shot("c1-player")
    time.sleep(4)
    nodes = dump("c2-player")
    log("duration 2:", [n["text"] for n in nodes if "/" in (n["text"] or "") and ":" in (n["text"] or "")])
    shot("c2-player")
    log("frames moved:", moved("c1-player", "c2-player"))

    btn = find(nodes, "\u0634\u063a")
    if btn is not None:
        log("tap system-player button:", btn["cx"], btn["cy"])
        adb("shell input tap %d %d" % (btn["cx"], btn["cy"]))
        time.sleep(5)
        shot("d0-system")
        dump("d0-system")
        time.sleep(5)
        shot("d1-system")
        log("system player on content:// moved:", moved("d0-system", "d1-system"))
    log("errors:", adb("shell logcat -d -t 400 | grep -iE 'MediaPlayer|VideoView|FileUriExposed|SecurityException' | tail -20", 120)[:2000])
    log("done")


main()
