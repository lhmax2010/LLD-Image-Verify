#!/usr/bin/env python3
"""Exercise a packed relative pointer under each loader, then summarize bindings."""
from collections import Counter
import os
from pathlib import Path
import re
import subprocess
import sys

from startup_common import LLD, MODES, ROOT, TOOLS, environment
from common import sha, write_json


def trace(mode, args, env, work):
    process = subprocess.run(args, env=env | {'LD_DEBUG': 'statistics,libs,bindings'},
                             capture_output=True, text=True, timeout=30, check=True)
    (work/f'{mode}.ld-debug.raw').write_text(process.stderr)
    startup = True
    counts = Counter()
    for line in process.stderr.splitlines():
        if 'transferring control:' in line:
            startup = False
        if startup and (hit := re.search(r'binding file (.*?) \[\d+\] to (.*?) \[\d+\]', line)):
            counts[tuple(Path(item).name for item in hit.groups())] += 1
    stats = {}
    for line in process.stderr.splitlines():
        if re.match(r'^\s*\d+:\s*runtime linker statistics:', line):
            continue
        if hit := re.search(r'^\s*\d+:\s*((?:total startup|\w+ needed|number of|final number of)[^:]+):\s*(\d+)', line):
            stats[hit[1]] = int(hit[2])
    assert counts and 'LLD 22.1.8' in process.stdout and stats
    return {'mode': mode, 'version_output': process.stdout.strip(), 'statistics': stats,
            'startup_bindings': [{'source': source, 'destination': destination, 'count': count}
                                 for (source, destination), count in counts.most_common()]}


def main():
    work = ROOT/'work/loader-pilot'
    work.mkdir(exist_ok=True)
    published = ROOT/'public-evidence'
    base = {k: v for k, v in os.environ.items() if k != 'LD_LIBRARY_PATH'}
    archived = Path('/emul/usr/lib64')
    probe = work/'probe'
    src, consumer = work/'pointer.c', work/'consumer.c'
    src.write_text('#include <unistd.h>\nstatic volatile int value=42;\n'
                   'static volatile int *volatile ptr=&value;\n'
                   'int probe_value(void) { return getpid()>0 ? *ptr : 0; }\n')
    consumer.write_text('int probe_value(void);\nint main(void) { return probe_value()==42 ? 0 : 1; }\n')
    dso = work/'librelrprobe.so'
    subprocess.run([TOOLS/'clang', '-fPIC', '-shared', '-Wl,-z,pack-relative-relocs,-soname,librelrprobe.so',
                    src, '-o', dso], env=environment('sdk-reference'), check=True)
    subprocess.run([TOOLS/'clang', consumer, '-L'+str(work), '-lrelrprobe', '-Wl,-rpath,$ORIGIN',
                    '-o', probe], env=environment('sdk-reference'), check=True)
    tags = subprocess.check_output(['readelf', '-dV', dso], env=base, text=True)
    assert '(RELR)' in tags and 'GLIBC_ABI_DT_RELR' in tags
    results = []
    for mode, loader, search in (('experiment-host', Path('/lib64/ld-linux-x86-64.so.2'), None),
                                 ('archived-Tizen', archived/'ld-linux-x86-64.so.2', archived)):
        cmd = [loader, '--library-path', f'{search}:{work}', probe] if search else [probe]
        subprocess.run(cmd, env=base, check=True, timeout=10)
        libc = search/'libc.so.6' if search else Path('/usr/lib/x86_64-linux-gnu/libc.so.6')
        assert 'GLIBC_ABI_DT_RELR' in subprocess.check_output(['readelf','-VW',libc], env=base, text=True)
        results.append({'environment': mode, 'loader_sha256': sha(loader), 'libc_sha256': sha(libc),
                        'glibc_relr_abi': True, 'relative_pointer_consumer_exit': 0})
    write_json(published/'loader-pilot.json', {'relative_pointer_dso': sha(dso), 'cases': results})
    archived_args = [archived/'ld-linux-x86-64.so.2', '--library-path', archived,
                     '/emul/usr/bin/ld.lld', '--version']
    traces = [trace('archived-Tizen', archived_args, base, work)]
    if '--pilot-only' not in sys.argv:
        for mode in MODES:
            traces.append(trace(mode, [LLD,'--version'], environment(mode), work))
            for tool in (LLD, TOOLS/'clang'):
                process = subprocess.run([tool,'--version'], env=environment(mode)|{'LD_DEBUG':'libs'},
                                         capture_output=True,text=True,check=True)
                assert f'calling init: /startup/work/dso/{mode}/libLLVM.so.22.1' in process.stderr
                (work/f'{mode}-{tool.name}.loader.raw').write_text(process.stderr)
    write_json(published/'loader-startup-bindings.json', traces)
    print('Both RELR loader pilots passed; captured', len(traces), 'startup trace groups')


if __name__ == '__main__':
    main()
