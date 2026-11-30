#!/usr/bin/env python3
"""Collect trace scopes, observed merge lookup counts and frozen string statistics."""
from collections import Counter, defaultdict
import os
import json
from pathlib import Path
import re
import statistics
import struct
import subprocess

from debug_common import ROOT, OUT, PUBLISHED, frozen_recipe, verify_inputs, link_command
from common import resolve_affinity, sha, write_csv, write_json


def sections(path):
    blob = path.read_bytes()
    assert blob[:7] == b'\x7fELF\x01\x01\x01'
    shoff, shsize, count, names = struct.unpack_from('<I10xHHH',blob,32)
    table = [struct.unpack_from('<10I',blob,shoff+i*shsize) for i in range(count)]
    name_base = table[names][4]
    return blob, {blob[name_base+name:blob.index(0,name_base+name)].decode():
                  (kind,flags,offset,size,link,info,align,entsize)
                  for name,kind,flags,_,offset,size,link,info,align,entsize in table[1:]}


def string_inventory(recipe, output):
    sources = Path(recipe[-1][1:]).read_text().split()
    all_strings = []
    raw = []
    for item in sources:
        path = Path(item)
        data, table = sections(path)
        _, flags, offset, size, *_, entsize = table['.debug_str']
        assert entsize==1 and flags&0x30==0x30 and not flags&0x800
        strings = data[offset:offset+size].split(b'\x00')
        assert strings.pop()==b''
        all_strings.extend(strings)
        raw.append({'input':path.name,'string_count':len(strings),'bytes':size,'unique_in_input':len(set(strings))})
    exact = Counter(all_strings)
    result, output_table = sections(output)
    _,_,offset,size,*_ = output_table['.debug_str']
    emitted = result[offset:offset+size].split(b'\x00')
    assert emitted.pop()==b'' and len(emitted)==len(exact) and set(emitted)==set(exact)
    input_bytes = sum(x['bytes'] for x in raw)
    return {'input_sections':len(raw), 'input_bytes':input_bytes, 'input_pieces':len(all_strings),
            'unique_pieces':len(exact),'empty_pieces':exact[b''],'removed_duplicate_pieces':len(all_strings)-len(exact),
            'output_debug_str_bytes':size,'dedup_storage_savings_bytes':input_bytes-size,
            'max_string_bytes_including_nul':max(map(len,all_strings))+1,
            'median_string_bytes_including_nul':statistics.median(map(lambda x:len(x)+1,all_strings)),
            'input_sections_detail':raw}


def main():
    run = ROOT/'work/profile'
    run.mkdir()
    recipe, inputs = frozen_recipe()
    result = run/'profiled.o'
    resolve_affinity('4,5,6,7')
    timings = []
    metrics = []
    scoped = defaultdict(list)
    for mode, flags in (('default',()),('serial',('--threads=1',))):
        for sample in range(1,8):
            trace = run/f'{mode}.{sample}.trace.json'
            argv = link_command(recipe,'profile',result,(*flags,'--time-trace='+str(trace),'--time-trace-granularity=0'))
            process = subprocess.run(argv,env=os.environ|{'LLD_IN_TEST':'1'},capture_output=True,text=True,check=True)
            (run/f'{mode}.{sample}.stderr').write_text(process.stderr)
            assert sha(result)==PUBLISHED
            stats = re.search(r'merge-lookup-counts debug_str=(\d+) debug_line_str=(\d+) other=(\d+)\n',
                                 process.stderr)
            assert stats, process.stderr
            metrics.append({'mode':mode,'sample':sample,**dict(zip(
                ('debug_str_lookups','debug_line_str_lookups','other_merge_lookups'),map(int,stats.groups())))})
            stages = Counter()
            worker = dict(re.findall(r'debug-str-worker (split|write)=(\d+)',process.stderr))
            assert worker.keys()=={'split','write'} and all(int(ns)>0 for ns in worker.values())
            stages['split (.debug_str, worker wall sum)'] = int(worker['split'])/1000
            stages['write (.debug_str, elapsed)'] = int(worker['write'])/1000
            for row in json.loads(trace.read_text())['traceEvents']:
                name = row.get('name','')
                detail = row.get('args',{}).get('detail','')
                if row.get('ph')!='X':
                    continue
                if name.startswith('Merge strings: ') and detail=='.debug_str':
                    stages[name+ ' (.debug_str)'] += row['dur']
                elif name in ('Split sections','Merge/finalize input sections','Write sections','Write output file','Link'):
                    stages[name] += row['dur']
            assert 'Merge strings: exact dedup/finalize (.debug_str)' in stages
            for stage,duration in sorted(stages.items()):
                scoped[mode,stage].append(duration)
                timings.append({'mode':mode,'sample':sample,'scope':stage,'duration_us':duration})
    verify_inputs(inputs)
    write_csv(OUT/'TRACE_SCOPES_RAW.csv',timings)
    write_csv(OUT/'TRACE_SCOPES_SUMMARY.csv',
              [{'mode':mode,'scope':stage,'n':len(vals),'median_us':statistics.median(vals),
                'min_us':min(vals),'max_us':max(vals)} for (mode,stage),vals in sorted(scoped.items())])
    write_csv(OUT/'MERGE_OFFSET_LOOKUP_COUNTS.csv',metrics)
    write_json(OUT/'frozen-debug-str-inventory.json',string_inventory(recipe,result))


if __name__=='__main__':
    main()
