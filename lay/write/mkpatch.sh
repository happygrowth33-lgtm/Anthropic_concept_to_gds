#!/bin/sh
# Writes patches/<name>.patch: what we changed in the files given, against base/ = the files of the repository at the last "go.py sync". Not
# against the repository itself: a change that its owner has made since then would be taken back. A file that is not in base/ is a new one.
# mkpatch.sh <name> <file> ...
S=$(cd "$(dirname "$0")/../.." && pwd)
n=$1; shift; o=lay/write/patches/$n.patch; : > $o
for f in "$@"; do diff -uN --label a/$f --label b/$f lay/write/base/$f $f >> $o; done
grep -c '^@@' $o
