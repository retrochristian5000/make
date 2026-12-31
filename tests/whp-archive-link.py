#!/usr/bin/env python3
"""Test the real shell-only builder's selected archive and index handoff."""
import os
from pathlib import Path
import platform
import shlex
import subprocess
import tempfile

ROOT = Path(__file__).resolve().parents[1]
cc = shlex.split(os.environ.get("CC", "cc"))
with tempfile.TemporaryDirectory(prefix="make-archive-") as td:
    work = Path(td)
    src = work / "source"
    build = work / "build"
    (src / "lib").mkdir(parents=True)
    (src / "src").mkdir()
    (build / "lib").mkdir(parents=True)
    (src / "lib/fixture.c").write_text("int required_member(void) { return 42; }\n")
    (src / "src/main.c").write_text(
        "extern int required_member(void);\n"
        "int main(void) { return required_member() != 42; }\n")
    (build / "lib/Makefile").write_text("libgnu_a_OBJECTS = libgnu_a-fixture.o\n")
    (build / "Makefile").write_text("make_OBJECTS = src/main.o\n")
    (build / "config.status").touch()

    # A previous Gnulib imports a member that is no longer in the list.
    stale = work / "stale.c"
    stale.write_text("int removed_member(void) {return 1;}\n")
    subprocess.run(cc + ["-c", str(stale), "-o", str(work / "stale.o")], check=True)
    archive = build / "lib/libgnu.a"
    subprocess.run(["ar", "cr", str(archive), str(work / "stale.o")], check=True)
    old_archive = archive.read_bytes()
    (build / "make").write_bytes(b"previous executable")

    ranlib = work / "ranlib"
    ranlib.write_text("#!/bin/sh\n"
                      "printf '%s\\n' \"$1\" >> " + shlex.quote(str(work / "indexed")) + "\n"
                      'test "${WHP_FAIL_INDEX:-0}" != 1 || exit 7\n'
                      'exec ranlib "$@"\n')
    ranlib.chmod(0o755)
    flags = "crS" if platform.system() == "Linux" else "cr"
    (build / "build.cfg").write_text(f"""top_srcdir='{src}'
prefix=/tmp
exec_prefix=/tmp
CC='{shlex.join(cc)}'
AR=ar
ARFLAGS={flags}
RANLIB='{ranlib}'
OBJEXT=o
EXEEXT=
MAKE_ARM64E=no
""")

    command = ["sh", str(ROOT / "build.sh")]
    result = subprocess.run(command, cwd=build, capture_output=True, text=True)
    assert result.returncode == 0, result.stdout + result.stderr
    assert (work / "indexed").read_text().count("\n") == 1
    members = subprocess.check_output(["ar", "t", str(archive)], text=True)
    assert "libgnu_a-fixture.o" in members and "stale.o" not in members, members
    subprocess.run([str(build / "make")], check=True)
    assert old_archive != archive.read_bytes()
    previous = (archive.read_bytes(), (build / "make").read_bytes())
    (src / "lib/fixture.c").write_text("int required_member(void) { return 1; }\n")
    failed = subprocess.run(command, cwd=build, env=dict(os.environ, WHP_FAIL_INDEX="1"),
                            capture_output=True, text=True)
    assert failed.returncode != 0 and "Index" in failed.stderr, failed.stdout + failed.stderr
    assert (archive.read_bytes(), (build / "make").read_bytes()) == previous
    assert not (build / "lib/libgnu-new.a").exists()
print("Fresh archive, selected indexer, real link/run, and failed-index rollback passed")
