#!/usr/bin/env python3
"""Check whether -O0 disables .debug_str merging in this exact relocatable LLD."""
import json
import os
from pathlib import Path
import subprocess

from profile import ENV, PRIOR, ROOT, check_output, load, sha

run = ROOT/'work'/'flag-check'
run.mkdir()
plan = load(PRIOR/'evidence/replay/link-replay.json')['commands']['lld']['plain']
saved = load(PRIOR/'evidence/benchmark/default_threads-lld.json')
assert sha(plan['exec_path']) == saved['tool_sha256']
os.sched_setaffinity(0,{4,5,6,7})
rows=[]
for name,option in [('default',[]),('O0',['-O0'])]:
    out = run/'link-result.o'
    out.unlink(missing_ok=True)
    trace=run/(name+'.json')
    argv=plan['argv'].copy()
    argv[argv.index('-o')+1]=str(out)
    argv.extend(['--threads=1',f'--time-trace={trace}','--time-trace-granularity=0',*option])
    subprocess.run(argv,executable=plan['exec_path'],env=ENV,check=True)
    digest,size=check_output(out,plan['output']['sha256'])
    timings={event['name'][6:]:event['dur'] for event in json.loads(trace.read_text())['traceEvents']
             if event.get('ph')=='X' and event['name'].startswith('Total ')}
    rows.append({'optimization_flag':name,'output_sha256':digest,'bytes':size,
                 'split_sections_us':timings['Split sections'],'merge_finalize_input_us':timings['Merge/finalize input sections']})
(run/'result.json').write_text(json.dumps(rows,indent=2)+'\n')
print(json.dumps(rows))
