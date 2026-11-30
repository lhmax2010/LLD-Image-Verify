#define _GNU_SOURCE
#include <errno.h>
#include <fcntl.h>
#include <signal.h>
#include <stdbool.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/prctl.h>
#include <sys/ptrace.h>
#include <sys/resource.h>
#include <sys/wait.h>
#include <time.h>
#include <unistd.h>

#define MAX_JOBS 32

static void fail(const char *message)
{
    perror(message);
    exit(125);
}

static double millis(struct timeval t)
{
    return t.tv_sec*1000.0 + t.tv_usec/1000.0;
}

static void copy_proc(pid_t child, const char *dir, size_t index, const char *name)
{
    char src[128], dst[4096], buffer[8192];
    snprintf(src, sizeof(src), "/proc/%d/%s", child, name);
    snprintf(dst, sizeof(dst), "%s/%zu.%s", dir, index, name);
    FILE *in = fopen(src, "r");
    if (!in) fail(src);
    FILE *out = fopen(dst, "w");
    if (!out) fail(dst);
    size_t bytes;
    while ((bytes=fread(buffer,1,sizeof(buffer),in))>0)
        if (fwrite(buffer,1,bytes,out)!=bytes) fail(dst);
    if (ferror(in) || fclose(out)!=0) fail(dst);
    fclose(in);
}

static void launch(char **command, const char *dir, size_t index, pid_t supervisor, int gate, bool held)
{
    if (prctl(PR_SET_PDEATHSIG,SIGKILL) < 0 || getppid() != supervisor)
        _exit(125);
    char path[4096];
    snprintf(path,sizeof(path),"%s/%zu.stderr",dir,index);
    int stderr_file=open(path,O_WRONLY|O_CREAT|O_EXCL|O_CLOEXEC,0600);
    int null=open("/dev/null",O_WRONLY|O_CLOEXEC);
    if (stderr_file<0 || null<0 || dup2(stderr_file,STDERR_FILENO)<0 || dup2(null,STDOUT_FILENO)<0)
        _exit(125);
    close(stderr_file);
    close(null);
    if (held) {
        if (ptrace(PTRACE_TRACEME,0,0,0)<0) _exit(125);
        raise(SIGSTOP);
    }
    char release;
    if (read(gate,&release,1)!=1 || release!='G') _exit(125);
    close(gate);
    execv(command[0], command);
    perror("execv");
    _exit(127);
}

int main(int argc, char **argv)
{
    if (argc<5 || (strcmp(argv[1],"natural")!=0 && strcmp(argv[1],"held")!=0))
        return 125;
    bool held=strcmp(argv[1],"held")==0;
    char **commands[MAX_JOBS];
    size_t count=0;
    for (int pos=3; pos<argc; pos++) {
        if (strcmp(argv[pos],"--job")==0) {
            if (count==MAX_JOBS || pos+1==argc || argv[pos+1][0]!='/') return 125;
            commands[count++]=&argv[pos+1];
            argv[pos]=NULL;
        }
    }
    if (!count || !commands[0][0]) return 125;
    int gate[2];
    if (pipe2(gate,O_CLOEXEC)<0) fail("pipe2");
    pid_t children[MAX_JOBS], supervisor=getpid();
    for (size_t i=0; i<count; i++) {
        children[i]=fork();
        if (children[i]<0) fail("fork");
        if (children[i]==0) {
            close(gate[1]);
            launch(commands[i],argv[2],i,supervisor,gate[0],held);
        }
    }
    close(gate[0]);
    if (held) {
        for (size_t i=0; i<count; i++) {
            int status;
            if (waitpid(children[i],&status,0)!=children[i] || !WIFSTOPPED(status)) fail("startup trace stop");
            if (ptrace(PTRACE_SETOPTIONS,children[i],0,PTRACE_O_TRACEEXEC|PTRACE_O_TRACEEXIT|PTRACE_O_EXITKILL)<0)
                fail("trace initial options");
            if (ptrace(PTRACE_CONT,children[i],0,0)<0) fail("resume tracee startup");
        }
    }
    struct timespec start,end;
    if (clock_gettime(CLOCK_MONOTONIC,&start)<0) fail("clock start");
    char release[MAX_JOBS];
    memset(release,'G',count);
    if (write(gate[1],release,count)!=(ssize_t)count) fail("release barrier");
    close(gate[1]);
    if (held) {
        size_t waiting=count;
        while (waiting>0) {
            int status;
            pid_t child=waitpid(-1,&status,0);
            if (child<0 && errno==EINTR) continue;
            if (child<0 || !WIFSTOPPED(status)) fail("tracee exited before snapshot");
            unsigned event=(unsigned)status>>16;
            if (event==PTRACE_EVENT_EXIT) {
                waiting--;
            } else {
                int signal_to_deliver=event==PTRACE_EVENT_EXEC?0:WSTOPSIG(status);
                if (ptrace(PTRACE_CONT,child,0,(long)signal_to_deliver)<0) fail("resume tracee after exec");
            }
        }
        for (size_t i=0; i<count; i++) {
            copy_proc(children[i],argv[2],i,"smaps_rollup");
            copy_proc(children[i],argv[2],i,"smaps");
        }
        for (size_t i=0; i<count; i++)
            if (ptrace(PTRACE_CONT,children[i],0,0)<0) fail("release held exit");
    }
    bool success=true;
    for (size_t i=0; i<count; i++) {
        int status;
        struct rusage usage;
        pid_t child;
        do { child=wait4(children[i],&status,0,&usage); } while (child<0 && errno==EINTR);
        if (child!=children[i]) fail("reap");
        int code=WIFEXITED(status)?WEXITSTATUS(status):128+WTERMSIG(status);
        success &= code==0;
        printf("job %zu %d %ld %.3f %.3f\n",i,code,usage.ru_maxrss,millis(usage.ru_utime),millis(usage.ru_stime));
    }
    if (clock_gettime(CLOCK_MONOTONIC,&end)<0) fail("clock end");
    if (!held)
        printf("wall_ms %.6f\n",(end.tv_sec-start.tv_sec)*1000.0+(end.tv_nsec-start.tv_nsec)/1000000.0);
    return success?0:1;
}
