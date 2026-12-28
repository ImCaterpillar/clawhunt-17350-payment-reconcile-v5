#!/bin/sh
set -eu
here=$(CDPATH= cd -- "$(dirname -- "$0")" && pwd)
if [ "$#" -gt 0 ]; then
    # Author-side CLI, kept separate from the candidate's container entry point.
    exec python3 "$here/reference.py" "$@"
fi
# Harbor runs this script with no arguments during the oracle step.
test -f /task/environment/starter/main.py
test -f /task/solution/solve.sh
install -m 0644 "$here/reference.py" /task/environment/starter/main.py
