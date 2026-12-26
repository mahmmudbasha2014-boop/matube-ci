#!/usr/bin/env python3
"""The real path: a MediaStore row the app owns, opened from الملفات.

Every attempt so far handed the player a file:// Uri - a test artifact. In real use the player
gets content://media/external/video/media/<id>, a row matube created itself. This run builds that
row with the app's own code: open the player on a local file, tap "حفظ" (which inserts the file
into MediaStore as the app), then open it from الملفات the way a user would and watch the counter.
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
    ext = "/storage/emulated/0/Android/data/%s/files/clip.mp4" % PKG
    adb("push %s /data/local/tmp/clip.mp4" % CLIP, 180)
    adb('shell "mkdir -p /storage/emulated/0/Android/data/%s/files"' % PKG)
    adb('shell "cp /data/local/tmp/clip.mp4 %s && chmod 666 %s"' % (ext, ext), 120)
    if uid:
        adb("shell chown %s:%s %s" % (uid, uid, ext), 120)

    # 1) the player on the local file, then "حفظ" so the app writes a MediaStore row it owns
    adb("shell am force-stop " + PKG)
    time.sleep(2)
    log("player:", adb('shell am start -W -n %s/.Player --es uri "file://%s" --es title "clip.mp4"' % (PKG, ext), 180))
    time.sleep(4)
    nodes = dump("a0-player")
    save = find(nodes, "\u062d\u0641\u0638")
    if save is None:
        log("no save button found")
        return
    log("tap save:", save["cx"], save["cy"])
    adb("shell input tap %d %d" % (save["cx"], save["cy"]))
    time.sleep(8)
    shot("a1-after-save")
    log("media rows owned by the app:", adb("shell content query --uri content://media/external/video/media --projection _id:_display_name:owner_package_name 2>&1 | tail -5", 120))
    log("save errors:", adb("shell logcat -d -t 300 | grep -iE 'MediaStore|SecurityException|UninitializedProperty|openInputStream|AndroidRuntime' | tail -20", 120)[:2500])

    # 2) open it from الملفات, the way a user does - this hands the player a content:// Uri
    adb("shell am force-stop " + PKG)
    time.sleep(2)
    adb("shell am start -W -n %s/.Main --es shortcut files" % PKG, 180)
    time.sleep(6)
    shot("b0-files")
    nodes = dump("b0-files")
    hit = None
    for n in nodes:
        if "clip" in (n["text"] or "").lower():
            hit = n
            break
    if hit is None:
        log("the saved clip is not listed in الملفات")
        return
    log("tap clip:", hit["text"][:40], hit["cx"], hit["cy"])
    adb("shell input tap %d %d" % (hit["cx"], hit["cy"]))
    time.sleep(5)
    nodes = dump("b1-player")
    log("duration:", [n["text"] for n in nodes if "/" in (n["text"] or "") and ":" in (n["text"] or "")])
    shot("b1-player")
    time.sleep(4)
    nodes = dump("b2-player")
    log("duration 2:", [n["text"] for n in nodes if "/" in (n["text"] or "") and ":" in (n["text"] or "")])
    shot("b2-player")
    log("frames moved:", moved("b1-player", "b2-player"))

    # the button on the real path: same content:// Uri a download produces
    btn = find(nodes, "\u0634\u063a")
    if btn is not None:
        log("tap system-player button:", btn["cx"], btn["cy"])
        adb("shell input tap %d %d" % (btn["cx"], btn["cy"]))
        time.sleep(5)
        shot("d0-system")
        nodes2 = dump("d0-system")
        time.sleep(5)
        shot("d1-system")
        log("system player (content://) moved:", moved("d0-system", "d1-system"))
    else:
        log("no system-player button on the player screen")
    log("errors:", adb("shell logcat -d -t 400 | grep -iE 'MediaPlayer|VideoView|NuPlayer|CCodec|error' | tail -25", 120)[:2500])
    log("done")


main()
