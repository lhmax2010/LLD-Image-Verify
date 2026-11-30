#define _GNU_SOURCE
#include <elf.h>
#include <errno.h>
#include <fcntl.h>
#include <stdbool.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/ptrace.h>
#include <sys/resource.h>
#include <sys/user.h>
#include <sys/wait.h>
#include <time.h>
#include <unistd.h>

static void fail(const char *what)
{
    perror(what);
    exit(2);
}

static unsigned long entry_address(pid_t pid)
{
    char path[64];
    snprintf(path, sizeof(path), "/proc/%d/auxv", pid);
    FILE *file = fopen(path, "rb");
    if (!file)
        fail("auxv");
    Elf64_auxv_t data;
    while (fread(&data, sizeof(data), 1, file) == 1) {
        if (data.a_type == AT_ENTRY) {
            fclose(file);
            return data.a_un.a_val;
        }
    }
    fclose(file);
    errno = EPROTO;
    fail("AT_ENTRY");
    return 0;
}

static void save_proc(pid_t pid, const char *directory, const char *tag, unsigned sequence, const char *name)
{
    char input[128], output[4096];
    snprintf(input, sizeof(input), "/proc/%d/%s", pid, name);
    snprintf(output, sizeof(output), "%s/%04u-%s.%s", directory, sequence, tag, name);
    FILE *in = fopen(input, "r");
    if (!in)
        fail(input);
    FILE *out = fopen(output, "w");
    if (!out)
        fail(output);
    char buffer[8192];
    size_t size;
    while ((size = fread(buffer, 1, sizeof(buffer), in)) != 0)
        if (fwrite(buffer, 1, size, out) != size)
            fail(output);
    if (ferror(in) || fclose(out) != 0)
        fail(output);
    fclose(in);
}

static void snapshot(pid_t pid, const char *directory, const char *stage, unsigned sequence)
{
    save_proc(pid, directory, stage, sequence, "smaps");
    save_proc(pid, directory, stage, sequence, "status");
}

static void resume(pid_t task, int signo)
{
    if (ptrace(PTRACE_CONT, task, 0, (long)signo) < 0 && errno != ESRCH)
        fail("CONT");
}

int main(int argc, char **argv)
{
    if (argc < 5) {
        fputs("usage: memory-probe DIR MODE EXECUTABLE ARGV0 [ARGS...]\n", stderr);
        return 2;
    }
    const char *directory = argv[1];
    bool periodic = strcmp(argv[2], "sample") == 0;
    pid_t pid = fork();
    if (pid < 0)
        fail("fork");
    if (pid == 0) {
        int null = open("/dev/null", O_WRONLY);
        if (null < 0 || dup2(null, STDOUT_FILENO) < 0 || ptrace(PTRACE_TRACEME, 0, 0, 0) < 0)
            _exit(125);
        close(null);
        const char *preload = getenv("SIDE_EFFECT_PRELOAD");
        if (preload && (setenv("LD_PRELOAD", preload, 1) < 0 || unsetenv("SIDE_EFFECT_PRELOAD") < 0))
            _exit(125);
        raise(SIGSTOP);
        execv(argv[3], &argv[4]);
        _exit(127);
    }
    int status;
    if (waitpid(pid, &status, 0) != pid || !WIFSTOPPED(status))
        fail("initial stop");
    if (ptrace(PTRACE_SETOPTIONS, pid, 0, PTRACE_O_TRACEEXEC | PTRACE_O_TRACEEXIT |
               PTRACE_O_TRACECLONE | PTRACE_O_EXITKILL) < 0)
        fail("SETOPTIONS");
    unsigned long address = 0;
    long original = 0;
    unsigned sequence = 0;
    bool started = false, exiting = false;
    struct timespec tick = {.tv_nsec = 350000};
    resume(pid, 0);
    for (;;) {
        struct rusage usage;
        pid_t task = wait4(-1, &status, __WALL | WNOHANG, &usage);
        if (task < 0) {
            if (errno == EINTR)
                continue;
            fail("wait4");
        }
        if (task == 0) {
            if (started && !exiting && periodic && sequence < 100)
                snapshot(pid, directory, "sample", sequence++);
            nanosleep(&tick, NULL);
            continue;
        }
        if (WIFEXITED(status) || WIFSIGNALED(status)) {
            if (task == pid) {
                printf("peak_kib %ld\n", usage.ru_maxrss);
                return WIFEXITED(status) ? WEXITSTATUS(status) : 128 + WTERMSIG(status);
            }
            continue;
        }
        int event = status >> 16;
        int sig = WSTOPSIG(status);
        if (task == pid && event == PTRACE_EVENT_EXEC) {
            snapshot(pid, directory, "post_exec_pre_loader", sequence++);
            address = entry_address(pid);
            errno = 0;
            original = ptrace(PTRACE_PEEKTEXT, pid, address, 0);
            if (errno || ptrace(PTRACE_POKETEXT, pid, address, (original & ~0xffL) | 0xccL) < 0)
                fail("entry breakpoint");
        } else if (task == pid && event == PTRACE_EVENT_EXIT) {
            exiting = true;
            snapshot(pid, directory, "pre_exit", sequence++);
        } else if (task == pid && sig == SIGTRAP && !event && !started) {
            struct user_regs_struct regs;
            if (ptrace(PTRACE_GETREGS, pid, 0, &regs) < 0 || regs.rip != address + 1 ||
                ptrace(PTRACE_POKETEXT, pid, address, original) < 0)
                fail("restore entry");
            regs.rip = address;
            if (ptrace(PTRACE_SETREGS, pid, 0, &regs) < 0)
                fail("restore IP");
            snapshot(pid, directory, "entry_post_loader", sequence++);
            started = true;
        } else if (task != pid && sig == SIGSTOP) {
            struct user_regs_struct regs;
            if (ptrace(PTRACE_GETREGS, task, 0, &regs) == 0)
                printf("thread_sp %d %llx\n", task, regs.rsp);
        }
        resume(task, (sig == SIGTRAP || sig == SIGSTOP) ? 0 : sig);
    }
}
