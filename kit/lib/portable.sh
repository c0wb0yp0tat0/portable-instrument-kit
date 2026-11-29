#!/usr/bin/env bash
# portable.sh — the single place that knows a seat may not be Linux, POSIX, or GNU.
#
#   . "$(dirname "$0")/lib/portable.sh"      # from a script in kit/
#
# Every kit script sources this instead of re-deriving the same conversions. The rule it encodes,
# learned the expensive way across five separate failures in one night:
#
#   A path exists in the SHELL's namespace and in the NATIVE INTERPRETER's namespace, and they are
#   not the same namespace. Convert ONCE, at the boundary, immediately before the native process
#   sees it — and never pass a bare shell path to a native binary.
#
# Symptoms this prevents, all of which look like something else:
#   python.exe  rc=2 "can't open file"      -> reads as a missing script
#   FileNotFoundError '\d\a\...'            -> reads as a missing data file
#   shlex.split eating C:\Users\...         -> reads as a malformed command line
#   /tmp written by bash, \tmp read by python -> reads as a race or a lost file
#
# It also shims the GNU utilities that macOS and Git Bash do not ship, and makes `flock` optional
# where it is absent (a single-tenant CI seat runs one job at a time by construction).

: "${HOME:=$(getent passwd "$(id -u)" 2>/dev/null | cut -d: -f6)}"
: "${HOME:=/root}"

# --- namespace conversion -----------------------------------------------------
# pypath <path>  -> a path the NATIVE interpreter on this seat can open.
pypath() {
    if command -v cygpath >/dev/null 2>&1; then
        cygpath -w "$1"
    else
        printf '%s' "$1"
    fi
}

# Once a path has been converted, MSYS must not convert it again; a second pass turns
# C:\a\b into garbage. Set these only where conversion is available.
if command -v cygpath >/dev/null 2>&1; then
    export MSYS2_ARG_CONV_EXCL='*'
    export MSYS_NO_PATHCONV=1
fi

# Convert this script's own directory once; PYHERE is the form native interpreters can open.
PYHERE=$(pypath "$(cd "$(dirname "${BASH_SOURCE[1]:-$0}")" && pwd)")

# --- userland shims -----------------------------------------------------------
if ! command -v sha256sum >/dev/null 2>&1 && command -v shasum >/dev/null 2>&1; then
    sha256sum() { shasum -a 256 "$@"; }
fi

if ! command -v timeout >/dev/null 2>&1; then
    timeout() { [ "$1" = "-k" ] && shift 2 || shift; "$@"; }
fi

# flock_or_run <lockfile> <command...> — serialise where flock exists, run directly where it does
# not. Claiming serialisation without a lock would be wrong; saying so is the honest form.
flock_or_run() {
    local lock=$1; shift
    if command -v flock >/dev/null 2>&1; then
        exec 9>"$lock" || return 2
        flock -n 9 || { echo "BUSY: another operation holds $lock" >&2; return 4; }
        "$@"
    else
        echo "portable: flock absent — running unlocked (single-tenant seat)" >&2
        "$@"
    fi
}

# --- interpreter as a command line -------------------------------------------
# PYTHON may be a command LINE ("uv run --no-project --python 3.15.2 -- python"), so it must be
# word-split, never quoted as a single token.
run_py() { ${PYTHON:-python3} "$@"; }
