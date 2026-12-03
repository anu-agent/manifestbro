#!/bin/sh
# The race payload runs us as root with the launcher's address as the only
# argument (so we can contact our python script):
# we run autoroot.sh with its output going to autoroot.log, push the
# race logs to the launcher, and ping it our exit code over http - the TV is
# busy installing, so the ping is the only answer the launcher waits for.
SERVER="$1"
BASE=$(cd "$(dirname "$0")" && pwd)
sh "$BASE/autoroot.sh" >"$BASE/autoroot.log" 2>&1
rc=$?
# push the logs before the done ping, so they arrive before the launcher can
# wrap up - and they can be the only copy it ever gets, because autoroot may
# have removed the devmode app, and with it the launcher's ssh to the TV (TODO: NOT CONFIRMED that removed devmode = removed dev SSH before we reboot the TV)
for f in "$BASE/autoroot.log" "$BASE/root.log" "$BASE/helper.log" /tmp/flipperbro-root.log; do
  [ -f "$f" ] && curl -s -m 10 --data-binary @"$f" "$SERVER/logs?name=$(basename "$f")" >/dev/null 2>&1
done
curl -s -m 10 "$SERVER/done?rc=$rc" >/dev/null 2>&1
