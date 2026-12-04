#!/bin/sh
# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 Adrian Ferguson
set -eu
umask 077

mode=${1:?usage: start.sh stock|typed CAMERA_URL}
camera=${2:?usage: start.sh stock|typed CAMERA_URL}
python=$(command -v python3)
case "$mode" in stock|typed) ;; *) exit 2 ;; esac
case "$camera" in http://*) ;; *) exit 2 ;; esac
case "$camera" in *[!a-zA-Z0-9:/._%-]*) exit 2 ;; esac
cd /tmp/stillwatch
chmod 755 .
for part in sw-local sw-guard sw-camera sw-notify sw-voice; do
    test -f "$part"
    chmod 755 "$part"
done
chmod 644 sw_msgs.py
test -f sw-vision.py

mkdir -p run
chmod 711 run
for part in guard notify voice; do
    mkdir -p "run/$part"
    chown 7102:7102 "run/$part"
    chmod 700 "run/$part"
done
chmod 710 run/guard
mkdir -p run/web
chown 7103:7102 run/web
chmod 710 run/web
# Vision (root) writes the family picture here and gives each one to the web user, mode 0600.
mkdir -p run/picture
chown 0:0 run/picture
chmod 711 run/picture
if [ ! -f run/web/room-local.json ]; then
    cp room-local.json run/web/room-local.json
fi
chown 7103:7102 run/web/room-local.json
chmod 640 run/web/room-local.json
if [ -f run/guard/web-history.json ] && [ ! -f run/web/web-history.json ]; then
    mv run/guard/web-history.json run/web/web-history.json
    chown 7103:7102 run/web/web-history.json
fi

voice_output=
if [ -n "${SW_VOICE_PLAYER:-}" ]; then
    case "$SW_VOICE_PLAYER" in /*) ;; *) exit 2 ;; esac
    case "$SW_VOICE_PLAYER" in *[!a-zA-Z0-9/._-]*) exit 2 ;; esac
    voice_output="--speech files --player $SW_VOICE_PLAYER"
fi

if [ ! -e frame-ready ]; then
    mkfifo frame-ready
    chown 7101:7101 frame-ready
fi
test -p frame-ready
chmod 600 frame-ready

web=
if [ -x sw-web ]; then
    web='<SLM:member>sw-web</SLM:member>'
fi

role_tag() {
    if [ "$mode" = typed ]; then
        printf '<SLM:type>%s</SLM:type><SLM:user>%s</SLM:user>' "$1" "$2"
    fi
}

config=$(mktemp /tmp/stillwatch/run/release.XXXXXXXX)
trap 'rm -f "$config"' EXIT
sed -e "s|@MODE@|$mode|g" -e "s|@CAMERA_URL@|$camera|" \
    -e "s|@PYTHON@|$python|g" \
    -e "s|@CAMERA_TYPE@|$(role_tag sw_camera 7101:7101)|" \
    -e "s|@VISION_TYPE@|$(role_tag sw_vision 0:0)|" \
    -e "s|@GUARD_TYPE@|$(role_tag sw_guard 7102:7102)|" \
    -e "s|@NOTIFY_TYPE@|$(role_tag sw_notify 7102:7102)|" \
    -e "s|@VOICE_TYPE@|$(role_tag sw_voice 7102:7102)|" \
    -e "s|@WEB_TYPE@|$(role_tag sw_web 7103:7102)|" \
    -e "s|@WATCH_TYPE@|$(role_tag sw_frame_watch 0:0)|" \
    -e "s|@VOICE_OUTPUT@|$voice_output|" \
    -e "s|@WEB_MEMBER@|$web|" release.conf >"$config"

if [ "$mode" = typed ]; then
    on -T sw_monitor slm -n /dev/slm-stillwatch -R "${SW_REPAIR_LIMIT:-60/min}" -s release "$config"
else
    slm -n /dev/slm-stillwatch -R "${SW_REPAIR_LIMIT:-60/min}" -s release "$config"
fi
