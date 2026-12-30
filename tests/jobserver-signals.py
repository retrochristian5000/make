#!/usr/bin/env python3
"""Compile the fork's actual jobserver wait code with native host signals.

This intentionally isolates the OS-facing routines from the heavyweight
Autotools/gnulib bootstrap, and exercises both selectable signal paths.
"""
import os
from pathlib import Path
import subprocess
import tempfile

root = Path(__file__).resolve().parents[1]
posix = (root / "src/posixos.c").read_text()
job = (root / "src/job.c").read_text()
wait_start = posix.index("#ifdef HAVE_PSELECT\n\n/* Use pselect()")
wait_end = posix.index("#endif /* HAVE_PSELECT */", wait_start) + len("#endif /* HAVE_PSELECT */")
wait_code = posix[wait_start:wait_end]
handler_start = job.index("static unsigned int dead_children = 0;")
handler_end = job.index("extern pid_t shell_function_pid;", handler_start)
handler_code = job[handler_start:handler_end]
header = r"""
#define _POSIX_C_SOURCE 200809L
#include <errno.h>
#include <fcntl.h>
#include <signal.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/select.h>
#include <sys/types.h>
#include <time.h>
#include <unistd.h>
#include <sys/wait.h>
#define UNUSED __attribute__((unused))
#define MK_OS_OS2 0
#define _(x) (x)
#define DB(a,b) do {} while (0)
#define O(a,b,c) do { fputs(c, stderr); exit(12); } while (0)
#define EINTRLOOP(v,c) while (((v)=(c)) == -1 && errno == EINTR)
static void pfatal_with_name(const char *s) { perror(s); exit(13); }
static int job_fds[2];
static int lose_token;
static volatile sig_atomic_t close_on_child;
#ifndef HAVE_PSELECT
static int job_rfd;
#endif
static void jobserver_signal(void) {
  /* A signal handler may call a function that changes errno. */
#ifndef HAVE_PSELECT
  if (close_on_child) {
    close(job_rfd);
    job_rfd = -1;
  }
#endif
  errno = EBADF;
}
static ssize_t test_read(int fd, void *buf, size_t count) {
  if (lose_token) {
    lose_token = 0;
    errno = EAGAIN;
    return -1;
  }
  return read(fd, buf, count);
}
#define read test_read
"""
main = r"""
int main(int argc, char **argv) {
  int rc;
  char token = '+';
  if (argc != 2) return 1;
  if (!strcmp(argv[1], "errno")) {
    errno = EAGAIN;
    child_handler(SIGCHLD);
    return errno == EAGAIN ? 0 : 2;
  }
  if (pipe(job_fds) != 0) return 3;
#ifndef HAVE_PSELECT
  job_rfd = dup(job_fds[0]);
  if (job_rfd == -1) return 4;
#else
  if (fcntl(job_fds[0], F_SETFL, O_NONBLOCK) == -1) return 4;
#endif
  if (!strcmp(argv[1], "eof")) {
    close(job_fds[1]);
    errno = 0;
    return jobserver_acquire(0);  /* fatal exit required */
  }
  if (!strcmp(argv[1], "child")) {
    struct sigaction sa = {0};
    sigset_t child_set;
    sigemptyset(&sa.sa_mask);
    sa.sa_handler = child_handler;
    if (sigaction(SIGCHLD, &sa, NULL) != 0) return 8;
#ifdef HAVE_PSELECT
    sigemptyset(&child_set);
    sigaddset(&child_set, SIGCHLD);
    if (sigprocmask(SIG_BLOCK, &child_set, NULL) != 0) return 8;
#endif
    close_on_child = 1;
    pid_t pid = fork();
    if (pid == -1) return 8;
    if (pid == 0) {
      struct timespec delay = {0, 100000000L};
      nanosleep(&delay, NULL);
      _exit(0);
    }
    rc = jobserver_acquire(0);
    int status;
    pid_t waited;
    EINTRLOOP(waited, waitpid(pid, &status, 0));
    return rc == 0 && waited == pid && WIFEXITED(status)
           && WEXITSTATUS(status) == 0 ? 0 : 9;
  }
  if (!strcmp(argv[1], "sniped")) {
    if (write(job_fds[1], &token, 1) != 1) return 5;
    lose_token = 1;
    return jobserver_acquire(1) == 0 &&
           jobserver_acquire(1) == 1 ? 0 : 10;
  }
  if (!strcmp(argv[1], "token")) {
    if (write(job_fds[1], &token, 1) != 1) return 5;
    return jobserver_acquire(1) == 1 ? 0 : 6;
  }
  /* No token: the one-second wake must return to the scheduler. */
  struct timespec start, end;
  clock_gettime(CLOCK_MONOTONIC, &start);
  rc = jobserver_acquire(1);
  clock_gettime(CLOCK_MONOTONIC, &end);
  double seconds = (end.tv_sec-start.tv_sec) + (end.tv_nsec-start.tv_nsec)/1e9;
  printf("timeout return=%d after %.3fs\n",rc,seconds);
  return rc == 0 && seconds >= 0.8 && seconds < 2.5 ? 0 : 7;
}
"""
with tempfile.TemporaryDirectory(prefix="make-jobserver-") as tmp:
    tmp = Path(tmp)
    for mode in ("traditional", "pselect"):
        src = tmp / (mode + ".c")
        exe = tmp / mode
        src.write_text(header + handler_code + wait_code + main)
        flags = ["-DHAVE_PSELECT"] if mode == "pselect" else []
        subprocess.run([os.environ.get("CC", "cc"), "-std=c99", *flags,
                        str(src), "-o", str(exe)], check=True)
        for case, expected in (("timeout", 0), ("token", 0),
                               ("eof", 12), ("errno", 0),
                               ("child", 0), ("sniped", 0)):
            result = subprocess.run([str(exe), case], capture_output=True,
                                    text=True, timeout=4)
            if result.returncode != expected:
                raise AssertionError((mode, case, result.returncode,
                                      result.stdout, result.stderr))
            print(mode, case, result.stdout.strip() or "passed")

# Exercise the nonblocking wait/reap fragment with one injected EINTR followed
# by real waitpid calls on children created by this test.
wait_start = job.index("#ifdef WAIT_NOHANG\n              if (!block)\n", job.index("/* No remote children."))
wait_end = job.index("\n#endif /* !MK_OS_VMS */", wait_start)
reap_wait = job[wait_start:wait_end]
decode_start = job.index("              exit_code = ", job.index("/* We got a child exit;"))
decode_end = job.index("\n            }", decode_start)
decode = job[decode_start:decode_end]
reap_header = r"""
#define _POSIX_C_SOURCE 200809L
#include <errno.h>
#include <signal.h>
#include <stdio.h>
#include <stdlib.h>
#include <sys/wait.h>
#include <time.h>
#include <unistd.h>
#ifndef WCOREDUMP
#define WCOREDUMP(x) ((x)&0x80)
#endif
#define EINTRLOOP(v,c) while (((v)=(c)) == -1 && errno == EINTR)
static int attempts;
static pid_t interrupted_waitpid(pid_t pid, int *status, int options) {
  if (++attempts == 1) {
    errno = EINTR;
    return -1;
  }
  return waitpid(pid, status, options);
}
#define WAIT_NOHANG(status) interrupted_waitpid(-1,status,WNOHANG)
int main(int argc, char **argv) {
  int status, exit_code, exit_sig, coredump, block = 0;
  pid_t pid, child = fork();
  if (child == -1) return 1;
  if (child == 0) {
    if (argc > 1) raise(SIGTERM);
    _exit(7);
  }
  do {
"""
reap_footer = r"""
    if (pid < 0) { perror("wait"); return 2; }
    if (pid == 0) {
      struct timespec delay = {0, 1000000L};
      nanosleep(&delay, NULL);
    }
  } while (pid == 0);
  if (pid != child || attempts < 2) return 3;
"""
reap_result = r"""
  if (argc > 1)
    return exit_code == 0 && exit_sig == SIGTERM && !coredump ? 0 : 4;
  return exit_code == 7 && exit_sig == 0 && !coredump ? 0 : 5;
}
"""
with tempfile.TemporaryDirectory(prefix="make-reap-") as tmp:
    tmp = Path(tmp)
    src = tmp / "reap.c"
    exe = tmp / "reap"
    src.write_text(reap_header + reap_wait + "\n" + reap_footer + decode + "\n" + reap_result)
    subprocess.run([os.environ.get("CC", "cc"), "-std=c99", str(src), "-o", str(exe)], check=True)
    for args in ([], ["signal"]):
        subprocess.run([str(exe), *args], check=True, timeout=4)
        print("nonblocking wait after EINTR:", "signal" if args else "exit", "passed")
