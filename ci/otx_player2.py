#!/usr/bin/env python3
"""OpenTubeX reference, take 7: the two screens with no reference yet - the in-app player and the
search results.

Every earlier run lost the emulator the moment something typed into the WebView search box, and the
player attempt returned 0-byte screencaps. So this run:
  * disables every IME first, so the search box can be filled with `adb shell input text` and no soft
    keyboard is drawn;
  * tries the player twice: from a real video card on the home feed (recommendations enabled), and if
    that fails, through the youtube.com VIEW intent the manifest declares;
  * tries the search results twice: through a youtube.com/results VIEW intent (no typing at all), and
    only if that shows nothing, by typing in the search container;
  * waits for the device again and relaunches the app after every step, so one crash does not end the
    run;
  * retries every screencap and never counts a 0-byte file as captured;
  * ends with dark-theme copies of both screens, because matube itself is dark.
"""
import os, re, subprocess, time
import xml.etree.ElementTree as ET

PKG = "org.opentubex.app"
APK = "/tmp/otx.apk"
OUT = "shots"
W, H = 1080, 2340
SEARCH_URL = "https://www.youtube.com/results?search_query=nature+documentary"
VIDEO_URL = "https://www.youtube.com/watch?v=jNQXAC9IVRw"
os.makedirs(OUT, exist_ok=True)
LOG = open("otx-log.txt", "a")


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


def ensure():
    if alive():
        return True
    log("device gone, waiting")
    adb("wait-for-device", 400)
    time.sleep(20)
    if not alive():
        log("device never came back")
        return False
    log("device back")
    adb("shell am start -W -n %s/.MainActivity" % PKG, 180)
    time.sleep(12)
    return True


def shot(n):
    p = os.path.join(OUT, n + ".png")
    for i in range(4):
        with open(p, "wb") as f:
            try:
                subprocess.run("adb exec-out screencap -p", shell=True, stdout=f, timeout=180)
            except subprocess.TimeoutExpired:
                log("screencap timeout", n)
        if os.path.exists(p) and os.path.getsize(p) > 5000:
            log("shot", n, os.path.getsize(p))
            return True
        log("screencap empty for", n, "attempt", i + 1)
        if not alive():
            log("device gone during screencap", n)
            if not ensure():
                return False
        time.sleep(6)
    return False


def dump(n, tries=4, minimum=12):
    for i in range(tries):
        nodes = _dump(n)
        if len(nodes) >= minimum:
            return nodes
        log("only %d nodes in %s, retry %d" % (len(nodes), n, i + 1))
        time.sleep(6)
    return nodes


def _dump(n):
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
                        cls=nd.get("class", ""), clickable=nd.get("clickable") == "true",
                        cx=(x1 + x2) // 2, cy=(y1 + y2) // 2,
                        x1=x1, y1=y1, x2=x2, y2=y2))
    log("--- nodes %s (%d)" % (n, len(out)))
    for i, x in enumerate(out):
        if x["text"] or x["desc"]:
            log("  [%d] %r %r %s c=(%d,%d)" % (i, x["text"][:70], x["desc"][:40], x["cls"], x["cx"], x["cy"]))
    return out


def tap(nodes, pat):
    r = re.compile(pat, re.I)
    for x in nodes:
        if x["clickable"] and (r.search(x["text"]) or r.search(x["desc"])):
            log("tap %r" % (x["text"][:40] or x["desc"][:40]))
            adb("shell input tap %d %d" % (x["cx"], x["cy"]))
            return True
    return False


def tapxy(fx, fy, label):
    log("tapxy", label, fx, fy)
    adb("shell input tap %d %d" % (int(W * fx), int(H * fy)))


def onboard():
    nodes = dump("a-launch")
    if tap(nodes, r"start fresh"):
        time.sleep(6)
        nodes = dump("a2-wizard")
    for _ in range(3):
        if tap(nodes, r"^skip$"):
            time.sleep(6)
            return True
        if tap(nodes, r"^next$"):
            time.sleep(4)
            nodes = dump("a3-wizard")
            continue
        break
    return False


def kill_ime():
    adb("shell settings put secure show_ime_with_hard_keyboard 0")
    out = adb("shell ime list -s", 60)
    for ime in [x.strip() for x in out.splitlines() if "/" in x]:
        log("disable ime", ime, adb("shell ime disable " + ime, 60).strip()[:80])


def player_from_home(tag):
    adb("shell am force-stop %s" % PKG)
    time.sleep(2)
    adb("shell am start -W -n %s/.MainActivity" % PKG, 180)
    time.sleep(14)
    nodes = dump(tag + "-home")
    if tap(nodes, r"enable recommendations"):
        log("recommendations enabled, waiting for the feed")
        time.sleep(18)
        nodes = dump(tag + "-home-feed")
    shot(tag + "-home")
    chrome = re.compile(r"^(home|subscriptions|playlists|history|more|notifications|settings|quick settings|"
                        r"tab organizer.*|go to home|open search container|customize home|keep disabled.*|"
                        r"subscribe.*|subscribed|unsubscribe|share|save|like.*|watch later.*|add to queue.*)$", re.I)
    for x in nodes:
        if (x["clickable"] and x["text"] and not chrome.match(x["text"].strip())
                and 300 < x["cy"] < 2100 and len(x["text"]) >= 15 and (x["x2"] - x["x1"]) > 400):
            # hit the thumbnail, not the channel line: a tap on the channel name opens the
            # collaborators sheet instead of the player
            tx, ty = x["cx"], int(x["y1"] + 0.18 * (x["y2"] - x["y1"]))
            log("video card:", x["text"][:60], "tap", tx, ty, "bounds", x["x1"], x["y1"], x["x2"], x["y2"])
            adb("shell input tap %d %d" % (tx, ty))
            ok = False
            for i, wait in enumerate((2, 2, 3, 4, 6, 10)):
                time.sleep(wait)
                if shot("%s-player-%d" % (tag, i)):
                    ok = True
                if not alive():
                    log("device gone after opening the video")
                    break
            if alive():
                dump(tag + "-player")
            return ok
    log("no video card found on home")
    return False


def player_deeplink(tag):
    """Video decode kills this emulator image, so shoot early and often: the first frame that lands is
    the reference."""
    log("deeplink:", adb('shell am start -a android.intent.action.VIEW -d "%s" -n %s/.MainActivity' % (VIDEO_URL, PKG), 180))
    ok = False
    for i, wait in enumerate((3, 3, 4, 6, 10)):
        time.sleep(wait)
        if shot("%s-player-deeplink-%d" % (tag, i)):
            ok = True
        if not alive():
            log("device gone after the player deeplink")
            break
    if alive():
        dump(tag + "-player-deeplink")
    return ok


def search_deeplink(tag):
    log("search deeplink:", adb('shell am start -W -a android.intent.action.VIEW -d "%s" -n %s/.MainActivity' % (SEARCH_URL, PKG), 180))
    time.sleep(20)
    ok = shot(tag + "-search-deeplink")
    nodes = dump(tag + "-search-deeplink")
    texts = " ".join((x["text"] or "") + " " + (x["desc"] or "") for x in nodes).lower()
    looks = ("results" in texts) or ("filters" in texts) or texts.count("views") >= 3
    log("deeplink search looks like results:", looks)
    return ok and looks


def search_by_typing(tag):
    nodes = dump(tag + "-before-search")
    tap(nodes, r"open search container")
    time.sleep(6)
    dump(tag + "-search-open")
    adb("shell input tap %d %d" % (540, 200))
    time.sleep(3)
    adb("shell input text 'nature%sdocumentary'" % "\\ ")
    time.sleep(4)
    shot(tag + "-search-typed")
    adb("shell input keyevent 66")
    time.sleep(18)
    ok = shot(tag + "-search-results")
    dump(tag + "-search-results")
    return ok


def main():
    adb("wait-for-device", 400)
    for s in ("window_animation_scale", "transition_animation_scale", "animator_duration_scale"):
        adb("shell settings put global %s 0" % s)
    kill_ime()
    log("webview:", adb("shell dumpsys webviewupdate | head -3", 60).strip()[:200])
    log("install:", adb("install -r -g " + APK, 500))
    log("start:", adb("shell am start -W -n %s/.MainActivity" % PKG, 180))
    time.sleep(12)
    onboard()
    time.sleep(6)
    shot("b-home")
    dump("b-home")

    # search first: it never touches video decode, so nothing can take the device away before it lands
    got_search = False
    try:
        got_search = search_deeplink("s1")
    except Exception as e:
        log("search_deeplink failed", e)
    if not got_search and ensure():
        try:
            got_search = search_by_typing("s2")
        except Exception as e:
            log("search_by_typing failed", e)
    log("SEARCH CAPTURED:", got_search)

    # the player last, because opening a video is what kills this emulator image
    got_player = False
    if ensure():
        try:
            got_player = player_from_home("p1")
        except Exception as e:
            log("player_from_home failed", e)
    if not got_player and ensure():
        try:
            got_player = player_deeplink("p2")
        except Exception as e:
            log("player_deeplink failed", e)
    log("PLAYER CAPTURED:", got_player)
    log("done")


main()
