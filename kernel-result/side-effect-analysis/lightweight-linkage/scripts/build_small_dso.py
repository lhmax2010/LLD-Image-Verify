#!/usr/bin/env python3
"""Prototype an isolated LLD LLVM DSO using the measured component closure."""
from pathlib import Path
import json
import os
import re
import shlex
import subprocess

ROOT=Path(__file__).resolve().parents[1]
WORK=ROOT/'work'
BUILD=WORK/'build'
SDK=WORK/'llvm-sdk/usr/lib'
TOOL=SDK/'llvm-22/bin'
LIB='libLLVMForLLD.so.22.1'
OUT=WORK/'variants/small-dso'
ENV=os.environ|{'LD_LIBRARY_PATH':str(SDK/'x86_64-linux-gnu')+':'+str(SDK/'llvm-22/lib'),'LC_ALL':'C'}


def runnable(variant):
    cmd=shlex.split((ROOT/f'evidence/build/{variant}.link-cmd.out').read_text())
    assert cmd[:2]==[':','&&']
    assert cmd[cmd.index('-o')+1]=='bin/lld'
    return cmd[2:cmd.index('&&',2)]


def symbols(paths):
    output=subprocess.check_output([str(TOOL/'llvm-nm'),'--format=posix','--extern-only',*paths],cwd=BUILD,env=ENV,text=True)
    defs,undefined=set(),set()
    for line in output.splitlines():
        fields=line.split()
        if len(fields)>=2 and len(fields[1])==1:
            if fields[1]=='U': undefined.add(fields[0])
            elif fields[1] not in ('w','v','?'): defs.add(fields[0])
    return defs,undefined


def main():
    shared=runnable('shared')
    static=runnable('component')
    OUT.mkdir(exist_ok=False)
    archives=list(dict.fromkeys(arg for arg in static if re.fullmatch(r'lib(LLVM|Polly).*\.a',Path(arg).name)))
    assert len(archives)>10
    front=list(dict.fromkeys(arg for arg in shared if arg.endswith('.o') or re.fullmatch(r'liblld\w+\.a',Path(arg).name)))
    front_def,front_undef=symbols(front)
    llvm_def,_=symbols(archives)
    required=sorted((front_undef-front_def)&llvm_def)
    assert len(required)>200
    flags=OUT/'rooted-exports.rsp'
    version=OUT/'exports.map'
    flags.write_text(''.join(f'--undefined={symbol}\n' for symbol in required))
    version.write_text('{\n global:\n'+''.join(f'  {symbol};\n' for symbol in required)+' local: *;\n};\n')
    deps=list(dict.fromkeys(arg for arg in static if arg.startswith('-l') or re.search(r'\.so(?:\.[\d.]+)?$',arg)))
    assert not any(Path(arg).name.startswith('libLLVM.so') for arg in deps)
    out=OUT/LIB
    dso=[str(TOOL/'clang++'),'--ld-path='+str(TOOL/'ld.lld'),'-shared','-Wl,--no-undefined,--gc-sections,-Bsymbolic-functions',
         '-Wl,-soname,'+LIB,'-Wl,--version-script='+str(version),'-Wl,@'+str(flags),'-o',str(out),
         '-Wl,--start-group',*archives,'-Wl,--end-group',*deps]
    subprocess.run(dso,cwd=BUILD,env=ENV,check=True)
    driver=[]
    changes=0
    for pos,arg in enumerate(shared):
        if pos and shared[pos-1]=='-o':
            driver.append(str(OUT/'lld.unstripped'))
        elif re.fullmatch(r'libLLVM\.so(?:\.[\d.]+)?',Path(arg).name):
            driver.append(str(out))
            changes+=1
        else:
            driver.append(arg)
    assert changes==1
    driver.append('-Wl,-rpath,$ORIGIN:$ORIGIN/../lib')
    subprocess.run(driver,cwd=BUILD,env=ENV,check=True)
    subprocess.run(['objcopy','--strip-unneeded',str(OUT/'lld.unstripped'),str(OUT/'ld.lld')],check=True)
    subprocess.run(['objcopy','--strip-unneeded',str(out)],check=True)
    dynamic=subprocess.check_output(['readelf','-dW',str(OUT/'ld.lld')],text=True)
    assert LIB in dynamic and 'libLLVM.so.22.1' not in dynamic
    subprocess.run([str(OUT/'ld.lld'),'--version'],env=ENV,check=True)
    (ROOT/'evidence/build/small-dso.dynamic.out').write_text(dynamic)
    (ROOT/'evidence/build/small-dso.closure.json').write_text(json.dumps({'llvm_archives':len(archives),
      'rooted_exports':len(required),'lib_name':LIB,'dso_bytes':out.stat().st_size},indent=2)+'\n')
    print(f'{len(archives)} component archives, {len(required)} rooted symbols; {out.stat().st_size} bytes')


if __name__=='__main__':
    main()
