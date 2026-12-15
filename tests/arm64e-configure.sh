#!/bin/sh
# SPDX-License-Identifier: GPL-3.0-or-later
# Exercise the actual Make configure ABI probe without linking a Darwin binary.
set -eu
src=$(CDPATH= cd -- "$(dirname -- "$0")/.." && pwd)
work=$(mktemp -d "${TMPDIR:-/tmp}/make-arm64e.XXXXXX")
trap 'rm -rf "$work"' EXIT HUP INT TERM
cd "$work"

cat > configure.ac <<'EOF'
AC_INIT([make-abi-probe], [1])
AC_PROG_CC
host=$TEST_HOST
host_cpu=${host%%-*}
CFLAGS=$TEST_FLAGS
EOF
sed -n '/^# Let the makefile know what our build host is\./,/^AC_SUBST(\[MAKE_HOST\])/p' "$src/configure.ac" >> configure.ac
cat >> configure.ac <<'EOF'
AC_MSG_NOTICE([MAKE_HOST=$MAKE_HOST])
AC_OUTPUT
EOF
"${AUTOCONF:-autoconf}"

check() {
    if TEST_HOST="$1" TEST_FLAGS="--target=$2" CC="${CLANG:-clang}" \
        CFLAGS= CPPFLAGS= LDFLAGS= LIBS= ./configure > output 2>&1; then
        test "$3" != fail
        grep -Fx "configure: MAKE_HOST=$3" output
    else
        test "$3" = fail
        grep -F 'arm64e macOS host requested' output
    fi
}

check aarch64-apple-darwin23.0.0 arm64e-apple-macosx14.0 arm64e-apple-darwin23.0.0
check aarch64-apple-darwin23.0.0 arm64-apple-macosx14.0 aarch64-apple-darwin23.0.0
check arm64e-apple-darwin23.0.0 arm64e-apple-macosx14.0 arm64e-apple-darwin23.0.0
check arm64e-apple-darwin23.0.0 arm64-apple-macosx14.0 fail
check arm64e-apple-darwin23.0.0 arm64e-apple-ios17.0 fail
check aarch64-unknown-linux-gnu aarch64-unknown-linux-gnu aarch64-unknown-linux-gnu
check arm64e-apple-ios17.0 arm64e-apple-ios17.0 arm64e-apple-ios17.0
check arm64ec-pc-mingw32 arm64ec-pc-windows-msvc arm64ec-pc-mingw32
check aarch64-apple-macosx14.0 arm64e-apple-macosx14.0 arm64e-apple-macosx14.0
