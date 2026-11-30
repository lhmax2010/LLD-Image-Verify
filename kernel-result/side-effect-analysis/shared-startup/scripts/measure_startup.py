#!/usr/bin/env python3
"""Collect randomized A/B blocks with the archived timer and mixed cohort probe."""
from pathlib import Path
import random
import re
import statistics
import subprocess
from types import SimpleNamespace

from startup_common import LLD, MODES, ROOT, TOOLS, environment, link_args
import benchmark_ab as prior
from common import PUBLISHED, PRIOR, frozen_recipe, paired_ci, quantile, resolve_affinity, sha, write_csv, write_json

SEED = 610832
SINGLE_BLOCKS = 48
NATURAL_BLOCKS = 16
HELD_BLOCKS = 12


def measure_one(run, recipe, job, mode, output):
    timer = PRIOR/'evidence/benchmark/bench-timer'
    args = [str(LLD), '--version'] if job == 'startup-version' else link_args(recipe, output)
    stderr = run/f'{mode}.{job}.stderr'
    output.unlink(missing_ok=True)
    values = subprocess.check_output([timer, stderr, args[0], *args], env=environment(mode),
                                     text=True, timeout=20).split()
    assert len(values) == 7 and int(values[-1]) == 0 and stderr.stat().st_size == 0
    digest = sha(output) if job == 'kdbus-link' else ''
    assert not digest or digest == PUBLISHED
    measured = [float(value) if i < 3 else int(value) for i, value in enumerate(values[:-1])]
    return dict(zip(prior.FROZEN_RESULTS, measured)) | {'output_sha256': digest}


def measure_cohort(run, recipe, expected_compile, src, mask, phase, total, rng):
    summary = []
    processes = []
    for block in range(total + 1):
        order = list(MODES)
        rng.shuffle(order)
        for position, mode in enumerate(order, 1):
            # The archived probe launches both tool binaries. Give every child the same SONAME route.
            mode_env = environment(mode)

            def capture(args, **kwargs):
                return subprocess.check_output(args, env=mode_env, **kwargs)

            prior.subprocess = SimpleNamespace(check_output=capture)
            prior.edit_recipe = lambda argv, _mode, output: link_args(argv, output)
            row, children = prior.run_cohort(phase, block, position, 'mixed4+4', mode, 4, 4, mask,
                                             recipe, PUBLISHED, expected_compile, src, run)
            if phase == 'held':
                assert row['shared_libLLVM_backing_count'] == 1
                base = run/f'{phase}-{block:02}-mixed4+4-{mode}'
                expected_map = ROOT/f'work/dso/{mode}/libLLVM.so.22.1'
                inode = expected_map.stat().st_ino
                for idx in range(8):
                    mappings = (base/f'{idx}.smaps').read_text().splitlines()
                    matched = [m for line in mappings if (m := prior.VM_HEADER.match(line))
                               and Path(m[5]).name == 'libLLVM.so.22.1']
                    assert matched and all(Path(m[5]) == expected_map and int(m[4]) == inode for m in matched)
            if block:
                summary.append(row)
                processes.extend(children)
    return summary, processes


def summarize(rows, groups, metrics, rng):
    entries = []
    for group in sorted({tuple(row[key] for key in groups) for row in rows}):
        arms = {mode: sorted((row for row in rows if row['variant'] == mode and
                tuple(row[key] for key in groups) == group), key=lambda row: row['block']) for mode in MODES}
        assert [row['block'] for row in arms['rela']] == [row['block'] for row in arms['relr']]
        for metric in metrics:
            if arms['rela'][0][metric] == '':
                continue
            a, b = ([row[metric] for row in arms[mode]] for mode in MODES)
            med_a, med_b = statistics.median(a), statistics.median(b)
            lo, hi = paired_ci(a, b, rng)
            entries.append(dict(zip(groups, group)) | {
                'metric': metric, 'n_paired_blocks': len(a), 'rela_median': med_a, 'relr_median': med_b,
                'rela_p95': quantile(a, .95), 'relr_p95': quantile(b, .95), 'median_delta': med_b-med_a,
                'improvement_pct': 100*(med_a-med_b)/med_a if med_a else '',
                'improvement_ci95_lo': lo, 'improvement_ci95_hi': hi})
    return entries


def main():
    run = ROOT/'work/benchmark'
    run.mkdir()
    out = ROOT/'public-evidence'
    recipe, inputs = frozen_recipe()
    rng = random.Random(SEED)
    single_core_set = resolve_affinity('4,5,6,7')
    combos = [(mode, job) for mode in MODES for job in ('startup-version','kdbus-link')]
    single = []
    for block in range(-5, SINGLE_BLOCKS+1):
        order = combos.copy()
        rng.shuffle(order)
        for pos, (mode, job) in enumerate(order, 1):
            row = measure_one(run, recipe, job, mode, run/'timed.o')
            if block > 0:
                single.append({'block':block,'position':pos,'variant':mode,'job':job,'cpus':single_core_set, **row})
    write_csv(out/'SHARED_LLVM_STARTUP_BENCHMARK_RAW.csv', single)
    write_csv(out/'SHARED_LLVM_STARTUP_SUMMARY.csv', summarize(single, ('job',), prior.FROZEN_RESULTS, rng))

    mixed_mask = resolve_affinity('0,1,2,3,4,5,6,7')
    src, fixture = run/'clang-cohort.c', run/'clang-expected.o'
    prior.compile_fixture(src)
    subprocess.run([TOOLS/'clang','--target=armv7a-unknown-linux-gnueabi','-ffreestanding','-O2',
                    '-g','-c',src,'-o',fixture], env=environment('sdk-reference'), check=True)
    compile_hash = sha(fixture)
    mixed = []
    processes = []
    for phase, total in (('natural', NATURAL_BLOCKS), ('held', HELD_BLOCKS)):
        records, detail = measure_cohort(run, recipe, compile_hash, src, mixed_mask, phase, total, rng)
        mixed.extend(records)
        processes.extend(detail)
    write_csv(out/'SHARED_LLVM_MIXED_COHORT_RAW.csv', mixed)
    write_csv(out/'SHARED_LLVM_MIXED_PROCESS_RAW.csv', processes)
    metrics = ['wall_ms'] + ['cohort_'+group+metric+'_kib' for group in ('','llvm_') for metric in prior.MEMORY]
    write_csv(out/'SHARED_LLVM_MIXED_COHORT_SUMMARY.csv', summarize(mixed, ('phase',), metrics, rng))
    assert all(sha(row['guest_path']) == row['sha256'] for row in inputs)
    write_json(out/'benchmark-design.json', {
        'single_cpu_mask': single_core_set, 'mixed_cpu_mask': mixed_mask, 'cohort':'4 LLD + 4 Clang',
        'warmup_blocks_single': 6, 'warmup_blocks_each_mixed': 1, 'seed': SEED,
        'single_blocks': SINGLE_BLOCKS, 'mixed_natural_blocks': NATURAL_BLOCKS,
        'mixed_held_blocks': HELD_BLOCKS, 'lld_sha256':sha(LLD), 'clang_sha256':sha(TOOLS/'clang'),
        'clang_fixture_source_sha256':sha(src), 'clang_fixture_output_sha256':compile_hash,
        'kdbus_output_sha256':PUBLISHED, 'held_sampling':'ptrace exit barrier and smaps before release'})
    print(f'{len(single)} single samples; {len(mixed)} cohort samples; {len(processes)} child records')


if __name__ == '__main__':
    main()
