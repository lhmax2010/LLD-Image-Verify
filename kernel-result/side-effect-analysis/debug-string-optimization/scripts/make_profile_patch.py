#!/usr/bin/env python3
"""Generate diagnostic-only scopes and counters without changing the benchmark binaries."""
from difflib import unified_diff
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SOURCE = ROOT.parent/'lightweight-linkage/work/source'


def split_profile(source):
    pos = source.index('void MergeInputSection::splitStrings')
    source = source[:pos] + '''namespace {
std::atomic<uint64_t> debugStringLookups{0}, lineStringLookups{0}, otherLookups{0};
using MergeClock = std::chrono::steady_clock;
std::atomic<uint64_t> splitNs{0};
struct TimedSplit {
  MergeClock::time_point start = MergeClock::now();
  ~TimedSplit() {
    splitNs.fetch_add(std::chrono::duration_cast<std::chrono::nanoseconds>(
                          MergeClock::now() - start).count(),
                      std::memory_order_relaxed);
  }
};
struct ReportMergeLookups {
  ~ReportMergeLookups() {
    fprintf(stderr, "merge-lookup-counts debug_str=%llu debug_line_str=%llu other=%llu\\n",
            (unsigned long long)debugStringLookups.load(),
            (unsigned long long)lineStringLookups.load(),
            (unsigned long long)otherLookups.load());
    fprintf(stderr, "debug-str-worker split=%llu\\n",
            (unsigned long long)splitNs.load());
  }
} reportMergeLookups;
} // namespace

''' + source[pos:]
    mark = 'void MergeInputSection::splitStrings(StringRef s, size_t entSize) {'
    source = source.replace(mark, mark+'''
  llvm::TimeTraceScope trace("Merge strings: split", [&] { return name.str(); });
  std::optional<TimedSplit> workerTime;
  if (name == ".debug_str")
    workerTime.emplace();''')
    mark = 'SectionPiece &MergeInputSection::getSectionPiece(uint64_t offset) {'
    source = source.replace(mark, mark+'''
  auto &counts = name == ".debug_str" ? debugStringLookups :
                 name == ".debug_line_str" ? lineStringLookups : otherLookups;
  counts.fetch_add(1, std::memory_order_relaxed);''')
    first_include = source.index('#include ')
    return source[:first_include]+'''#include <atomic>
#include <chrono>
#include <cstdio>
#include <optional>
#include "llvm/Support/TimeProfiler.h"
'''+source[first_include:]


def synthetic_profile(source):
    marker = 'void MergeNoTailSection::writeTo(uint8_t *buf) {'
    helper = '''namespace {
using MergeClock = std::chrono::steady_clock;
std::atomic<uint64_t> writeNs{0};
struct TimedMergeWrite {
  MergeClock::time_point start = MergeClock::now();
  ~TimedMergeWrite() {
    writeNs.fetch_add(std::chrono::duration_cast<std::chrono::nanoseconds>(
                          MergeClock::now() - start).count(),
                      std::memory_order_relaxed);
  }
};
struct ReportMergeWrite {
  ~ReportMergeWrite() {
    fprintf(stderr, "debug-str-worker write=%llu\\n",
            (unsigned long long)writeNs.load());
  }
} reportMergeWrite;
} // namespace

'''
    source = source.replace(marker, helper+marker)
    for mark, description in (
        ('void MergeTailSection::finalizeContents() {','tail dedup/finalize'),
        ('void MergeNoTailSection::writeTo(uint8_t *buf) {','write'),
        ('void MergeNoTailSection::finalizeContents() {','exact dedup/finalize'),
    ):
        assert source.count(mark)==1
        source = source.replace(mark, mark+f'''
  llvm::TimeTraceScope trace("Merge strings: {description}", [&] {{ return name.str(); }});''')
    marker = 'llvm::TimeTraceScope trace("Merge strings: write", [&] { return name.str(); });'
    source = source.replace(marker, marker+'''
  std::optional<TimedMergeWrite> workerTime;
  if (name == ".debug_str")
    workerTime.emplace();''')
    first_include = source.index('#include ')
    return source[:first_include]+'''#include <atomic>
#include <chrono>
#include <cstdio>
#include <optional>
'''+source[first_include:]


def main():
    patch = []
    for filename, transform in (('InputSection.cpp',split_profile),('SyntheticSections.cpp',synthetic_profile)):
        path = Path('lld/ELF')/filename
        source = (SOURCE/path).read_text()
        patch.extend(unified_diff(source.splitlines(keepends=True), transform(source).splitlines(keepends=True),
                                  fromfile='a/'+str(path), tofile='b/'+str(path), n=2))
    (ROOT/'work/diagnostic-scopes.patch').write_text(''.join(patch))


if __name__=='__main__':
    main()
