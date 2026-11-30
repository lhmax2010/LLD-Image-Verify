#!/usr/bin/env python3
"""Replay only new diagnostics and targeted contrasts using the frozen Phase 12 link."""
import argparse
import csv
import json
import os
from pathlib import Path
import random
import re
import shutil
import statistics
import struct
import subprocess
import sys

ROOT = Path('/analysis')
PRIOR = Path('/phase12')
ENV = {'LC_ALL': 'C', 'TZ': 'UTC', 'PATH': '/usr/bin:/bin'}
sys.path.insert(0, str(PRIOR / 'scripts'))
from benchmark_linkers import paired_ci, sha  # noqa: E402


def load(path):
    return json.loads(path.read_text())


def write_csv(path, rows):
    with path.open('w', newline='') as stream:
        writer = csv.DictWriter(stream, fieldnames=list(rows[0]), lineterminator='\n')
        writer.writeheader()
        writer.writerows(rows)


def strip_debug_merge_flags(blob):
    assert blob[:7] == b'\x7fELF\x01\x01\x01' and struct.unpack_from('<HH', blob, 16) == (1, 40)
    shoff, entsize, count, table = struct.unpack_from('<I10xHHH', blob, 32)
    assert entsize == 40 and table < count
    strings, string_size = struct.unpack_from('<II', blob, shoff + entsize*table + 16)
    changed = bytearray(blob)
    count_changed = 0
    for i in range(count):
        offset = shoff + i * entsize
        name, _, flags = struct.unpack_from('<III', blob, offset)
        assert name < string_size
        end = blob.index(b'\x00', strings + name, strings + string_size)
        if blob[strings + name:end] == b'.debug_str' and flags & 0x10:
            assert flags & 0x20 and not flags & 0x2
            struct.pack_into('<I', changed, offset + 8, flags & ~0x30)
            count_changed += 1
    return bytes(changed), count_changed


def prepare_derived(frozen, run):
    for variant in ('shadow-control', 'shadow-no-debug-merge'):
        (run / variant).mkdir()
    response = run / 'diagnostic-response.rsp'
    names = []
    receipt = []
    records = frozen['ordered_response_and_objects']
    originals = Path(records[0]['guest_path']).read_text().split()
    assert len(originals) == 19
    assert originals == [row['guest_path'] for row in records[1:1 + len(originals)]]
    for path in originals:
        original = Path(path)
        blob = original.read_bytes()
        derived, n = strip_debug_merge_flags(blob)
        control_path = run / 'shadow-control' / original.name
        variant_path = run / 'shadow-no-debug-merge' / original.name
        control_path.write_bytes(blob)
        variant_path.write_bytes(derived)
        names.append(str(run / 'active-shadow' / original.name))
        receipt.append({'object': original.name, 'control_sha256': sha(control_path),
                        'variant_sha256': sha(variant_path), 'section_headers_changed': n})
    response.write_text('\n'.join(names) + '\n')
    (run / 'derived-inputs.json').write_text(json.dumps(receipt, indent=2) + '\n')
    return response


def check_output(out, expected):
    if not out.exists() or (expected is not None and sha(out) != expected):
        raise ValueError(f'Unexpected output: {out.name}')
    return sha(out), out.stat().st_size


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('run', type=Path)
    parser.add_argument('--blocks', type=int, default=32)
    parser.add_argument('--cpus', default='4,5,6,7')
    args = parser.parse_args()
    run = args.run.resolve()
    run.mkdir()
    frozen = load(PRIOR/'evidence/replay/frozen-inputs.json')
    for row in frozen['ordered_response_and_objects'] + frozen['sdk_resources']:
        assert sha(row['guest_path']) == row['sha256']
    replay = load(PRIOR/'evidence/replay/link-replay.json')
    tools = {name: replay['commands'][name]['plain'] for name in ('bfd', 'lld')}
    controls = {name: tools[name]['output']['sha256'] for name in tools}
    for name in tools:
        historical = load(PRIOR/f'evidence/benchmark/default_threads-{name}.json')
        assert sha(tools[name]['exec_path']) == historical['tool_sha256']
    affinity = set(map(int, args.cpus.split(',')))
    assert affinity <= os.sched_getaffinity(0) and len(affinity) == 4
    os.sched_setaffinity(0, affinity)
    response = prepare_derived(frozen, run)
    output = run / 'link-result.o'

    def command(name, flags=(), version=False, copied=False):
        row = tools[name]
        argv = row['argv'].copy()
        if version:
            argv = [argv[0], '--version']
        else:
            argv[argv.index('-o')+1] = str(output)
            if copied:
                argv[-1] = '@' + str(response)
            argv.extend(flags)
        return row['exec_path'], argv

    def activate(mode):
        if mode is None:
            return
        link = run / 'active-shadow'
        link.unlink(missing_ok=True)
        link.symlink_to(mode)

    probes = {
        'bfd-full': ('bfd', {}, (), False, None),
        'lld-full': ('lld', {}, (), False, None),
        'bfd-version': ('bfd', {}, (), True, None),
        'lld-version': ('lld', {}, (), True, None),
        'lld-merge-control': ('lld', {}, ('--threads=1',), False, 'shadow-control'),
        'lld-no-debug-merge': ('lld', {}, ('--threads=1',), False, 'shadow-no-debug-merge'),
        'bfd-merge-control': ('bfd', {}, (), False, 'shadow-control'),
        'bfd-no-debug-merge': ('bfd', {}, (), False, 'shadow-no-debug-merge'),
        'lld-arena1': ('lld', {'GLIBC_TUNABLES': 'glibc.malloc.arena_max=1'}, (), False, None),
    }
    rng = random.Random(762730)
    timer = PRIOR / 'evidence/benchmark/bench-timer'
    samples = []
    metrics = ('wall_ms','user_ms','system_ms','peak_rss_kib','major_faults','minor_faults')
    variant_hashes = {}
    with (run/'mode-design.json').open('w') as file:
        json.dump({'affinity': sorted(affinity), 'blocks': args.blocks, 'modes': probes,
                   'timer_sha256': sha(timer), 'environment_fixed': True}, file, indent=2)
    for block in range(-4, args.blocks):
        modes = list(probes)
        rng.shuffle(modes)
        for order, label in enumerate(modes, 1):
            name, environment, flags, version, shadow = probes[label]
            activate(shadow)
            exe, argv = command(name, flags, version, bool(shadow))
            output.unlink(missing_ok=True)
            stderr = run/(label+'.stderr')
            timer_result = subprocess.check_output([str(timer), str(stderr), exe, *argv], env=ENV|environment, text=True)
            wall, user, system, rss, major, minor, status = timer_result.split()
            assert status == '0'
            if version:
                digest, size = '', ''
            else:
                expect = controls[name] if shadow != 'shadow-no-debug-merge' else variant_hashes.get(name)
                digest, size = check_output(output, expect)
                if shadow == 'shadow-no-debug-merge':
                    variant_hashes[name] = digest
            if block >= 0:
                samples.append({'block':block+1, 'order':order, 'mode':label,
                                **dict(zip(metrics,[float(wall),float(user),float(system),int(rss),int(major),int(minor)])),
                                'output_bytes':size, 'output_sha256':digest})
    write_csv(run/'targeted-comparisons.csv', samples)
    contrasts = [('startup_version','bfd-version','lld-version'),('full_matched_calibration','bfd-full','lld-full'),
                 ('lld_full_vs_version','lld-version','lld-full'),('bfd_full_vs_version','bfd-version','bfd-full'),
                 ('lld_debug_merge_flags','lld-merge-control','lld-no-debug-merge'),
                 ('bfd_debug_merge_flags_placebo','bfd-merge-control','bfd-no-debug-merge'),
                 ('lld_allocator_arenas','lld-full','lld-arena1')]
    summary = []
    for contrast, baseline, changed in contrasts:
        for key in ('wall_ms','user_ms','system_ms','peak_rss_kib','minor_faults'):
            first, second = ([row[key] for row in samples if row['mode']==mode] for mode in (baseline,changed))
            lo, hi = paired_ci(first,second,rng)
            a, b = statistics.median(first), statistics.median(second)
            summary.append({'contrast':contrast,'metric':key,'n_pairs':args.blocks,'control':baseline,'variant':changed,
                            'control_median':a,'variant_median':b,'variant_minus_control':b-a,
                            'improvement_pct':100*(a-b)/a if a else '', 'ci95_improvement_low':lo,'ci95_improvement_high':hi})
    write_csv(run/'targeted-summary.csv', summary)

    for label, (name, environment, flags, version, shadow) in probes.items():
        activate(shadow)
        exe, argv = command(name, flags, version, bool(shadow))
        if label in ('bfd-full','lld-full','bfd-version','lld-version'):
            for i in range(12):
                with (run/f'{label}.rtld.{i:02}.out').open('w') as stream:
                    subprocess.run([str(timer),str(run/f'{label}.rtld.{i:02}.err'),exe,*argv],
                                   env=ENV|{'LD_DEBUG':'statistics'},stdout=stream,check=True)
                if not version:
                    check_output(output,controls[name])
        if label in ('bfd-full','lld-full','lld-merge-control','lld-no-debug-merge','lld-arena1','bfd-version','lld-version'):
            for i in range(4):
                dst = run/f'{label}.mem.{i:02}'
                dst.mkdir()
                with (dst/'probe.out').open('w') as stdout, (dst/'probe.err').open('w') as stderr:
                    subprocess.run([str(ROOT/'work/memory-probe'),str(dst),'sample',exe,*argv],
                                   env=ENV|environment,stdout=stdout,stderr=stderr,check=True)
                if not version:
                    check_output(output,variant_hashes[name] if shadow=='shadow-no-debug-merge' else controls[name])
        if name == 'lld' and not version:
            for i in range(6):
                trace = run/f'{label}.time.{i:02}.json'
                subprocess.run([str(timer),str(run/f'{label}.trace.stderr'),exe,*argv,
                                '--time-trace='+str(trace),'--time-trace-granularity=0'],env=ENV|environment,check=True,
                               stdout=subprocess.DEVNULL)
                check_output(output,variant_hashes[name] if shadow=='shadow-no-debug-merge' else controls[name])
        if label == 'bfd-full':
            for i in range(8):
                stderr = run/f'bfd.scope.{i:02}.err'
                subprocess.run([str(timer),str(stderr),exe,*argv],env=ENV|{'LD_PRELOAD':str(ROOT/'work/bfd-probe.so')},
                               stdout=subprocess.DEVNULL,check=True)
                check_output(output,controls[name])
    for row in frozen['ordered_response_and_objects'] + frozen['sdk_resources']:
        assert sha(row['guest_path']) == row['sha256']
    print(f'{len(samples)} targeted timing samples, frozen inputs unchanged, output hashes checked')


if __name__ == '__main__':
    main()
