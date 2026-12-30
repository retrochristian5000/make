#!/bin/sh
# Verify a thin ARM64e Mach-O executable, including capability-bit variants.
# Byte order is explicit; no host architecture or lipo output assumptions.
set -eu
test "$#" -eq 1 || exit 1
header=$(LC_ALL=C od -An -v -t x1 -N 16 "$1") || exit 1
set -- $header
test "$#" -eq 16 || exit 1
test "$1 $2 $3 $4 $5 $6 $7 $8 $9 ${10} ${11}" = \
     "cf fa ed fe 0c 00 00 01 02 00 00" &&
test "${13} ${14} ${15} ${16}" = "02 00 00 00"
