#!/system/bin/sh
# SAFE PLEX standalone guard service (NEMESIS-launched, root).
#
# Runs the Java guard under app_process. The guard reads the head unit's own
# factory vehicle services and force-stops Plex unless the car is confirmed
# parked. It never modifies any vehicle state.
#
# Bookkeeping under $DIR must never keep the guard from starting: NEMESIS gives
# up on a service after 5 quick exits, across reboots, and Plex would then run
# unguarded. So there is no lock; a new guard replaces the one before it. Two
# guards at once are harmless, as each only blocks Plex.
#
# NEMESIS stops a service by killing this shell. The guard itself deliberately
# keeps running then, so Plex is never left unguarded; "cleanup" (preuninstall)
# or the next start ends it.

export PATH=/system/bin:/system/xbin:/sbin:/vendor/bin
umask 022

PKG=com.plexapp.android
DIR=/data/local/safe-plex
APP_PROCESS=/system/bin/app_process
AUTOMOTIVE_JAR=/system/framework/automotive.jar
HCAN_JAR=/system/framework/com.hkmc.ext.hcan.jar
PACKAGES=/data/system/packages.list
NET_CHAIN=safeplex_net
ROUTES=/proc/net/route
PROCS=/proc

HERE="${0%/*}"
case "$HERE" in
    /*) ;;
    *) HERE="$PWD/$HERE" ;;
esac
cd "$HERE/.." || exit 1
GUARD_JAR="guard/safeplex-guard.jar"

[ -r "$GUARD_JAR" ] || { echo "SAFE PLEX guard jar missing: $GUARD_JAR"; exit 1; }
[ -x "$APP_PROCESS" ] || { echo "SAFE PLEX app_process missing: $APP_PROCESS"; exit 1; }
CURRENT_BOOT=
read -r CURRENT_BOOT < /proc/sys/kernel/random/boot_id
mkdir -p "$DIR" && chmod 755 "$DIR" || echo "SAFE PLEX cannot prepare $DIR; continuing"

# Sets START to the start time of process $1 (field 22 of its stat), which with
# the boot id tells it from a later process that was given the same pid.
start_time() {
    START=
    STAT=
    [ -r "/proc/$1/stat" ] && read -r STAT < "/proc/$1/stat"
    [ -n "$STAT" ] || return 1
    set -- ${STAT##*\) }
    [ $# -ge 20 ] || return 1
    shift 19
    START=$1
}

# Sets OLD_PID to the recorded guard if that very process is still running.
find_guard() {
    OLD_PID=
    OLD_BOOT=
    OLD_START=
    [ -r "$DIR/state" ] || return 1
    while IFS='=' read -r KEY VALUE; do
        case "$KEY" in
            boot_id) OLD_BOOT=$VALUE ;;
            pid) OLD_PID=$VALUE ;;
            starttime) OLD_START=$VALUE ;;
        esac
    done < "$DIR/state"
    case "$OLD_PID" in
        ''|*[!0-9]*) OLD_PID= ;;
    esac
    if [ -n "$OLD_PID" ] && [ -n "$OLD_START" ] && [ -n "$CURRENT_BOOT" ] \
            && [ "$OLD_BOOT" = "$CURRENT_BOOT" ] \
            && start_time "$OLD_PID" && [ "$START" = "$OLD_START" ]; then
        return 0
    fi
    OLD_PID=
    return 1
}

write_state() {
    start_time "$GUARD_PID"
    read -r UP REST < /proc/uptime
    {
        echo "version=1"
        echo "boot_id=$CURRENT_BOOT"
        echo "ready=$1"
        echo "uptime=$UP"
        echo "pid=$GUARD_PID"
        echo "starttime=$START"
    } > "$DIR/state.new" || return 1
    chmod 644 "$DIR/state.new" || return 1
    mv "$DIR/state.new" "$DIR/state"
}

# BEGIN wifi-only
# Plex may use Wi-Fi (wlan0) and loopback only, never the car's own cellular
# links (rmnet*). The rules match Plex's uid, so no other app is affected.
# They vanish at a reboot, and a reinstall changes the uid, so the main loop
# keeps checking. A failure here is logged and retried; it never stops the guard.
plex_uid() {
    PLEX_UID=
    [ -r "$PACKAGES" ] || return 1
    while read -r NAME ID REST; do
        [ "$NAME" = "$PKG" ] && PLEX_UID=$ID
    done < "$PACKAGES"
    case "$PLEX_UID" in
        ''|*[!0-9]*) PLEX_UID=; return 1 ;;
    esac
}

wifi_only_ok() {
    "$1" -C OUTPUT -j "$NET_CHAIN" 2>/dev/null \
        && "$1" -C "$NET_CHAIN" -m owner --uid-owner "$PLEX_UID" -j REJECT 2>/dev/null
}

wifi_only() {
    plex_uid || return 0
    for IPT in iptables ip6tables; do
        wifi_only_ok "$IPT" && continue
        "$IPT" -N "$NET_CHAIN" 2>/dev/null
        "$IPT" -F "$NET_CHAIN"
        "$IPT" -A "$NET_CHAIN" -o lo -j RETURN
        "$IPT" -A "$NET_CHAIN" -o wlan0 -j RETURN
        "$IPT" -A "$NET_CHAIN" -m owner --uid-owner "$PLEX_UID" -j REJECT
        "$IPT" -C OUTPUT -j "$NET_CHAIN" 2>/dev/null \
            || "$IPT" -I OUTPUT -j "$NET_CHAIN"
        if wifi_only_ok "$IPT"; then
            echo "SAFE PLEX $IPT: Plex uid $PLEX_UID limited to Wi-Fi"
            NET_FAILED=
        elif [ -z "$NET_FAILED" ]; then
            echo "SAFE PLEX $IPT: cannot limit Plex to Wi-Fi; retrying"
            NET_FAILED=1
        fi
    done
}

wifi_only_remove() {
    for IPT in iptables ip6tables; do
        "$IPT" -D OUTPUT -j "$NET_CHAIN" 2>/dev/null
        "$IPT" -F "$NET_CHAIN" 2>/dev/null
        "$IPT" -X "$NET_CHAIN" 2>/dev/null
    done
}
# END wifi-only

# BEGIN wifi-notice
# Tells the user when Plex is on screen without Wi-Fi. The message runs in a
# process of its own; whatever happens to it, the guard is not affected.

# Wi-Fi counts as connected once wlan0 has a route, so has an address. If that
# cannot be read, say nothing rather than something wrong.
wifi_connected() {
    [ -r "$ROUTES" ] || return 0
    while read -r IFACE REST; do
        [ "$IFACE" = wlan0 ] && return 0
    done < "$ROUTES"
    return 1
}

# Sets PLEX_PID to Plex's main process if it is in the foreground.
plex_on_screen() {
    PLEX_PID=
    for P in "$PROCS"/[0-9]*; do
        CMD=
        { read -r CMD < "$P/cmdline"; } 2>/dev/null
        [ "$CMD" = "$PKG" ] || continue
        ADJ=
        { read -r ADJ < "$P/oom_score_adj"; } 2>/dev/null
        [ "$ADJ" = 0 ] && PLEX_PID=${P##*/} && return 0
    done
    return 1
}

# Called every 5 seconds. Plex must be on screen at two checks in a row: one
# that the guard is about to stop does not live that long. Then every 30 s.
wifi_notice() {
    SEEN_PID=$PLEX_PID
    if wifi_connected || ! plex_on_screen; then
        PLEX_PID=
        NOTICE_WAIT=0
        return 0
    fi
    [ "$PLEX_PID" = "$SEEN_PID" ] || { NOTICE_WAIT=0; return 0; }
    if [ "$NOTICE_WAIT" -gt 0 ]; then
        NOTICE_WAIT=$((NOTICE_WAIT - 1))
        return 0
    fi
    NOTICE_WAIT=5
    echo "SAFE PLEX: Plex is open without Wi-Fi; showing the message"
    "$APP_PROCESS" -Djava.class.path="$GUARD_JAR" /system/bin \
        dev.geekd4dlabs.safeplex.WifiNotice "$PLEX_PID" &
}
# END wifi-notice

case "${1:-daemon}" in
    cleanup)
        am force-stop "$PKG" >/dev/null 2>&1
        find_guard && kill -9 "$OLD_PID"
        wifi_only_remove
        rm -f "$DIR/state" "$DIR/state.new"
        # The lock of 1.2.1 and earlier.
        rm -f "$DIR/lock/pid" "$DIR/lock/boot"
        [ -d "$DIR/lock" ] && rmdir "$DIR/lock"
        rmdir "$DIR" 2>/dev/null
        exit 0 ;;
    daemon) ;;
    *) echo "Use daemon or cleanup"; exit 1 ;;
esac

case "$(getprop ro.build.version.sdk)" in
    19) ;;
    *) echo "SAFE PLEX requires the validated API 19 head unit; found $(getprop ro.build.version.sdk)."
    exit 1 ;;
esac
[ -r "$AUTOMOTIVE_JAR" ] || { echo "SAFE PLEX missing $AUTOMOTIVE_JAR"; exit 1; }
[ -r "$HCAN_JAR" ] || { echo "SAFE PLEX missing $HCAN_JAR"; exit 1; }

find_guard

"$APP_PROCESS" -Djava.class.path="$GUARD_JAR" /system/bin \
    dev.geekd4dlabs.safeplex.StandaloneGuard &
GUARD_PID=$!
kill -0 "$GUARD_PID" 2>/dev/null || { echo "SAFE PLEX guard exited immediately"
exit 1; }
write_state 1 || echo "SAFE PLEX cannot write $DIR/state; continuing"
# Its replacement starts blocked and stops any Plex launched while it loads.
[ -n "$OLD_PID" ] && kill -9 "$OLD_PID"

TICK=0
NET_FAILED=
PLEX_PID=
NOTICE_WAIT=0
while kill -0 "$GUARD_PID" 2>/dev/null; do
    [ "$TICK" -eq 0 ] && { wifi_only; wifi_notice; }
    TICK=$(( (TICK + 1) % 5 ))
    sleep 1
done
wait "$GUARD_PID"
exit $?
