#!/usr/bin/env bash
# Opt-in diagnostics for a packaged FreeCol distribution. Requires GNU coreutils.
set -euo pipefail
umask 077
unset CDPATH

usage() {
    echo 'Usage: bash bin/freecol-diagnostic.sh --jar FILE [--java EXECUTABLE] [--run-root DIR] [--level LEVEL] -- [FreeCol options]'
}
reject() { echo "$1" >&2; exit 2; }
jar=
java=${JAVA_HOME:+$JAVA_HOME/bin/}java
run_root=${XDG_STATE_HOME:-$HOME/.local/state}/freecol/diagnostics
level=INFO
while (( $# )); do
    case $1 in
        --help) usage; exit 0 ;;
        --) shift; break ;;
        --jar|--java|--run-root|--level)
            (( $# >= 2 )) || reject 'Missing launcher option value.'
            case $1 in
                --jar) jar=$2 ;;
                --java) java=$2 ;;
                --run-root) run_root=$2 ;;
                --level) level=$2 ;;
            esac
            shift 2 ;;
        *) reject 'Unknown launcher option; put FreeCol options after --.' ;;
    esac
done
[[ -n $jar ]] || reject 'Supply --jar for the packaged FreeCol JAR.'
case $level in
    OFF|SEVERE|WARNING|INFO|CONFIG|FINE|FINER|FINEST|ALL) ;;
    *) reject 'Invalid --level; use an uppercase standard JUL level.' ;;
esac
# Commons CLI accepts single-dash long options and partial long names.
# Reject matching tokens even in value positions: never echo their values.
for arg in "$@"; do
    if [[ $arg == -* ]]; then
        option=${arg#-}; option=${option#-}; option=${option%%=*}
        if [[ -n $option && ( log-file == "$option"* || log-level == "$option"*
                || $option == log-file* || $option == log-level* ) ]]; then
            reject 'Native log overrides (including abbreviations) are reserved; use launcher --level.'
        fi
    fi
done
mkdir -p -- "$run_root"
run_root=$(cd -- "$run_root" && pwd -P)
run_dir=$(mktemp -d -- "$run_root/run-$(date -u +%Y%m%dT%H%M%SZ)-XXXXXXXX")
run_id=${run_dir##*/}
printf 'FreeCol diagnostic run: %s\nReport directory: %s\n' "$run_id" "$run_dir" >&2
state=preflight_failed
application_status=not_started
jar_sha256=unavailable
started=$(date -u +%Y-%m-%dT%H:%M:%SZ)
write_report() {
    local launcher_status=$1
    {
        printf 'run_id=%s\nstarted_utc=%s\nstate=%s\n' "$run_id" "$started" "$state" || return 1
        printf 'jar_sha256=%s\nlog_level=%s\n' "$jar_sha256" "$level" || return 1
        printf 'application_exit_status=%s\nlauncher_exit_status=%s\n' "$application_status" "$launcher_status" || return 1
        printf 'native_log_present=%s\n' "$([[ -f $run_dir/freecol.log ]] && echo yes || echo no)" || return 1
    } > "$run_dir/report.tmp" || return 1
    mv -T -- "$run_dir/report.tmp" "$run_dir/report.txt" || return 1
}
finish() {
    local status=$?
    trap - EXIT
    if ! write_report "$status"; then
        printf 'WARNING: final report could not be written for %s\n' "$run_id" >&3 || :
    fi
    printf 'FreeCol run %s: %s; application exit status %s; launcher exit status %s\n' \
        "$run_id" "$state" "$application_status" "$status" >&3 || :
    exit "$status"
}
exec 3>&2
trap finish EXIT
# Prevent JVM option injection (and its automatic environment echo) in both calls.
unset JAVA_TOOL_OPTIONS JDK_JAVA_OPTIONS _JAVA_OPTIONS
exec >> "$run_dir/output.log" 2>&1
jar=$(realpath -e -- "$jar")
[[ -f $jar && -r $jar ]]
# Hash via stdin so filenames, including escaped characters, cannot enter metadata.
jar_sha256=$(sha256sum < "$jar")
jar_sha256=${jar_sha256%% *}
java=$(command -v -- "$java")
java=$(realpath -e -- "$java")
"$java" -version > "$run_dir/jvm-version.txt" 2>&1
# Relative data/schema paths belong to the distribution; relative application
# file arguments are consequently relative to this directory too.
cd -- "$(dirname -- "$jar")"
state=running
write_report pending
child_pid=
interrupted=no
signal_status=0
forward_signal() {
    interrupted=yes
    signal_status=$2
    if [[ -n $child_pid ]]; then
        kill -s "$1" "$child_pid" 2>/dev/null || :
    fi
}
trap 'forward_signal TERM 143' TERM
trap 'forward_signal INT 130' INT
trap 'forward_signal HUP 129' HUP
# Bash async jobs otherwise inherit ignored SIGINT. GNU env resets it before
# exec; explicit stdin keeps pipes and foreground terminal input available.
set +e
env --default-signal=INT --default-signal=QUIT "$java" -jar "$jar" --log-file "$run_dir/freecol.log" --log-level "$level" "$@" <&0 &
child_pid=$!
# A signal between installing traps and assigning $! must also reach the child.
if (( signal_status != 0 )); then
    kill -s "$((signal_status - 128))" "$child_pid" 2>/dev/null || :
fi
while :; do
    interrupted=no
    wait "$child_pid"
    application_status=$?
    [[ $interrupted == yes ]] || break
done
child_pid=
set -e
state=finished
# Restore the caller's stderr for the final run reference, even on failure.
exec 2>&3
if (( signal_status != 0 )); then
    exit "$signal_status"
fi
exit "$application_status"
