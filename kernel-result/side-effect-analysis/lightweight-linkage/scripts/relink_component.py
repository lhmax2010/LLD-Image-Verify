#!/usr/bin/env python3
"""Run the CMake-generated component link against the already built shared-arm objects."""
from pathlib import Path
from difflib import SequenceMatcher
import json
import shlex
import subprocess
import sys

root=Path(__file__).resolve().parents[1]
logs=root/'evidence/build'
build=root/'work/build'
sdk_include=root/'work/llvm-sdk/usr/include'
allowed_includes={str(sdk_include),str(sdk_include/'libxml2')}
shared,component=[json.loads((logs/f'{mode}.compile_commands.json').read_text()) for mode in ('shared','component')]
assert len(shared)==len(component)
variants_with_extra_include=0
for before,after in zip(shared,component):
    assert all(before[key]==after[key] for key in before if key!='command')
    a,b=(shlex.split(item['command']) for item in (before,after))
    if a!=b:
        for operation, _, _, start, stop in SequenceMatcher(a=a,b=b,autojunk=False).get_opcodes():
            if operation=='equal':
                continue
            added=b[start:stop]
            assert operation=='insert' and len(added)%2==0
            assert all(flag=='-isystem' and path in allowed_includes for flag,path in zip(added[::2],added[1::2]))
        variants_with_extra_include+=1
ninja=sys.argv[1]
result=subprocess.check_output([ninja,'-C',str(build),'-t','commands','lld'],text=True).splitlines()[-1]
(logs/'component.link-cmd.out').write_text(result+'\n')
argv=shlex.split(result)
assert argv[:2]==[':','&&']
argv=argv[2:argv.index('&&',2)]
assert argv[argv.index('-o')+1]=='bin/lld'
inputs=[x for x in argv if x.endswith(('.o','.a'))]
assert any(Path(x).name.startswith('libLLVM') for x in inputs) and all((build/x).is_file() for x in inputs)
print(f'Reusing the shared variant objects for {len(shared)} translation units; {variants_with_extra_include} generated commands add a transitive include. Only the component link is executed.',flush=True)
subprocess.run(argv,cwd=build,check=True)
(logs/'component.relink.json').write_text(json.dumps({'compile_units_reused':len(shared),
    'transitive_include_difference_count':variants_with_extra_include,'component_link_inputs':len(inputs),'recompiled_objects':0},indent=2)+'\n')
