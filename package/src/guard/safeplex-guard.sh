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

case "${1:-daemon}" in
    cleanup)
        am force-stop "$PKG" >/dev/null 2>&1
        find_guard && kill -9 "$OLD_PID"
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

while kill -0 "$GUARD_PID" 2>/dev/null; do
    sleep 1
done
wait "$GUARD_PID"
exit $?
