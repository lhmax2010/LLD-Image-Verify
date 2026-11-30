#!/usr/bin/env python3
"""Run paired links and separate exit-held PSS observations for the frozen object."""
import argparse
from pathlib import Path
import random
import statistics
import subprocess

from debug_common import ROOT, OUT, MODES, PUBLISHED, frozen_recipe, link_command, verify_inputs
from common import PRIOR, paired_ci, quantile, resolve_affinity, sha, write_csv, write_json
from benchmark_ab import parse_rollup

SEED = 882155
PROFILES = {'default': (), 'serial': ('--threads=1',)}
METRICS = ('wall_ms','user_ms','system_ms','peak_rss_kib','major_faults','minor_faults')


def record_link(run, argv, output):
    timer = PRIOR/'evidence/benchmark/bench-timer'
    stderr = run/'link.stderr'
    line = subprocess.check_output([timer,stderr,argv[0],*argv],text=True,timeout=30).split()
    assert len(line)==7 and int(line[-1])==0 and not stderr.stat().st_size
    return dict(zip(METRICS,[float(v) if i<3 else int(v) for i,v in enumerate(line[:-1])])) | identity(output)


def identity(output):
    digest = sha(output)
    assert digest==PUBLISHED
    return {'output_bytes':output.stat().st_size,'output_sha256':digest}


def record_pss(run, argv, output, label):
    cohort = Path('/light/work/cohort-probe')
    directory = run/label
    directory.mkdir()
    raw = subprocess.check_output([cohort,'held',directory,'--job',*argv],text=True,timeout=30)
    (directory/'run.out').write_text(raw)
    rows = [row.split() for row in raw.splitlines() if row.startswith('job ')]
    assert len(rows)==1 and rows[0][1:3]==['0','0'] and (directory/'0.stderr').stat().st_size==0
    metrics = parse_rollup((directory/'0.smaps_rollup').read_text())
    return {'rss_kib':metrics['Rss'],'pss_kib':metrics['Pss'],
            'private_dirty_kib':metrics['Private_Dirty'],**identity(output)}


def summarize(raw, fields, rng):
    data = []
    for profile in PROFILES:
        for metric in fields:
            a,b = ([row[metric] for row in raw if row['mode']==mode and row['profile']==profile] for mode in MODES)
            med_a,med_b = statistics.median(a),statistics.median(b)
            lo,hi = paired_ci(a,b,rng)
            data.append({'profile':profile,'metric':metric,'paired_blocks':len(a),
                         'baseline_median':med_a,'candidate_median':med_b,
                         'baseline_p95':quantile(a,.95),'candidate_p95':quantile(b,.95),
                         'candidate_minus_baseline':med_b-med_a,
                         'improvement_pct':100*(med_a-med_b)/med_a if med_a else '',
                         'improvement_ci95_lower':lo,'improvement_ci95_upper':hi})
    return data


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument('--blocks',type=int,default=48)
    cli.add_argument('--memory-blocks',type=int,default=12)
    args = cli.parse_args()
    run = ROOT/'work/benchmark'
    run.mkdir()
    mask = resolve_affinity('4,5,6,7')
    rng = random.Random(SEED)
    recipe,inputs = frozen_recipe()
    output = run/'timed.o'
    combinations = [(mode,profile) for profile in PROFILES for mode in MODES]
    for kind,n,warmup,fields in (
        ('BENCHMARK',args.blocks,6,(*METRICS,'output_bytes')),
        ('MEMORY',args.memory_blocks,2,('rss_kib','pss_kib','private_dirty_kib')),
    ):
        rows = []
        for block in range(1-warmup,n+1):
            order = combinations.copy()
            rng.shuffle(order)
            for position,(mode,profile) in enumerate(order,1):
                output.unlink(missing_ok=True)
                argv = link_command(recipe,mode,output,PROFILES[profile])
                if kind=='BENCHMARK':
                    measured = record_link(run,argv,output)
                else:
                    measured = record_pss(run,argv,output,f'held.{block}.{profile}.{mode}')
                if block>0:
                    rows.append({'block':block,'order':position,'mode':mode,'profile':profile,'cpus':mask,**measured})
        write_csv(OUT/f'DEBUG_STRING_{kind}_RAW.csv',rows)
        write_csv(OUT/f'DEBUG_STRING_{kind}_SUMMARY.csv',summarize(rows,fields,rng))
    write_json(OUT/'benchmark-design.json',{
        'paired_blocks':args.blocks,'pss_paired_blocks':args.memory_blocks,'warmup':6,'pss_warmup':2,
        'cpus':mask,'seed':SEED,'profiles':PROFILES,'output_sha256':PUBLISHED,
        'memory_metric':'smaps_rollup snapshot held at PTRACE_EVENT_EXIT with one LLD',
        'acceptance_gate':'At least 5% default wall median improvement with 95% CI excluding zero, and no output or material memory regression',
    })
    verify_inputs(inputs)


if __name__=='__main__':
    main()
