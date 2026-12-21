#!/bin/bash
# A clean install of the exact APK that was sent to Mahmoud, not a fresh build of the source.
# The question is only: does this file open, move between its tabs, and survive the old "subs" key.
# A missing number or a missing screenshot is a failure, never a pass.
set +e
PKG=app.mahmoud.downloader.trial
APK=${APK:-/tmp/matube-trial.apk}
TEST_TOTAL=0; APP_FAIL=0; HARNESS_ERROR=0
: > result.txt
harnessFail() { HARNESS_ERROR=$((HARNESS_ERROR+1)); echo "HARNESS_ERROR: $*" >> result.txt; summary; adb exec-out screencap -p > harness-failure.png 2>/dev/null; exit 2; }
appFail() { APP_FAIL=$((APP_FAIL+1)); echo "APP_FAIL: $*" >> result.txt; adb exec-out screencap -p > failure.png 2>/dev/null; adb logcat -d -b crash -v brief 2>/dev/null | tail -60 >> result.txt; adb logcat -d -v brief 2>/dev/null | grep -aE "FATAL EXCEPTION|ClassCastException" | tail -40 >> result.txt; exit 1; }
summary() { echo "SUMMARY tests=$TEST_TOTAL app_fail=$APP_FAIL harness_error=$HARNESS_ERROR" >> result.txt; }
alive() { adb shell pidof $PKG 2>/dev/null | tr -d '\r' | grep -q . ; }

[ -s "$APK" ] || harnessFail "the apk is not in the repo at $APK"
APKBYTES=$(wc -c < "$APK" | tr -dc '0-9')
APKMD5=$(md5sum "$APK" | cut -d' ' -f1)
echo "apk [$APK] bytes=$APKBYTES md5=$APKMD5 (source: the file in this repo)" >> result.txt

adb wait-for-device
for s in window_animation_scale transition_animation_scale animator_duration_scale; do adb shell settings put global $s 0; done
SIZE=$(adb shell wm size | grep -o '[0-9]*x[0-9]*' | head -1)
W=${SIZE%x*}; H=${SIZE#*x}
case "$W" in ''|*[!0-9]*) W=1080;; esac
case "$H" in ''|*[!0-9]*) H=2400;; esac
echo "screen ${W}x${H}" >> result.txt

# CHECK 0: a clean install means nothing of this package was on the device
adb uninstall $PKG >> result.txt 2>&1
STILL=$(adb shell pm list packages 2>/dev/null | grep -c "$PKG")
echo "packages matching $PKG after uninstall = $STILL (source: adb shell pm list packages)" >> result.txt
TEST_TOTAL=$((TEST_TOTAL+1))
if [ "$STILL" = "0" ]; then
  echo "CHECK 0 PASS: nothing of $PKG was installed before the test" >> result.txt
else
  echo "CHECK 0 FAIL: $PKG is still installed after uninstall, so this is not a clean install" >> result.txt
  HARNESS_ERROR=$((HARNESS_ERROR+1))
fi

adb install "$APK" >> result.txt 2>&1
INSTALLED=$(adb shell pm list packages 2>/dev/null | grep -c "$PKG")
echo "packages matching $PKG after install = $INSTALLED (source: adb shell pm list packages)" >> result.txt
TEST_TOTAL=$((TEST_TOTAL+1))
if [ "$INSTALLED" = "1" ]; then
  echo "CHECK 1 PASS: the exact apk installed" >> result.txt
else
  echo "CHECK 1 FAIL: the apk did not install" >> result.txt
  HARNESS_ERROR=$((HARNESS_ERROR+1))
  summary; cat result.txt; exit 2
fi

# the first ten seconds of logcat, from a cleared buffer, so the window is the launch itself
adb logcat -c 2>/dev/null
adb shell am start -n $PKG/app.mahmoud.downloader.Main >> result.txt 2>&1
sleep 10
adb logcat -d -v time > first10s.txt 2>/dev/null
echo "first 10 s logcat lines = $(wc -l < first10s.txt) (source: adb logcat -d after adb logcat -c)" >> result.txt
grep -aE "FATAL EXCEPTION|ClassCastException|AndroidRuntime" first10s.txt | tail -20 >> result.txt
adb exec-out screencap -p > home.png
TEST_TOTAL=$((TEST_TOTAL+1))
CRASH=$(grep -ac "FATAL EXCEPTION" first10s.txt)
if [ "$CRASH" = "0" ] && alive; then
  echo "CHECK 2 PASS: the app opened with no FATAL EXCEPTION in the first 10 s and is running" >> result.txt
else
  echo "CHECK 2 FAIL: crash count in the first 10 s = $CRASH, alive=$(alive && echo yes || echo no)" >> result.txt
  APP_FAIL=$((APP_FAIL+1))
fi

# a full minute on the home screen
for i in $(seq 1 12); do
  sleep 5
  alive || { echo "CHECK 3 FAIL: the app died $((i*5)) s after launch" >> result.txt; APP_FAIL=$((APP_FAIL+1)); break; }
done
TEST_TOTAL=$((TEST_TOTAL+1))
if alive; then echo "CHECK 3 PASS: still running 60 s after launch (source: adb shell pidof)" >> result.txt; fi

# every tab: tap it, screenshot it, prove the app is still there, then come back home
tabTap() { # $1 index 0..4, $2 name
  X=$(( W - W * (2 * $1 + 1) / 10 )); Y=$(( H - H / 40 ))
  adb shell input tap $X $Y
  sleep 5
  adb exec-out screencap -p > "tab-$2.png"
  BYTES=$(wc -c < "tab-$2.png" | tr -dc '0-9')
  echo "tab $2 tap ($X,$Y) -> tab-$2.png $BYTES bytes, alive=$(alive && echo yes || echo no)" >> result.txt
  TEST_TOTAL=$((TEST_TOTAL+1))
  if [ "${BYTES:-0}" -lt 20000 ]; then
    echo "CHECK tab-$2 FAIL: the screenshot is ${BYTES:-0} bytes, nothing was drawn" >> result.txt
    APP_FAIL=$((APP_FAIL+1))
  elif alive; then
    echo "CHECK tab-$2 PASS: the tab opened and the app stayed up" >> result.txt
  else
    echo "CHECK tab-$2 FAIL: the app died on this tab" >> result.txt
    APP_FAIL=$((APP_FAIL+1))
  fi
}
tabTap 2 downloads
tabTap 3 files
tabTap 4 more
tabTap 0 home2
tabTap 1 subs
tabTap 0 home3

# the regression: the old "subs" key as a STRING in the app's own prefs, then a cold start
echo "== SEED THE OLD KEY" >> result.txt
adb shell am force-stop $PKG
adb shell "run-as $PKG mkdir -p shared_prefs" >> result.txt 2>&1
adb shell "run-as $PKG sh -c 'printf \"<?xml version=\\\"1.0\\\" encoding=\\\"utf-8\\\" standalone=\\\"yes\\\" ?>\\n<map>\\n    <string name=\\\"subs\\\">[{\\\"id\\\":\\\"c1\\\",\\\"name\\\":\\\"channel\\\"}]</string>\\n</map>\\n\" > shared_prefs/matube.xml'" >> result.txt 2>&1
SEEDED=$(adb shell "run-as $PKG cat shared_prefs/matube.xml" 2>/dev/null | tr -d '\r' | grep -c 'name="subs"')
echo "seeded lines with name=subs = $SEEDED (source: adb shell run-as $PKG cat shared_prefs/matube.xml)" >> result.txt
TEST_TOTAL=$((TEST_TOTAL+1))
if [ "$SEEDED" -ge 1 ]; then
  echo "CHECK 4 PASS: the old subs key is in the app's own storage" >> result.txt
else
  echo "CHECK 4 FAIL: could not seed the old subs key, so the regression was never tested" >> result.txt
  HARNESS_ERROR=$((HARNESS_ERROR+1))
fi
adb logcat -c 2>/dev/null
adb shell am start -n $PKG/app.mahmoud.downloader.Main >> result.txt 2>&1
SECS=0
for i in $(seq 1 20); do
  sleep 3; SECS=$((SECS+3))
  alive || { echo "CHECK 5 FAIL: the app died ${SECS}s after starting with the old subs key" >> result.txt; APP_FAIL=$((APP_FAIL+1)); break; }
done
TEST_TOTAL=$((TEST_TOTAL+1))
if alive; then
  echo "CHECK 5 PASS: the app opened and stayed up ${SECS}s with the old subs key present (source: adb shell pidof)" >> result.txt
  adb exec-out screencap -p > after-seed.png
else
  adb logcat -d -v brief 2>/dev/null | grep -aE "FATAL EXCEPTION|ClassCastException" | tail -30 >> result.txt
fi

summary
cat result.txt
