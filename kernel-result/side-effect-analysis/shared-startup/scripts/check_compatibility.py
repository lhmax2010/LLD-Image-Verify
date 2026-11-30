#!/usr/bin/env python3
"""Reuse all 22 compatibility cases for each of the SDK, RELA and RELR."""
import subprocess
import sys
from types import SimpleNamespace

from startup_common import ALL_MODES, LLD, ROOT, TOOLS, environment, link_args
import compatibility
from common import PUBLISHED, sha, write_json


def main():
    work = ROOT/'work/compatibility'
    wrappers = ROOT/'work/compat-tools'
    wrappers.mkdir(exist_ok=True)
    locations = {}
    for mode in ALL_MODES:
        directory = wrappers/mode
        directory.mkdir(exist_ok=True)
        linker = directory/'ld.lld'
        linker.write_text(f'#!/bin/sh\nexport LD_LIBRARY_PATH="{environment(mode)["LD_LIBRARY_PATH"]}"\n'
                          f'exec "{LLD}" "$@"\n')
        linker.chmod(0o755)
        locations[mode] = str(linker)

    def edit(recipe, mode, output):
        cmd = link_args(recipe, output)
        cmd[0] = locations[mode]
        return cmd

    def check_output(args, **kwargs):
        if args[:2] == ['readelf', '-dW'] and args[-1] in locations.values():
            args = [*args[:-1], str(LLD)]
        return subprocess.check_output(args, **kwargs)

    # Keep the archived harness and its verification unmodified.
    compatibility.edit_recipe = edit
    compatibility.modes = lambda _: ALL_MODES
    compatibility.subprocess = SimpleNamespace(run=subprocess.run, check_output=check_output)
    sys.argv = [sys.argv[0], str(work)]
    compatibility.main()
    published = ROOT/'public-evidence'
    for src, dst in (('LLD_LINKAGE_COMPATIBILITY_MATRIX.csv','SHARED_LLVM_COMPATIBILITY_MATRIX.csv'),
                     ('kdbus-output-identity.json','kdbus-output-identity.json')):
        (published/dst).write_bytes((work/src).read_bytes())
    assert all(sha(work/f'kdbus-{mode}.o') == PUBLISHED for mode in ALL_MODES)
    # Exercise Clang itself in each library environment, including LTO emission.
    checks = []
    source = work/'clang-probe.c'
    source.write_text('unsigned probe(unsigned x) { return 3u*x + 6u; }\n')
    output = work/'clang-probe.o'
    for arch, (triple, *_) in compatibility.TARGETS.items():
        for kind, flags in (('ELF', []), ('full LTO', ['-flto=full']), ('ThinLTO', ['-flto=thin'])):
            expected = None
            for mode in ALL_MODES:
                subprocess.run([TOOLS/'clang', '--target='+triple, '-O2', *flags, '-c', source,
                                '-o', output], env=environment(mode), check=True)
                assert output.read_bytes()[:4] == (b'\x7fELF' if kind == 'ELF' else b'BC\xc0\xde')
                digest = sha(output)
                expected = expected or digest
                assert expected == digest
                checks.append({'target': arch, 'output_kind': kind, 'mode': mode,
                               'result': 'PASS', 'sha256': digest})
    write_json(published/'clang-output-identity.json', checks)


if __name__ == '__main__':
    main()
