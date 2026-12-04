#!/bin/sh
# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 Adrian Ferguson
set -eu
umask 077
mode=$1
port=$2
relay_port=$3
pose=$4
stage=/tmp/t6
mkdir /tmp/stillwatch
cd /tmp/stillwatch
cp "$stage"/* .
mkdir audio t6-hooks
mv question*.wav recorded-question*.wav audio/
chmod 755 audio t6-hooks
chmod 644 audio/*.wav room-local.json t6-privacy.py
mv t6-site.py t6-hooks/sitecustomize.py
chmod 644 t6-hooks/sitecustomize.py

if [ -f sw-web ]; then
    chmod 755 sw-web
    chmod 644 web_*.py *.html *.css *.js
fi

if [ "$pose" = fixture ]; then
    touch /tmp/t6-pose-fixture
elif ! python3 -B -c 'import mediapipe, numpy, PIL' >/dev/null 2>&1; then
    if ! apk add --quiet python3-mediapipe-cpu >/tmp/t6-package.log 2>&1; then
        printf '%s\n' 'FAIL T6 vision package is unavailable in this image'
        exit 1
    fi
fi

mkdir -p /etc/stillwatch
cat >/etc/stillwatch/contacts.conf <<CONTACTS
RELAY_URL=http://10.0.2.2:$relay_port
HOME_ID=t6
HOME_KEY=AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA
CONTACT_EMAIL=family@example.invalid
SMTP_URL=smtp://10.0.2.2:$relay_port
CONTACTS
chown 7102:7102 /etc/stillwatch/contacts.conf
chmod 711 /etc/stillwatch
chmod 600 /etc/stillwatch/contacts.conf

cat >t6-player <<'PLAYER'
#!/bin/sh
for arg do clip=$arg; done
cp "$clip" /tmp/stillwatch/run/voice/t6-question.wav
PLAYER
chmod 755 t6-player

for role in vision voice web; do
    mkdir "/tmp/t6-$role"
done
chown 7102:7102 /tmp/t6-voice
chown 7103:7102 /tmp/t6-web

PYTHONPATH=/tmp/stillwatch/t6-hooks SW_VOICE_PLAYER=/tmp/stillwatch/t6-player \
    SW_REPAIR_LIMIT=1200/min sh ./start.sh "$mode" "http://10.0.2.2:$port/stream.mjpg" \
    </dev/null >/tmp/t6-monitor.log 2>&1 &
printf '%s\n' "$mode" >/tmp/t6-mode
