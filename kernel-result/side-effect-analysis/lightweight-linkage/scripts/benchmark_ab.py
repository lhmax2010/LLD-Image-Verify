#!/usr/bin/env python3
"""Measure Phase 12 frozen links, real batches and simultaneous PSS in separate runs."""
import argparse
from collections import defaultdict
import csv
from pathlib import Path
import random
import re
import shutil
import statistics
import subprocess

from common import PRIOR, ROOT, TOOLS, edit_recipe, frozen_recipe, modes, paired_ci, quantile, resolve_affinity, sha, write_csv, write_json

FROZEN_RESULTS = ('wall_ms','user_ms','system_ms','peak_rss_kib','major_faults','minor_faults')
MEMORY = ('Rss','Pss','Private_Dirty')
VM_HEADER=re.compile(r'^([0-9a-f]+)-([0-9a-f]+) [rwxps-]{4} [0-9a-f]+ (\S+) +([0-9]+) *(.*)$')
VM_METRIC=re.compile(r'^(Rss|Pss|Private_Dirty):\s+(\d+) kB$', re.M)


def new_dir(path):
    path.mkdir()
    return path


def one_link(run, expected, choices, recipe, blocks, affinity, rng):
    timer=str(PRIOR/'evidence/benchmark/bench-timer')
    output=run/'timed.o'
    rows=[]
    scenarios=[(mode,job) for mode in choices for job in ('version','kdbus-default','kdbus-threads1')]
    for block in range(-6,blocks):
        order=scenarios.copy()
        rng.shuffle(order)
        for position,(mode,job) in enumerate(order,1):
            output.unlink(missing_ok=True)
            args=edit_recipe(recipe,mode,output,('--threads=1',) if job=='kdbus-threads1' else ())
            if job=='version':
                args=[args[0],'--version']
            stderr=run/f'{mode}.{job}.stderr'
            output_record=subprocess.check_output([timer,str(stderr),args[0],*args],text=True).split()
            assert len(output_record)==7 and int(output_record[-1])==0 and stderr.stat().st_size==0
            values=[float(v) if i<3 else int(v) for i,v in enumerate(output_record[:-1])]
            digest=sha(output) if job!='version' else ''
            assert job=='version' or digest==expected
            if block>=0:
                rows.append({'block':block+1,'position':position,'variant':mode,'job':job,'cpus':affinity,
                             **dict(zip(FROZEN_RESULTS,values)),'output_sha256':digest,
                             'output_bytes':output.stat().st_size if digest else ''})
    return rows


def compile_fixture(path):
    functions='\n'.join(f'unsigned entry_{i}(unsigned x) {{ return (x * {2*i+1}u) ^ (x >> {(i%9)+1}); }}' for i in range(192))
    path.write_text(functions+'\n')


def parse_rollup(raw):
    counts={key:int(amount) for key,amount in VM_METRIC.findall(raw)}
    assert counts.keys()==set(MEMORY)
    return counts


def mapped_groups(raw):
    totals=defaultdict(int)
    identities=set()
    group=''
    for line in raw.splitlines():
        if match:=VM_HEADER.match(line):
            _,_,device,inode,path=match.groups()
            filename=Path(path).name
            if filename=='libLLVM.so.22.1':
                group='llvm'
                identities.add((device,inode))
            elif filename.startswith('libLLVMForLLD.so'):
                group='lld_small_dso'
            else:
                group=''
        elif group and (match:=VM_METRIC.match(line)):
            totals[group+'_'+match[1]]+=int(match[2])
    return totals,identities


def run_cohort(phase, block, position, job, mode, nld, nclang, affinity, recipe, expected, compile_sha, src, run):
    evidence=new_dir(run/f'{phase}-{block:02}-{job}-{mode}')
    commands=[]
    outputs=[]
    for idx in range(nld+nclang):
        target=evidence/f'output-{idx}.o'
        role='LLD' if idx<nld else 'Clang'
        args=edit_recipe(recipe,mode,target) if role=='LLD' else [str(TOOLS/'clang'),
                 '--target=armv7a-unknown-linux-gnueabi','-ffreestanding','-O2','-g','-c',str(src),'-o',str(target)]
        commands+=['--job',*args]
        outputs.append((role,target))
    cohort=str(ROOT/'work/cohort-probe')
    held=phase.startswith('held')
    receipts=subprocess.check_output([cohort,'held' if held else 'natural',str(evidence),*commands],text=True,timeout=30)
    (evidence/'run.out').write_text(receipts)
    process_rows=[]
    same_llvm=set()
    for line in receipts.splitlines():
        fields=line.split()
        if fields[0]!='job':
            continue
        _,index,rc,peak,user,system=fields
        idx=int(index)
        role,target=outputs[idx]
        assert rc=='0' and (evidence/f'{idx}.stderr').stat().st_size==0
        assert sha(target)==(expected if role=='LLD' else compile_sha)
        metrics, group={}, {}
        if held:
            record=(evidence/f'{idx}.smaps_rollup').read_text()
            metrics=parse_rollup(record)
            group,ids=mapped_groups((evidence/f'{idx}.smaps').read_text())
            same_llvm.update(ids)
        process_rows.append(dict(phase=phase,block=block,job=job,variant=mode,slot=idx,role=role,
            process_peak_rss_kib=int(peak),user_ms=float(user),system_ms=float(system),
            **{f'{key}_kib':metrics.get(key,'') for key in MEMORY},
            **{f'{label}_{key}_kib': group.get(f'{label}_{key}',0) if held else ''
               for label in ('llvm','lld_small_dso') for key in MEMORY}))
        target.unlink()
    assert len(process_rows)==nld+nclang
    wall=re.search(r'^wall_ms ([\d.]+)$',receipts,re.M)
    totals={f'cohort_{key}_kib':sum(row[f'{key}_kib'] for row in process_rows) if held else '' for key in MEMORY}
    for label in ('llvm','lld_small_dso'):
        totals.update({f'cohort_{label}_{key}_kib':sum(row[f'{label}_{key}_kib'] for row in process_rows) if held else ''
                       for key in MEMORY})
    summary=dict(phase=phase,block=block,position=position,job=job,variant=mode,nlld=nld,nclang=nclang,cpus=affinity,
                 wall_ms=float(wall[1]) if wall else '',shared_libLLVM_backing_count=len(same_llvm) if held else '',**totals)
    return summary,process_rows


def stats(raw, groups, fields, rng):
    subsets = defaultdict(list)
    for row in raw:
        subsets[tuple(row[k] for k in groups)].append(row)
    rows=[]
    idx=groups.index('variant')
    for group, seq in sorted(subsets.items()):
        shared_key=group[:idx]+('shared',)+group[idx+1:]
        baseline=sorted(subsets[shared_key],key=lambda row:row['block'])
        seq=sorted(seq,key=lambda row:row['block'])
        assert [r['block'] for r in seq]==[r['block'] for r in baseline]
        for metric in fields:
            if seq[0][metric]=='': continue
            a,b=([r[metric] for r in g] for g in (baseline,seq))
            v,ctrl=statistics.median(b),statistics.median(a)
            lo,hi=paired_ci(a,b,rng)
            rows.append({**dict(zip(groups,group)),'metric':metric,'n':len(b),'median':v,'p95':quantile(b,.95),
                         'shared_median':ctrl,'delta':v-ctrl,'improvement_pct':(ctrl-v)/ctrl*100 if ctrl else '',
                         'ci95_improvement_lo':lo,'ci95_improvement_hi':hi})
    return rows


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('run',type=Path)
    parser.add_argument('compatibility',type=Path)
    parser.add_argument('--blocks',type=int,default=48)
    parser.add_argument('--natural-blocks',type=int,default=16)
    parser.add_argument('--held-blocks',type=int,default=8)
    parser.add_argument('--include-small-dso',action='store_true')
    parser.add_argument('--resume-single-from',type=Path,help='Reuse a completed, matching single-process run')
    args=parser.parse_args()
    run=new_dir(args.run.resolve())
    recipe,inputs=frozen_recipe()
    variant_names=modes(args.include_small_dso)
    expected=sha(args.compatibility/'kdbus-shared.o')
    for variant in variant_names:
        assert sha(args.compatibility/f'kdbus-{variant}.o')==expected
    rng=random.Random(167443)
    single_mask=resolve_affinity('4,5,6,7')
    if args.resume_single_from:
        previous=args.resume_single_from
        with (previous/'LLD_LINKAGE_BENCHMARK_RAW.csv').open() as stream:
            single=list(csv.DictReader(stream))
        combos={(row['block'],row['variant'],row['job']) for row in single}
        assert len(single)==len(combos)==3*len(variant_names)*args.blocks
        assert set(row['variant'] for row in single)==set(variant_names)
        assert all(row['cpus']==single_mask and (row['job']=='version' or row['output_sha256']==expected) for row in single)
        for name in ('LLD_LINKAGE_BENCHMARK_RAW.csv','LLD_LINKAGE_BENCHMARK_SUMMARY.csv'):
            shutil.copyfile(previous/name,run/name)
    else:
        single=one_link(new_dir(run/'single'),expected,variant_names,recipe,args.blocks,single_mask,rng)
        write_csv(run/'LLD_LINKAGE_BENCHMARK_RAW.csv',single)
        write_csv(run/'LLD_LINKAGE_BENCHMARK_SUMMARY.csv',stats(single,('job','variant'),FROZEN_RESULTS,rng))
    cohort_mask='0,1,2,3,4,5,6,7'
    src=run/'clang-cohort.c'
    compile_fixture(src)
    object_tmp=run/'clang-expected.o'
    subprocess.run([str(TOOLS/'clang'),'--target=armv7a-unknown-linux-gnueabi','-ffreestanding','-O2','-g','-c',
                    str(src),'-o',str(object_tmp)],check=True)
    expected_compile=sha(object_tmp)
    cases={'link1':(1,0),'link2':(2,0),'link4':(4,0),'link8':(8,0),
           'mixed2+2':(2,2),'mixed4+4':(4,4),'clang4':(0,4)}
    write_json(run/'benchmark-design.json',{'seed':167443,'single_cpu_mask':single_mask,'cohort_cpu_mask':cohort_mask,
        'single_blocks':args.blocks,'natural_cohort_blocks':args.natural_blocks,'held_snapshots_per_case':args.held_blocks,
        'cohorts':cases,'clang_fixture_source_sha256':sha(src),'clang_fixture_output_sha256':expected_compile,
        'clang_executable_sha256':sha(TOOLS/'clang'),'frozen_kdbus_output_sha256':expected,'variants':variant_names})
    summaries=[]
    detail=[]
    for phase,total,selected_jobs,mask in (('held4cpu',args.held_blocks,['link1'],single_mask),
            ('natural',args.natural_blocks,cases,cohort_mask),('held',args.held_blocks,cases,cohort_mask)):
        affinity=resolve_affinity(mask)
        variants=[(job,mode) for job in selected_jobs for mode in variant_names]
        for block in range(0,total+1):
            order=variants.copy()
            rng.shuffle(order)
            for position,(job,mode) in enumerate(order,1):
                recorded,processes=run_cohort(phase,block,position,job,mode,*cases[job],affinity,recipe,expected,
                                              expected_compile,src,run)
                if block:
                    summaries.append(recorded)
                    detail.extend(processes)
    write_csv(run/'LLD_LINKAGE_COHORT_RAW.csv',summaries)
    write_csv(run/'cohort-processes.csv',detail)
    metric_names=[name for name in summaries[0] if name.startswith('cohort_')]+['wall_ms']
    write_csv(run/'LLD_LINKAGE_COHORT_SUMMARY.csv',stats(summaries,('phase','job','variant'),metric_names,rng))
    for record in inputs:
        assert sha(record['guest_path'])==record['sha256']
    print(f'{len(single)} single benchmark records; {len(summaries)} cohort records; {len(detail)} process readings')


if __name__=='__main__':
    main()
