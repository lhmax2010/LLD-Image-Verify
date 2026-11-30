#!/usr/bin/env python3
"""Test loading the identical accelerator libLLVM into the BFD child only."""
import argparse
import json
import os
from pathlib import Path
import random
import statistics
import subprocess

from profile import ENV, PRIOR, ROOT, check_output, load, paired_ci, sha, write_csv

LIBRARY = '/emul/usr/lib64/libLLVM.so.22.1'


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('run', type=Path)
    parser.add_argument('--blocks', type=int, default=32)
    args = parser.parse_args()
    output = args.run.resolve()
    output.mkdir()
    os.sched_setaffinity(0, {4, 5, 6, 7})
    plans = load(PRIOR/'evidence/replay/link-replay.json')['commands']
    frozen = load(PRIOR/'evidence/replay/frozen-inputs.json')
    for row in frozen['ordered_response_and_objects'] + frozen['sdk_resources']:
        assert sha(row['guest_path']) == row['sha256']
    timer = str(PRIOR/'evidence/benchmark/bench-timer')
    rng = random.Random(73320)
    jobs = [f'{mode}-{kind}' for mode in ('bfd','bfd-preload','lld') for kind in ('version','full')]
    cases = {}
    link = output/'link-result.o'
    for case in jobs:
        mode, kind = case.rsplit('-',1)
        family = mode.split('-')[0]
        recipe = plans[family]['plain']
        assert sha(recipe['exec_path']) == load(PRIOR/f'evidence/benchmark/default_threads-{family}.json')['tool_sha256']
        raw = recipe['argv'].copy() if kind=='full' else [recipe['argv'][0],'--version']
        if kind=='full':
            raw[raw.index('-o')+1] = str(link)
        cases[case] = (recipe['exec_path'], raw, recipe['output']['sha256'] if kind=='full' else None)
    rows = []
    unfiltered = output/'loader-list.out'
    with unfiltered.open('w') as stream:
        for family in ('bfd','lld'):
            exe, _, _ = cases[family+'-version']
            stream.write(f'{family}\n')
            stream.flush()
            subprocess.run(['/emul/usr/lib64/ld-linux-x86-64.so.2','--list',exe],stdout=stream,check=True,env=ENV)
    (output/'libLLVM.sha256').write_text(sha(LIBRARY)+'\n')
    for block in range(-4,args.blocks):
        order = jobs.copy()
        rng.shuffle(order)
        for position, case in enumerate(order,1):
            exe, raw, expected = cases[case]
            stderr = output/(case+'.stderr')
            link.unlink(missing_ok=True)
            preload = LIBRARY if case.startswith('bfd-preload-') else ''
            wrapper = str(ROOT/'work/child-env')
            result = subprocess.check_output([timer,str(stderr),wrapper,'child-env',preload,exe,*raw],env=ENV,text=True).split()
            wall,user,system,rss,major,minor,status = result
            assert status=='0' and stderr.stat().st_size==0, case
            if expected:
                check_output(link,expected)
            if block>=0:
                rows.append({'block':block+1,'order':position,'mode':case,'wall_ms':float(wall),
                             'user_ms':float(user),'system_ms':float(system),'peak_rss_kib':int(rss),
                             'major_faults':int(major),'minor_faults':int(minor),'output_sha256':expected or ''})
    write_csv(output/'loader-contrast.csv',rows)
    summary = []
    for kind in ('version','full'):
        for variant in ('bfd-preload','lld'):
            for metric in ('wall_ms','user_ms','system_ms','peak_rss_kib'):
                a,b = ([row[metric] for row in rows if row['mode']==name+'-'+kind] for name in ('bfd',variant))
                low,high = paired_ci(a,b,rng)
                x,y = statistics.median(a),statistics.median(b)
                summary.append(dict(job=kind,variant=variant,metric=metric,n_pairs=args.blocks,bfd_median=x,variant_median=y,
                                    delta=y-x,ci95_improvement_low=low,ci95_improvement_high=high))
    write_csv(output/'loader-contrast-summary.csv',summary)
    for kind in ('version','full'):
        case = 'bfd-preload-'+kind
        exe, raw, expected = cases[case]
        for i in range(4):
            dst=output/f'{case}.mem.{i:02}'
            dst.mkdir()
            with (dst/'probe.out').open('w') as stdout, (dst/'probe.err').open('w') as stderr:
                subprocess.run([str(ROOT/'work/memory-probe'),str(dst),'sample',exe,*raw],env=ENV|{'SIDE_EFFECT_PRELOAD':LIBRARY},
                               stdout=stdout,stderr=stderr,check=True)
            if expected:
                check_output(link,expected)
    print(f'{len(rows)} isolated loader-envelope samples; actual BFD objects unchanged')


if __name__=='__main__':
    main()
