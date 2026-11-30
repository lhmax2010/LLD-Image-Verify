#!/usr/bin/env python3
"""Reduce phase markers, link counters, and per-VMA RSS without publishing raw addresses."""
import argparse
import csv
from collections import defaultdict
import json
from pathlib import Path
import re
import statistics

PRIOR = Path(__file__).resolve().parents[2] / 'phase12_controlled_benchmark'
PHASE13 = PRIOR.parent / 'phase13_final_acceptance'
FIELDS = ('Size', 'Rss', 'Pss', 'Private_Dirty', 'Anonymous')
VMA = re.compile(r'^([0-9a-f]+)-([0-9a-f]+) [rwxps-]{4} [^ ]+ [^ ]+ +[0-9]+ *(.*)$')
COUNTER = re.compile(r'^(Size|Rss|Pss|Private_Dirty|Anonymous):\s+(\d+) kB$')


def rows(path):
    with path.open(newline='') as stream:
        return list(csv.DictReader(stream))


def write(path, data):
    with path.open('w', newline='') as stream:
        writer = csv.DictWriter(stream, fieldnames=list(data[0]), lineterminator='\n')
        writer.writeheader()
        writer.writerows(data)


def aggregate(items, group_keys, metric, minimum='min', maximum='max'):
    groups = defaultdict(list)
    for item in items:
        groups[tuple(item[key] for key in group_keys)].append(item[metric])
    return [{**dict(zip(group_keys, key)), 'metric': metric, 'n': len(values), 'median': statistics.median(values),
             minimum: min(values), maximum: max(values)} for key, values in sorted(groups.items())]


def category(name, start, end, thread_sp):
    name = name.removesuffix(' (deleted)')
    base = Path(name).name
    if base.startswith('libLLVM.so'):
        return 'libLLVM'
    if name == '[heap]':
        return 'brk_heap'
    if name == '[stack]':
        return 'main_stack'
    if (not name or name.startswith('[anon:')) and any(start <= addr < end for addr in thread_sp):
        return 'observed_worker_stack'
    if not name or name.startswith('[anon:'):
        return 'other_anonymous'
    if name.startswith('['):
        return 'kernel_special'
    if 'link-result.o' in base:
        return 'output_file'
    if base.endswith(('.o', '.rsp', '.mod')):
        return 'input_file'
    if base in ('ld','ld.lld','lld'):
        return 'linker_executable'
    if '.so' in base:
        return 'other_runtime_DSO'
    return 'other_file'


def mappings(path, thread_sp):
    result = defaultdict(lambda: defaultdict(int))
    section = None
    for line in path.read_text().splitlines():
        match = VMA.match(line)
        if match:
            lo, hi, name = match.groups()
            section = category(name, int(lo, 16), int(hi, 16), thread_sp)
        elif section and (counter := COUNTER.match(line)):
            result[section][counter[1]] += int(counter[2])
    assert result and any(result[area]['Rss'] > 0 for area in result), path
    for metric in FIELDS:
        result['TOTAL'][metric] = sum(value.get(metric, 0) for area, value in result.items() if area != 'TOTAL')
    return result


def memory_runs(directories):
    output = []
    for directory in directories:
        for run in sorted(directory.glob('*.mem.*')):
            mode, sample = run.name.split('.mem.')
            receipt = (run/'probe.out').read_text()
            sp = {int(val,16) for val in re.findall(r'^thread_sp \d+ ([0-9a-f]+)$',receipt, re.M)}
            high_water = int(re.search(r'^peak_kib (\d+)$',receipt, re.M)[1])
            observed = [(p, mappings(p,sp)) for p in sorted(run.glob('*.smaps'))]
            picked = {p.name.split('-',1)[1].split('.')[0]: (p,m) for p,m in observed if '-sample.' not in p.name}
            picked['max_sampled_rss'] = max(observed,key=lambda item:item[1]['TOTAL']['Rss'])
            assert len(picked)==4
            categories = set().union(*(m for _,m in picked.values()))
            for stage,(p,data) in picked.items():
                current = p.with_suffix('.status').read_text()
                vm_report = int(re.search(r'^VmHWM:\s+(\d+) kB',current,re.M)[1])
                for scope in sorted(categories):
                    output.append({'mode':mode,'sample':int(sample),'stage':stage,'category':scope,
                        **{f'{metric}_KiB':data.get(scope,{}).get(metric,0) for metric in FIELDS},
                        'traced_wait4_peak_KiB':high_water,'status_VmHWM_KiB':vm_report,'worker_sp_observed':len(sp),
                        'snapshot_file_role':p.name.split('-',1)[1].split('.')[0]})
    keys = sorted({(r['mode'],r['stage'],r['category']) for r in output})
    for mode,stage,scope in keys:
        active = [r for r in output if (r['mode'],r['stage'])==(mode,stage)]
        have = {r['sample'] for r in active if r['category']==scope}
        for group in [r for r in active if r['category']=='TOTAL' and r['sample'] not in have]:
            output.append({**group,'category':scope,**{f'{metric}_KiB':0 for metric in FIELDS}})
    return sorted(output,key=lambda r: (r['mode'],r['stage'],r['category'],r['sample']))


def time_runs(direct):
    values = []
    for file in sorted(direct.glob('*.rtld.*.err')):
        mode,sample = file.name.split('.rtld.')
        keys={'loader_startup':'total startup time in dynamic loader',
              'loader_relocations':'time needed for relocation', 'loader_object_load':'time needed to load objects',
              'loader_relative_relocations':'number of relative relocations','loader_relocation_count':'number of relocations'}
        for scope,label in keys.items():
            val = re.search(rf':\s*{label}:\s*(\d+)',file.read_text())
            assert val, (scope,file)
            values.append({'method':'glibc_LD_DEBUG','mode':mode,'sample':sample.split('.')[0],
                           'scope':scope,'unit':'count' if 'count' in scope or 'relative' in scope else 'loader_cycles',
                           'value':int(val[1]),'call_count':''})
    for file in sorted(direct.glob('*.time.*.json')):
        mode,sample=file.name.split('.time.')
        for event in json.loads(file.read_text())['traceEvents']:
            if event.get('ph')=='X' and event['name'].startswith('Total '):
                values.append({'method':'lld_time_trace_total','mode':mode,'sample':sample.split('.')[0],
                               'scope':event['name'][6:],'unit':'us','value':event['dur'],
                               'call_count':event['args']['count']})
    for file in sorted(direct.glob('bfd.scope.*.err')):
        hits=re.findall(r'^BFD_SCOPE (\S+) (\d+) (\d+)$',file.read_text(),re.M)
        assert len(hits)==4
        for scope,calls,ns in hits:
            values.append({'method':'bfd_dynamic_function_scope','mode':'bfd-full','sample':file.name.split('.')[2],
                           'scope':scope,'unit':'us','value':int(ns)/1000,'call_count':int(calls)})
    return values


def analyses(direct, loader, allocation, result):
    result.mkdir(exist_ok=True)
    copies = ('targeted-comparisons.csv','targeted-summary.csv')
    for name in copies:
        (result/name).write_bytes((direct/name).read_bytes())
    for name in ('loader-contrast.csv','loader-contrast-summary.csv'):
        (result/name).write_bytes((loader/name).read_bytes())
    memory = memory_runs((direct,loader))
    write(result/'memory-snapshots-aggregated.csv',memory)
    timing = time_runs(direct)
    write(result/'timing-probes.csv',timing)
    memory_result=[]
    for metric in FIELDS:
        memory_result.extend(aggregate(memory,('mode','stage','category'),f'{metric}_KiB'))
    memory_result.extend(aggregate([row for row in memory if row['category']=='TOTAL' and row['stage']=='max_sampled_rss'],
                                   ('mode','stage','category'),'traced_wait4_peak_KiB'))
    for source, stage in ((direct/'targeted-comparisons.csv','blocked_diagnostic_wait4'),
                          (loader/'loader-contrast.csv','injected_dependency_wait4')):
        records = [{'mode':r['mode'],'stage':stage,'category':'TOTAL','peak_RSS_KiB':int(r['peak_rss_kib'])}
                   for r in rows(source)]
        memory_result.extend(aggregate(records,('mode','stage','category'),'peak_RSS_KiB'))
    requests = allocation/'allocation-requests.csv'
    (result/requests.name).write_bytes(requests.read_bytes())
    by_caller = defaultdict(int)
    for r in rows(requests):
        by_caller[(r['mode'],r['sample'],r['immediate_caller'])] += int(r['cumulative_requested_bytes'])
    records = [{'mode':mode,'stage':'allocation_request_probe','category':caller,'cumulative_requested_bytes':value}
               for (mode,_,caller),value in by_caller.items()]
    memory_result.extend(aggregate(records,('mode','stage','category'),'cumulative_requested_bytes'))
    for source,key,groups,metric in (
        (PRIOR/'LINKER_BENCHMARK_SUMMARY.csv','profile',{'default_threads'},'peak_rss_kib'),
        (PHASE13/'evidence/threads/summary.csv','mode',{'bfd','lld-default','lld-1'},'peak_rss_kib'),
    ):
        for item in rows(source):
            if item[key] in groups and item['metric']==metric:
                memory_result.append({'mode':item.get('linker',item[key]),'stage':'phase12_archived' if key=='profile' else 'phase13_archived',
                         'category':'TOTAL','metric':'historic_wait4_peak_KiB','n':item['samples'] if key=='profile' else item['n'],
                         'median':item['median'],'min':item['min'],'max':item['max']})
    write(result.parent/'LLD_MEMORY_BREAKDOWN.csv',memory_result)
    timing_summary = aggregate(timing,('method','mode','scope','unit'),'value')
    for source,key,groups in ((PRIOR/'LINKER_BENCHMARK_SUMMARY.csv','profile',{'default_threads'}),
                              (PHASE13/'evidence/threads/summary.csv','mode',{'bfd','lld-default','lld-1'})):
        for item in rows(source):
            if item[key] in groups and item['metric'] in ('wall_ms','user_ms','system_ms'):
                timing_summary.append({'method':'phase12_archived' if key=='profile' else 'phase13_archived',
                         'mode':item.get('linker',item[key]),'scope':item['metric'],'unit':'ms','metric':'value',
                         'n':item['samples'] if key=='profile' else item['n'],'median':item['median'],
                         'min':item['min'],'max':item['max']})
    for source,key in ((direct/'targeted-comparisons.csv','phase_new_blocked_diagnostic'),
                      (loader/'loader-contrast.csv','libLLVM_injection_blocked_diagnostic')):
        data = rows(source)
        for metric in ('wall_ms','user_ms','system_ms'):
            records=[{'method':key,'mode':row['mode'],'scope':metric,'unit':'ms','value':float(row[metric])} for row in data]
            timing_summary.extend(aggregate(records,('method','mode','scope','unit'),'value'))
    for mode in ('bfd-full','lld-full'):
        for scope in ('exec_kernel_only','pure_target_relocation_write','complete_symbol_processing_exclusive'):
            timing_summary.append({'method':'unresolved_scope','mode':mode,'scope':scope,'unit':'ms','metric':'value',
                                   'n':0,'median':'','min':'','max':''})
    write(result.parent/'LLD_TIME_BREAKDOWN.csv',timing_summary)
    (result/'derived-inputs.json').write_bytes((direct/'derived-inputs.json').read_bytes())
    modules = set()
    for line in (loader/'loader-list.out').read_text().splitlines():
        if line.strip() in ('bfd','lld'):
            mode = line.strip()
            continue
        artifact = line.strip().split()[0]
        modules.add((mode,Path(artifact).name))
    write(result/'dynamic-dependencies.csv',[{'linker':mode,'module':module} for mode,module in sorted(modules)])


if __name__ == '__main__':
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('run',type=Path)
    p.add_argument('loader',type=Path)
    p.add_argument('allocation',type=Path)
    p.add_argument('evidence',type=Path)
    a=p.parse_args()
    analyses(a.run,a.loader,a.allocation,a.evidence)
