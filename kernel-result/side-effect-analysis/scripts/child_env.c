#define _POSIX_C_SOURCE 200809L
#include <stdio.h>
#include <stdlib.h>
#include <unistd.h>

int main(int argc, char **argv)
{
    if (argc < 4)
        return 125;
    if (argv[1][0] != '\0' && setenv("LD_PRELOAD", argv[1], 1) < 0)
        return 125;
    execv(argv[2], &argv[3]);
    perror("execv");
    return 126;
}
