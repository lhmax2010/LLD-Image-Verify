#!/usr/bin/env python3
"""Verify archived rows and derive the staged runtime package byte comparison."""
import argparse
from collections import Counter, defaultdict
import csv
import hashlib
import json
from pathlib import Path
import statistics

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT/'public-evidence'


def load(name):
    return json.loads((OUT/name).read_text())


def rows(name):
    with (OUT/name).open(newline='') as stream:
        return list(csv.DictReader(stream))


def sha(path):
    with path.open('rb') as stream:
        return hashlib.file_digest(stream, 'sha256').hexdigest()


def sizing():
    previous = ROOT.parent/'lightweight-linkage'
    tree = previous/'work/metadata-final/runtime-shared'
    payload = tree/'usr/lib/x86_64-linux-gnu/libLLVM.so.22.1'
    prior = json.loads((previous/'public-evidence/toolchain-sizes.json').read_text())
    entries = [p for p in tree.rglob('*') if p.is_file() and not p.is_symlink()]
    total = sum(p.stat().st_size for p in entries)
    assert len(entries) == prior['staged_measurements']['shared']['regular_entries']
    assert total == prior['staged_measurements']['shared']['installed_regular_file_bytes']
    build = load('build-config.json')
    llvm_sizes = {row['mode']: row['bytes'] for row in build['variants']}
    for variant in build['variants']:
        name = variant['mode']
        candidate = ROOT/'work/dso'/name/payload.name
        assert sha(candidate) == variant['sha256'] and candidate.stat().st_size == llvm_sizes[name]
    assert sha(payload) == load('published-elf-audit.json')['inventories']['sdk-original']['sha256']
    fixed = total-payload.stat().st_size
    report = {'method':'Count regular-file bytes with only the original SDK libLLVM replaced',
              'packages':prior['runtime_package_names'], 'unchanged_regular_file_bytes':fixed,
              'regular_entries_each':len(entries), 'original_sdk_libllvm_bytes':payload.stat().st_size,
              'rela':{'libllvm_bytes':llvm_sizes['rela'], 'installed_regular_file_bytes':fixed+llvm_sizes['rela']},
              'relr':{'libllvm_bytes':llvm_sizes['relr'], 'installed_regular_file_bytes':fixed+llvm_sizes['relr']},
              'delta_bytes':llvm_sizes['relr']-llvm_sizes['rela']}
    (OUT/'toolchain-size.json').write_text(json.dumps(report, indent=2)+'\n')


def check_compat():
    compat = rows('SHARED_LLVM_COMPATIBILITY_MATRIX.csv')
    assert Counter(row['variant'] for row in compat) == {'sdk-reference':22,'rela':22,'relr':22}
    assert all(row['result']=='PASS' and row['matches_shared']=='YES' for row in compat)
    clang = load('clang-output-identity.json')
    assert Counter(row['mode'] for row in clang) == {'sdk-reference':9,'rela':9,'relr':9}
    assert all(row['result']=='PASS' for row in clang)


def check_summary(raw, summaries, group):
    data = defaultdict(list)
    for row in raw:
        data[row[group], row['variant']].append(row)
    for item in summaries:
        metric = item['metric']
        for arm in ('rela','relr'):
            samples = sorted(float(row[metric]) for row in data[item[group], arm])
            assert len(samples)==int(item['n_paired_blocks'])
            assert statistics.median(samples)==float(item[arm+'_median'])
            assert samples[(95*len(samples)+99)//100-1]==float(item[arm+'_p95'])


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument('--rebuild-size', action='store_true')
    args = cli.parse_args()
    if args.rebuild_size:
        sizing()
    check_compat()
    a = load('elf-relocation-abi-audit.json')
    assert a['comparisons']['ab_export_identical']
    assert a['inventories']['rela']['decoded_relative_operations'] == a['inventories']['relr']['decoded_relative_operations']
    assert len(load('loader-pilot.json')['cases']) == 2
    expected = load('benchmark-design.json')['kdbus_output_sha256']
    assert all(row['sha256'] == expected and row['phase12_published_sha256_match']
               for row in load('kdbus-output-identity.json'))
    single = rows('SHARED_LLVM_STARTUP_BENCHMARK_RAW.csv')
    assert len(single)==192 and all(row['output_sha256']==expected for row in single if row['job']=='kdbus-link')
    mixed = rows('SHARED_LLVM_MIXED_COHORT_RAW.csv')
    assert len(mixed)==56 and all(row['shared_libLLVM_backing_count']=='1' for row in mixed if row['phase']=='held')
    assert len(rows('SHARED_LLVM_MIXED_PROCESS_RAW.csv'))==448
    check_summary(single, rows('SHARED_LLVM_STARTUP_SUMMARY.csv'), 'job')
    check_summary(mixed, rows('SHARED_LLVM_MIXED_COHORT_SUMMARY.csv'), 'phase')
    print('PASS: retained sample totals, summaries, shared mappings and compatibility identities')


if __name__=='__main__':
    main()
