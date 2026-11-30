#!/usr/bin/env python3
"""Aggregate stopped-cohort smaps by executable and dependency family."""
import argparse
import csv
from collections import defaultdict
from pathlib import Path
import re
import statistics

HEADER=re.compile(r'^([\da-f]+)-([\da-f]+) [rwxps-]{4} \S+ \S+ +\d+ *(.*)$')
METRIC=re.compile(r'^(Rss|Pss|Private_Dirty):\s+(\d+) kB$')
CATEGORIES=('LLD executable','Clang executable','common libLLVM','LLD-only LLVM DSO','other DSO','input/output file','anonymous and special','other file')
METRICS=('Rss','Pss','Private_Dirty')


def category(name):
    base=Path(name.removesuffix(' (deleted)')).name
    if base=='ld.lld': return 'LLD executable'
    if base in ('clang','clang-22'): return 'Clang executable'
    if base=='libLLVM.so.22.1': return 'common libLLVM'
    if base.startswith('libLLVMForLLD.so'): return 'LLD-only LLVM DSO'
    if '.so' in base: return 'other DSO'
    if base.endswith(('.o','.mod','.rsp')): return 'input/output file'
    return 'anonymous and special' if not name or name.startswith('[') else 'other file'


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('run',type=Path)
    p.add_argument('out',type=Path)
    a=p.parse_args()
    totals=defaultdict(lambda:defaultdict(int))
    with (a.run/'cohort-processes.csv').open(newline='') as stream:
        for row in csv.DictReader(stream):
            if not row['phase'].startswith('held'):
                continue
            prefix='-'.join((row['phase'],f'{int(row["block"]):02}',row['job'],row['variant']))
            path=a.run/prefix/(row['slot']+'.smaps')
            process=defaultdict(int)
            current=None
            for line in path.read_text().splitlines():
                if h:=HEADER.match(line):
                    current=category(h[3])
                elif current and (m:=METRIC.match(line)):
                    process[(current,m[1])]+=int(m[2])
            # Rollup PSS rounds a different way, so only check exact map RSS coverage.
            assert sum(value for (key,kind),value in process.items() if kind=='Rss')==int(row['Rss_kib'])
            group=tuple(row[key] for key in ('phase','job','variant','role','block'))
            for key,value in process.items():
                totals[group][key]+=value
    stats=defaultdict(list)
    for group,record in totals.items():
        for key in CATEGORIES:
            for metric in METRICS:
                stats[(*group[:-1],key,metric)].append(record[key,metric])
    names=('phase','job','variant','role','mapping','metric')
    with a.out.open('w',newline='') as stream:
        w=csv.DictWriter(stream,fieldnames=[*names,'n','median_kib','min_kib','max_kib'],lineterminator='\n')
        w.writeheader()
        for key,values in sorted(stats.items()):
            w.writerow(dict(zip(names,key))|{'n':len(values),'median_kib':statistics.median(values),
                      'min_kib':min(values),'max_kib':max(values)})


if __name__=='__main__':
    main()
