#!/usr/bin/env python3
"""Measure covered cumulative allocation requests by the immediate calling ELF image."""
import argparse
import os
from pathlib import Path
import struct
import subprocess

from profile import ENV, PRIOR, ROOT, check_output, load, prepare_derived, sha, write_csv


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('run', type=Path)
    a = parser.parse_args()
    run = a.run.resolve()
    run.mkdir()
    os.sched_setaffinity(0, {4,5,6,7})
    frozen = load(PRIOR/'evidence/replay/frozen-inputs.json')
    for row in frozen['ordered_response_and_objects'] + frozen['sdk_resources']:
        assert sha(row['guest_path']) == row['sha256']
    replay = load(PRIOR/'evidence/replay/link-replay.json')['commands']
    output = run/'link-result.o'
    rsp = prepare_derived(frozen, run)
    reference = load(ROOT/'public-evidence/derived-inputs.json')
    assert reference == load(run/'derived-inputs.json')
    prior = ROOT/'public-evidence/targeted-comparisons.csv'
    import csv
    with prior.open() as stream:
        different = next(row['output_sha256'] for row in csv.DictReader(stream) if row['mode']=='lld-no-debug-merge')
    rows = []
    for mode, family, version, shadow in (('bfd-version','bfd',True,None),('bfd-full','bfd',False,None),
            ('lld-version','lld',True,None),('lld-merge-control','lld',False,'shadow-control'),
            ('lld-no-debug-merge','lld',False,'shadow-no-debug-merge')):
        plan = replay[family]['plain']
        assert sha(plan['exec_path']) == load(PRIOR/f'evidence/benchmark/default_threads-{family}.json')['tool_sha256']
        if shadow:
            mount = run/'active-shadow'
            mount.unlink(missing_ok=True)
            mount.symlink_to(shadow)
        argv = plan['argv'].copy()
        if version:
            argv = [argv[0],'--version']
        else:
            argv[argv.index('-o')+1] = str(output)
            if shadow:
                argv[-1] = '@'+str(rsp)
                argv.append('--threads=1')
        for sample in range(4):
            log = run/f'{mode}.{sample:02}.bin'
            out = run/f'{mode}.{sample:02}.err'
            output.unlink(missing_ok=True)
            cmd=[str(ROOT/'work/child-env'),str(ROOT/'work/allocation-probe.so'),plan['exec_path'],*argv]
            with out.open('w') as err:
                subprocess.run(cmd,env=ENV|{'SIDE_ALLOC_LOG':str(log)},stdout=subprocess.DEVNULL,stderr=err,check=True)
            assert out.stat().st_size==0
            if not version:
                check_output(output,different if mode=='lld-no-debug-merge' else plan['output']['sha256'])
            counts = list(struct.iter_unpack('<QQ',log.read_bytes()))
            assert len(counts)==12 and any(calls for calls,_ in counts)
            for i, family_name in enumerate(('linker_executable','libLLVM','libbfd','other')):
                for j, function in enumerate(('malloc','calloc','realloc')):
                    calls, requested = counts[3*i+j]
                    rows.append(dict(mode=mode,sample=sample,immediate_caller=family_name,
                                     function=function,calls=calls,cumulative_requested_bytes=requested))
    write_csv(run/'allocation-requests.csv',rows)
    print('4 samples per mode, interposed malloc/calloc/realloc; all output identities checked')


if __name__=='__main__':
    main()
