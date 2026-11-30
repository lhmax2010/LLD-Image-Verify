#define _POSIX_C_SOURCE 200809L
#include <errno.h>
#include <signal.h>
#include <stdio.h>
#include <string.h>
#include <time.h>
#include <unistd.h>

static void delay(long ms)
{
    struct timespec wait = {.tv_sec = ms / 1000, .tv_nsec = (ms % 1000) * 1000000L};
    while (nanosleep(&wait, &wait) < 0 && errno == EINTR) {}
}

int main(int argc, char **argv)
{
    if (argc != 2)
        return 64;
    const char *mode = argv[1];
    if (strcmp(mode, "normal") == 0 || strcmp(mode, "nonzero") == 0 || strcmp(mode, "false-pass") == 0) {
        puts(strcmp(mode, "false-pass") == 0 ? "hello;FAIL;TIMEOUT" : "hello;PASS");
        return strcmp(mode, "nonzero") == 0 ? 7 : 0;
    }
    if (strcmp(mode, "inherit") == 0 || strcmp(mode, "ignore-term") == 0 || strcmp(mode, "disconnect") == 0) {
        pid_t child = fork();
        if (child < 0)
            return 125;
        if (child == 0) {
            int stubborn = strcmp(mode, "inherit") != 0;
            if (stubborn)
                signal(SIGTERM, SIG_IGN);
            printf("FIXTURE_CHILD pid=%ld pgid=%ld sid=%ld\n", (long)getpid(), (long)getpgrp(), (long)getsid(0));
            fflush(stdout);
            delay(stubborn ? 45000 : 350);
            return 0;
        }
        if (strcmp(mode, "inherit") == 0) {
            puts("hello;PASS");
            return 0;
        }
    }
    delay(strcmp(mode, "identity-fault") == 0 ? 20800 : 45000);
    return 0;
}
