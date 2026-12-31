#!/usr/bin/env python3
"""Exercise the actual shell-only linker and Mach-O ABI gate."""
from pathlib import Path
import struct
import subprocess
import tempfile

ROOT = Path(__file__).resolve().parents[1]

def check_build(root, subtype, filetype=2, magic=0xFEEDFACF):
    tree = root / "build"
    tree.mkdir()
    (tree / "lib").mkdir()
    (tree / "lib/Makefile").write_text("libgnu_a_OBJECTS = libgnu_a-fixture.o\n")
    (tree / "Makefile").write_text("make_OBJECTS = src/main.o\n")
    (tree / "config.status").touch()
    cc = root / "cc"
    cc.write_text("""#!/usr/bin/env python3
import os, pathlib, struct, sys
args = sys.argv[1:]
out = pathlib.Path(args[args.index('-o') + 1])
if '-c' in args:
    out.touch()
else:
    assert '-arch' in args and args[args.index('-arch') + 1] == 'arm64e', args
    assert './lib/libgnu.a' in args and '-lgnu' not in args, args
    assert '-lfixtureloadavg' in args, args
    out.write_bytes(struct.pack('<IIII', %d, 0x0100000C, %d, %d))
""" % (magic, subtype, filetype))
    cc.chmod(0o755)
    ar = root / "ar"
    ar.write_text('#!/bin/sh\ntouch "$2"\n')
    ar.chmod(0o755)
    (tree / "build.cfg").write_text(f"""top_srcdir='{ROOT}'
prefix=/tmp
exec_prefix=/tmp
CC='{cc}'
AR='{ar}'
ARFLAGS=rc
RANLIB=:
CPPFLAGS='-arch arm64e'
LDFLAGS='-L/obsolete'
LOADLIBES='-lfixtureloadavg'
OBJEXT=o
EXEEXT=
MAKE_ARM64E=yes
""")
    (tree / "make").write_text("previous usable binary")
    result = subprocess.run(["/bin/sh", str(ROOT / "build.sh")], cwd=tree,
                            capture_output=True, text=True)
    good = (((subtype & 0xFFFFFF) == 2) and filetype == 2
            and magic == 0xFEEDFACF)
    assert (result.returncode == 0) == good, result.stdout + result.stderr
    if good:
        assert (tree / "make").read_bytes()[:4] == b'\xcf\xfa\xed\xfe'
    else:
        assert "expected a thin arm64e" in result.stderr, result.stderr
        assert (tree / "make").read_text() == "previous usable binary"
        assert not (tree / "makenew").exists()

for case in [(2,), (0x80000002,), (0,), (2, 1), (2, 2, 0xCAFEBABE)]:
    with tempfile.TemporaryDirectory() as directory:
        check_build(Path(directory), *case)
print("5 shell-link ABI and preservation cases passed")
