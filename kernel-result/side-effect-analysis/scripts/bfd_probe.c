#define _GNU_SOURCE
#include <stdbool.h>
#include <dlfcn.h>
#include <stdio.h>
#include <stdlib.h>
#include <time.h>

struct bfd;
struct bfd_link_info;
struct bfd_section;
struct internal_reloc;

struct counter { const char *name; unsigned long calls; unsigned long long ns; };
static struct counter stats[] = {
    {"bfd_check_format_matches", 0, 0}, {"bfd_elf_link_add_symbols", 0, 0},
    {"bfd_link_check_relocs", 0, 0}, {"bfd_elf_final_link", 0, 0},
};

static unsigned long long stamp(void)
{
    struct timespec now;
    if (clock_gettime(CLOCK_MONOTONIC, &now) != 0)
        _Exit(125);
    return (unsigned long long)now.tv_sec * 1000000000 + now.tv_nsec;
}

static void *resolve(const char *name)
{
    void *target = dlsym(RTLD_NEXT, name);
    if (!target)
        _Exit(126);
    return target;
}

static void record(unsigned index, unsigned long long start)
{
    stats[index].ns += stamp() - start;
    stats[index].calls++;
}

bool bfd_check_format_matches(struct bfd *object, int format, char ***matching)
{
    static bool (*next)(struct bfd *, int, char ***);
    if (!next)
        next = resolve(stats[0].name);
    unsigned long long start = stamp();
    bool result = next(object, format, matching);
    record(0, start);
    return result;
}

#define WRAP_LINK(function, index) \
    bool function(struct bfd *object, struct bfd_link_info *info) \
    { \
        static bool (*next)(struct bfd *, struct bfd_link_info *); \
        if (!next) \
            next = resolve(stats[index].name); \
        unsigned long long start = stamp(); \
        bool result = next(object, info); \
        record(index, start); \
        return result; \
    }

WRAP_LINK(bfd_elf_link_add_symbols, 1)
WRAP_LINK(bfd_link_check_relocs, 2)
WRAP_LINK(bfd_elf_final_link, 3)

__attribute__((destructor)) static void summarize(void)
{
    for (size_t i = 0; i < sizeof(stats) / sizeof(stats[0]); i++)
        fprintf(stderr, "BFD_SCOPE %s %lu %llu\n", stats[i].name, stats[i].calls, stats[i].ns);
}
