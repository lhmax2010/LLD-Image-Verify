#define _GNU_SOURCE
#include <fcntl.h>
#include <link.h>
#include <stdatomic.h>
#include <stdint.h>
#include <stdlib.h>
#include <string.h>
#include <sys/mman.h>
#include <unistd.h>

extern void *__libc_malloc(size_t);
extern void *__libc_calloc(size_t, size_t);
extern void *__libc_realloc(void *, size_t);

struct metric { _Atomic uint64_t calls, requested; };
static struct metric (*report)[3];
static uintptr_t begin[3], end[3];

static int locate(struct dl_phdr_info *info, size_t unused_size, void *unused)
{
    (void)unused_size;
    (void)unused;
    int kind = !*info->dlpi_name ? 0 : strstr(info->dlpi_name, "libLLVM.so") ? 1 :
        strstr(info->dlpi_name, "libbfd-") ? 2 : -1;
    if (kind < 0)
        return 0;
    begin[kind] = UINTPTR_MAX;
    for (ElfW(Half) i = 0; i < info->dlpi_phnum; i++) {
        const ElfW(Phdr) *segment = &info->dlpi_phdr[i];
        if (segment->p_type != PT_LOAD)
            continue;
        uintptr_t lo = info->dlpi_addr + segment->p_vaddr;
        uintptr_t hi = lo + segment->p_memsz;
        if (lo < begin[kind]) begin[kind] = lo;
        if (hi > end[kind]) end[kind] = hi;
    }
    return 0;
}

__attribute__((constructor)) static void setup(void)
{
    const char *path = getenv("SIDE_ALLOC_LOG");
    size_t bytes = sizeof(struct metric) * 12;
    if (!path)
        return;
    int fd = open(path, O_RDWR | O_EXCL | O_CREAT | O_CLOEXEC, 0600);
    if (fd < 0 || ftruncate(fd, (off_t)bytes) < 0)
        _Exit(125);
    void *mapped = mmap(NULL, bytes, PROT_READ | PROT_WRITE, MAP_SHARED, fd, 0);
    close(fd);
    if (mapped == MAP_FAILED)
        _Exit(125);
    dl_iterate_phdr(locate, NULL);
    report = mapped;
}

static void accumulate(uintptr_t caller, unsigned operation, size_t bytes)
{
    if (!report)
        return;
    unsigned kind = 0;
    while (kind < 3 && (caller < begin[kind] || caller >= end[kind]))
        kind++;
    atomic_fetch_add_explicit(&report[kind][operation].calls, 1, memory_order_relaxed);
    atomic_fetch_add_explicit(&report[kind][operation].requested, bytes, memory_order_relaxed);
}

#define CALLER ((uintptr_t)__builtin_extract_return_addr(__builtin_return_address(0)))

void *malloc(size_t bytes)
{
    void *result = __libc_malloc(bytes);
    if (result)
        accumulate(CALLER, 0, bytes);
    return result;
}

void *calloc(size_t count, size_t bytes)
{
    void *result = __libc_calloc(count, bytes);
    if (result && (bytes == 0 || count <= SIZE_MAX/bytes))
        accumulate(CALLER, 1, count * bytes);
    return result;
}

void *realloc(void *pointer, size_t bytes)
{
    void *result = __libc_realloc(pointer, bytes);
    if (result)
        accumulate(CALLER, 2, bytes);
    return result;
}
