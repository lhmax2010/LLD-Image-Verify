#define _GNU_SOURCE
#include <dirent.h>
#include <errno.h>
#include <fcntl.h>
#include <limits.h>
#include <poll.h>
#include <signal.h>
#include <stdarg.h>
#include <stdbool.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/prctl.h>
#include <sys/socket.h>
#include <sys/stat.h>
#include <sys/types.h>
#include <sys/wait.h>
#include <time.h>
#include <unistd.h>

#define DEADLINE_MS 20000
#define TERM_GRACE_MS 1900
#define OBSERVE_MS 2000

struct identity {
    pid_t pid, parent, group, session;
    unsigned long long start;
    uid_t uid;
};

struct config {
    int dir, events, output, errors;
    bool identity_fault, self_check;
    char **command;
};

static int self_check_child(void);

static long long millis(clockid_t clock)
{
    struct timespec ts;
    if (clock_gettime(clock, &ts) < 0)
        _exit(125);
    return (long long)ts.tv_sec * 1000 + ts.tv_nsec / 1000000;
}

static void event(int fd, const char *fmt, ...)
{
    char line[1024];
    int offset = snprintf(line, sizeof(line), "utc_ms=%lld boot_ms=%lld ",
                          millis(CLOCK_REALTIME), millis(CLOCK_BOOTTIME));
    va_list ap;
    va_start(ap, fmt);
    int length = vsnprintf(line + offset, sizeof(line) - (size_t)offset, fmt, ap);
    va_end(ap);
    if (length < 0 || (size_t)(offset + length + 1) >= sizeof(line))
        return;
    line[offset + length] = '\n';
    ssize_t result;
    do {
        result = write(fd, line, (size_t)(offset + length + 1));
    } while (result < 0 && errno == EINTR);
}

static bool identity(pid_t pid, struct identity *info)
{
    char path[64], line[4096];
    snprintf(path, sizeof(path), "/proc/%ld/stat", (long)pid);
    FILE *file = fopen(path, "re");
    if (!file)
        return false;
    struct stat st;
    bool readable = fstat(fileno(file), &st) == 0 && fgets(line, sizeof(line), file);
    fclose(file);
    if (!readable)
        return false;
    char *rest = strrchr(line, ')');
    if (!rest)
        return false;
    *info = (struct identity){.pid = pid, .uid = st.st_uid};
    char *save = NULL;
    char *field = strtok_r(rest + 1, " ", &save);
    for (int number = 3; field && number <= 22; number++, field = strtok_r(NULL, " ", &save)) {
        switch (number) {
        case 4: info->parent = (pid_t)strtol(field, NULL, 10); break;
        case 5: info->group = (pid_t)strtol(field, NULL, 10); break;
        case 6: info->session = (pid_t)strtol(field, NULL, 10); break;
        case 22: info->start = strtoull(field, NULL, 10); break;
        }
    }
    return info->parent > 0 && info->group > 0 && info->session > 0 && info->start != 0;
}

static void record_identity(int fd, const char *role, const struct identity *who)
{
    event(fd, "IDENTITY role=%s pid=%ld ppid=%ld pgid=%ld sid=%ld start_ticks=%llu uid=%lu",
          role, (long)who->pid, (long)who->parent, (long)who->group,
          (long)who->session, who->start, (unsigned long)who->uid);
}

static void record_exit(int fd, const char *role, pid_t pid, int status)
{
    event(fd, "EXIT role=%s pid=%ld kind=%s status=%d", role, (long)pid,
          WIFEXITED(status) ? "exit" : "signal",
          WIFEXITED(status) ? WEXITSTATUS(status) : WTERMSIG(status));
}

static bool scope_signal(int fd, const struct identity *leader, int signal)
{
    struct identity current;
    /* The direct child stays unreaped until we will never signal this group again. */
    if (leader->pid <= 1 || !identity(leader->pid, &current) ||
        current.parent != getpid() || current.start != leader->start ||
        current.uid != leader->uid || current.group != leader->pid ||
        current.session != leader->pid || current.group == getpgrp()) {
        event(fd, "SIGNAL_REFUSED reason=identity_unconfirmed requested=%s",
              signal == SIGTERM ? "TERM" : "KILL");
        return false;
    }
    if (kill(-leader->pid, signal) < 0 && errno != ESRCH) {
        event(fd, "SIGNAL_FAILED errno=%d", errno);
        return false;
    }
    event(fd, "SIGNAL pgid=%ld signal=%s", (long)leader->pid,
          signal == SIGTERM ? "TERM" : "KILL");
    return true;
}

static bool one_byte(int fd, char marker)
{
    char received;
    ssize_t count;
    do {
        count = read(fd, &received, 1);
    } while (count < 0 && errno == EINTR);
    return count == 1 && received == marker;
}

static void run_child(const struct config *cfg, int gate)
{
    if (!one_byte(gate, 'G'))
        _exit(125);
    close(gate);
    signal(SIGTERM, SIG_DFL);
    signal(SIGPIPE, SIG_DFL);
    if (dup2(cfg->output, STDOUT_FILENO) < 0 || dup2(cfg->errors, STDERR_FILENO) < 0)
        _exit(125);
    if (cfg->self_check)
        _exit(self_check_child());
    clearenv();
    if (setenv("PATH", "/usr/bin:/bin", 1) < 0 || setenv("LC_ALL", "C", 1) < 0)
        _exit(125);
    execv(cfg->command[0], cfg->command);
    perror("execv");
    _exit(127);
}

static void monitor(const struct config *cfg, int channel)
{
    if (setsid() < 0 || prctl(PR_SET_CHILD_SUBREAPER, 1, 0, 0, 0) < 0 ||
        signal(SIGTERM, SIG_IGN) == SIG_ERR)
        _exit(125);
    int gate[2];
    if (pipe2(gate, O_CLOEXEC) < 0)
        _exit(125);
    pid_t runner = fork();
    if (runner == 0) {
        close(gate[1]);
        close(channel);
        run_child(cfg, gate[0]);
    }
    close(gate[0]);
    bool allowed = runner > 0 && send(channel, &runner, sizeof(runner), MSG_NOSIGNAL) == sizeof(runner) &&
                   one_byte(channel, 'G') && write(gate[1], "G", 1) == 1;
    close(channel);
    close(gate[1]);
    bool found_runner = false;
    for (;;) {
        int status;
        pid_t child = waitpid(-1, &status, 0);
        if (child > 0) {
            record_exit(cfg->events, child == runner ? "runner" : "descendant", child, status);
            found_runner |= child == runner;
        } else if (errno != EINTR) {
            if (errno == ECHILD && found_runner && allowed) {
                event(cfg->events, "MONITOR_DRAINED");
                _exit(0);
            }
            _exit(125);
        }
    }
}

static void pause_until(long long next)
{
    long long tick = millis(CLOCK_BOOTTIME) + 20;
    if (tick > next)
        tick = next;
    struct timespec ts = {.tv_sec = (time_t)(tick / 1000), .tv_nsec = (long)(tick % 1000) * 1000000};
    while (clock_nanosleep(CLOCK_BOOTTIME, TIMER_ABSTIME, &ts, NULL) == EINTR) {}
}

static void finish(const struct config *cfg, const char *outcome, bool drained)
{
    event(cfg->events, "COMPLETE outcome=%s drained=%d", outcome, drained);
    int result = openat(cfg->dir, "completion.tmp", O_WRONLY | O_CREAT | O_EXCL | O_CLOEXEC, 0600);
    if (result >= 0) {
        int bytes = dprintf(result, "%s %d\n", outcome, drained);
        if (bytes > 0 && close(result) == 0)
            renameat(cfg->dir, "completion.tmp", cfg->dir, "completion");
    }
    _exit(drained ? 0 : 125);
}

static void watch(const struct config *cfg, int acknowledgement)
{
    if (setsid() < 0 || prctl(PR_SET_CHILD_SUBREAPER, 1, 0, 0, 0) < 0)
        finish(cfg, "SUPERVISOR_SETUP_FAILED", false);
    int input = open("/dev/null", O_RDWR | O_CLOEXEC);
    if (input < 0 || dup2(input, STDIN_FILENO) < 0 || dup2(input, STDOUT_FILENO) < 0 ||
        dup2(input, STDERR_FILENO) < 0)
        finish(cfg, "SUPERVISOR_SETUP_FAILED", false);
    close(input);
    event(cfg->events, "WATCHDOG pid=%ld pgid=%ld", (long)getpid(), (long)getpgrp());

    int channel[2];
    if (socketpair(AF_UNIX, SOCK_SEQPACKET | SOCK_CLOEXEC, 0, channel) < 0)
        finish(cfg, "SUPERVISOR_SETUP_FAILED", false);
    pid_t leader = fork();
    if (leader == 0) {
        close(channel[0]);
        close(acknowledgement);
        monitor(cfg, channel[1]);
    }
    close(channel[1]);
    pid_t runner = 0;
    struct identity group, worker;
    struct pollfd ready = {.fd = channel[0], .events = POLLIN};
    if (leader < 0 || poll(&ready, 1, 2000) != 1 ||
        recv(channel[0], &runner, sizeof(runner), MSG_DONTWAIT) != sizeof(runner) ||
        !identity(leader, &group) || !identity(runner, &worker) ||
        group.parent != getpid() || group.session != leader || group.group != leader ||
        group.uid != getuid() || worker.parent != leader || worker.session != leader ||
        worker.group != leader || worker.uid != getuid()) {
        close(channel[0]);
        finish(cfg, "SUPERVISOR_SETUP_FAILED", false);
    }
    record_identity(cfg->events, "group_leader", &group);
    record_identity(cfg->events, "runner", &worker);
#ifdef PHASE16_HOST_FIXTURES
    if (cfg->identity_fault)
        group.start++;
#endif
    long long start = millis(CLOCK_BOOTTIME);
    event(cfg->events, "START deadline_ms=%d grace_ms=%d", DEADLINE_MS, TERM_GRACE_MS);
    if (send(channel[0], "G", 1, MSG_NOSIGNAL) != 1)
        finish(cfg, "SUPERVISOR_SETUP_FAILED", false);
    close(channel[0]);
    if (write(acknowledgement, "R", 1) != 1)
        event(cfg->events, "LAUNCH_ACK_UNDELIVERED");
    close(acknowledgement);

    const char *outcome = "COMPLETE";
    long long next = start + DEADLINE_MS;
    bool terminated = false, final_signal = false;
    for (;;) {
        siginfo_t state = {0};
        if (waitid(P_PID, (id_t)leader, &state, WEXITED | WNOHANG | WNOWAIT) < 0) {
            if (errno == EINTR)
                continue;
            finish(cfg, "WAIT_FAILED", false);
        }
        bool clean_monitor = state.si_pid == leader && state.si_code == CLD_EXITED && state.si_status == 0;
        long long now = millis(CLOCK_BOOTTIME);
        if (clean_monitor && !terminated && now >= next)
            outcome = "TIMEOUT";
        if (clean_monitor || final_signal)
            break;
        if (now >= next || (state.si_pid == leader && !terminated)) {
            if (!terminated)
                outcome = state.si_pid == leader ? "MONITOR_FAILED" : "TIMEOUT";
            if (!scope_signal(cfg->events, &group, terminated ? SIGKILL : SIGTERM)) {
                outcome = "IDENTITY_OR_SIGNAL_BLOCKED";
                break;
            }
            final_signal = terminated;
            terminated = true;
            next = now + TERM_GRACE_MS;
        }
        if (!final_signal)
            pause_until(next);
    }

    long long observe_until = millis(CLOCK_BOOTTIME) + OBSERVE_MS;
    for (;;) {
        int status;
        pid_t child = waitpid(-1, &status, WNOHANG);
        if (child > 0) {
            const char *role = child == leader ? "group_leader" : child == runner ? "runner" : "adopted";
            record_exit(cfg->events, role, child, status);
        } else if (child < 0) {
            if (errno == EINTR)
                continue;
            if (errno == ECHILD) {
                event(cfg->events, "WATCHDOG_DRAINED reason=ECHILD");
                finish(cfg, outcome, true);
            }
            finish(cfg, "WAIT_FAILED", false);
        } else if (millis(CLOCK_BOOTTIME) >= observe_until) {
            finish(cfg, outcome, false);
        } else {
            pause_until(observe_until);
        }
    }
}

static bool close_inherited_fds(void)
{
    if (close_range(3, ~0U, 0) == 0)
        return true;
    if (errno != ENOSYS)
        return false;
    DIR *list = opendir("/proc/self/fd");
    if (!list)
        return false;
    int saved = dirfd(list);
    struct dirent *entry;
    for (;;) {
        errno = 0;
        entry = readdir(list);
        if (!entry)
            break;
        char *rest;
        long fd = strtol(entry->d_name, &rest, 10);
        if (*rest == '\0' && fd >= 3 && fd <= INT_MAX && fd != saved)
            close((int)fd);
    }
    bool success = errno == 0;
    return closedir(list) == 0 && success;
}

static int launch(struct config *cfg, const char *directory)
{
    if (!close_inherited_fds())
        return 125;
    sigset_t unblocked;
    if (sigemptyset(&unblocked) < 0 || sigprocmask(SIG_SETMASK, &unblocked, NULL) < 0)
        return 125;
    umask(077);
    cfg->dir = open(directory, O_DIRECTORY | O_NOFOLLOW | O_CLOEXEC);
    struct stat st;
    if (cfg->dir < 0 || fstat(cfg->dir, &st) < 0 || st.st_uid != getuid() || (st.st_mode & 0777) != 0700)
        return 125;
    cfg->events = openat(cfg->dir, "events.log", O_WRONLY | O_CREAT | O_EXCL | O_APPEND | O_CLOEXEC, 0600);
    cfg->output = openat(cfg->dir, "stdout.log", O_WRONLY | O_CREAT | O_EXCL | O_CLOEXEC, 0600);
    cfg->errors = openat(cfg->dir, "stderr.log", O_WRONLY | O_CREAT | O_EXCL | O_CLOEXEC, 0600);
    if (cfg->events < 0 || cfg->output < 0 || cfg->errors < 0 ||
        signal(SIGHUP, SIG_IGN) == SIG_ERR || signal(SIGPIPE, SIG_IGN) == SIG_ERR ||
        signal(SIGCHLD, SIG_DFL) == SIG_ERR)
        return 125;
    int acknowledgement[2];
    if (pipe2(acknowledgement, O_CLOEXEC) < 0)
        return 125;
    pid_t watchdog = fork();
    if (watchdog < 0)
        return 125;
    if (watchdog == 0) {
        close(acknowledgement[0]);
        watch(cfg, acknowledgement[1]);
    }
    close(acknowledgement[1]);
    if (!one_byte(acknowledgement[0], 'R'))
        return 125;
    printf("STARTED watchdog_pid=%ld\n", (long)watchdog);
    return 0;
}

static int self_check_child(void)
{
    pid_t child = fork();
    if (child < 0)
        return 125;
    if (child == 0) {
        signal(SIGTERM, SIG_IGN);
        printf("PREFLIGHT_CHILD pid=%ld pgid=%ld sid=%ld\n", (long)getpid(), (long)getpgrp(), (long)getsid(0));
        fflush(stdout);
    }
    for (;;)
        pause();
}

static bool allowed_case(const char *name)
{
    const char *cases[] = {"hello", "message-basic", "sync-reply", "name-basics", "byebye"};
    for (size_t i = 0; i < sizeof(cases) / sizeof(cases[0]); i++)
        if (strcmp(name, cases[i]) == 0)
            return true;
    return false;
}

int main(int argc, char **argv)
{
    if (getuid() != geteuid() || getuid() == 0)
        return 125;
    struct config cfg = {0};
    if (argc == 4 && argv[2][0] == '/' && allowed_case(argv[3])) {
        char *command[] = {argv[2], "-R", "/sys/fs/kdbus", "-f", "-t", argv[3], NULL};
        cfg.command = command;
        return launch(&cfg, argv[1]);
    }
    if (argc == 3 && strcmp(argv[1], "--self-check") == 0) {
        cfg.self_check = true;
        return launch(&cfg, argv[2]);
    }
#ifdef PHASE16_HOST_FIXTURES
    if (argc == 5 && strcmp(argv[1], "--host-fixture") == 0 && argv[3][0] == '/') {
        char *command[] = {argv[3], argv[4], NULL};
        cfg.command = command;
        cfg.identity_fault = strcmp(argv[4], "identity-fault") == 0;
        return launch(&cfg, argv[2]);
    }
#endif
    fputs("usage: kdbus-supervisor RUN_DIR /absolute/kdbus-test CASE\n"
          "       kdbus-supervisor --self-check RUN_DIR\n", stderr);
    return 125;
}
