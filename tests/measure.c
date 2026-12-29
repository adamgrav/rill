// Measure one direct child, including startup. No recurring system sampler.
#define _POSIX_C_SOURCE 200809L
#ifdef __APPLE__
#define _DARWIN_C_SOURCE
#include <libproc.h>
#include <mach/mach_time.h>
#else
#define _DEFAULT_SOURCE
#endif
#include <errno.h>
#include <inttypes.h>
#include <signal.h>
#include <spawn.h>
#include <stdio.h>
#include <sys/resource.h>
#include <sys/wait.h>

extern char **environ;

int main(int argc, char **argv) {
    if (argc < 2) return 2;
    pid_t pid;
    if (posix_spawn(&pid, argv[1], NULL, NULL, argv+1, environ)) return 2;
    siginfo_t info = {0};
    for (;;) {
        if (waitid(P_PID, pid, &info, WEXITED | WNOWAIT) == 0) break;
        if (errno != EINTR) return 2;
    }
#ifdef __APPLE__
    struct rusage_info_v6 r = {0};
    int failed = proc_pid_rusage(pid, RUSAGE_INFO_V6, (rusage_info_t *)&r);
#endif
    struct rusage u = {0};
    int status;
    while (wait4(pid, &status, 0, &u) == -1) if (errno != EINTR) return 2;
    if (!WIFEXITED(status) || WEXITSTATUS(status)) return 1;
    double us = (u.ru_utime.tv_sec + u.ru_stime.tv_sec)*1e6 +
        u.ru_utime.tv_usec + u.ru_stime.tv_usec;
#ifdef __APPLE__
    if (failed || !r.ri_proc_exit_abstime) return 2;
    printf("usage %.0f %ld %" PRIu64 " %" PRIu64 " %" PRIu64 "\n",
           us, u.ru_maxrss, r.ri_lifetime_max_phys_footprint,
           r.ri_interrupt_wkups, r.ri_energy_nj);
#else
    printf("usage %.0f %ld -1 -1 -1\n", us, u.ru_maxrss * 1024);
#endif
    return 0;
}
