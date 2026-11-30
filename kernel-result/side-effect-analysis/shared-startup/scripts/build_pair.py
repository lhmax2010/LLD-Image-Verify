#!/usr/bin/env python3
"""Build two whole-archive LLVM 22.1.8 DSOs differing only in RELR packing."""
import hashlib
import json
import os
from pathlib import Path
import shlex
import subprocess
import tarfile

ROOT=Path(__file__).resolve().parents[1]
PREVIOUS=ROOT.parent/'lightweight-linkage'
SDK=PREVIOUS/'work/llvm-sdk/usr/lib'
TOOL=SDK/'llvm-22/bin'
LIB=SDK/'llvm-22/lib'
NATIVE=SDK/'x86_64-linux-gnu'
SONAME='libLLVM.so.22.1'
ENV=os.environ|{'LD_LIBRARY_PATH':str(NATIVE)+':'+str(LIB),'LC_ALL':'C'}
SOURCE_SHA='922f1817a0df7b1489272d18134ee0087a8b068828f87ac63b9861b1a9965888'


def sha(path):
    with path.open('rb') as stream:
        return hashlib.file_digest(stream,'sha256').hexdigest()


def config(*args):
    return subprocess.check_output([TOOL/'llvm-config',*args],env=ENV,text=True).strip()


def main():
    work=ROOT/'work'
    source=work/'source'
    source.mkdir(exist_ok=True)
    archive=PREVIOUS/'work/packages/llvm-project-22.1.8.src.tar.xz'
    assert sha(archive)==SOURCE_SHA
    with tarfile.open(archive,'r:xz') as bundle:
        directory='llvm-project-22.1.8.src/llvm/tools/llvm-shlib/'
        file=source/'libllvm.cpp'
        file.write_bytes(bundle.extractfile(directory+'libllvm.cpp').read())
        script=source/'llvm.map'
        template=bundle.extractfile(directory+'simple_version_script.map.in').read().decode()
        assert '@LLVM_SHLIB_SYMBOL_VERSION@' in template
        script.write_text(template.replace('@LLVM_SHLIB_SYMBOL_VERSION@','LLVM_22.1'))
    assert config('--version')=='22.1.8'
    archives=list(dict.fromkeys(config('--link-static','--libnames','all').split()))
    archives.remove('libLLVMTableGen.a')
    components=[LIB/name for name in archives]
    assert all(f.suffix=='.a' and f.is_file() for f in components)
    exports=[{'archive':f.name,'bytes':f.stat().st_size,'sha256':sha(f)} for f in components]
    (ROOT/'public-evidence/component-inputs.json').write_text(json.dumps(exports,indent=2)+'\n')
    defines=shlex.split(config('--cxxflags'))
    obj=source/'libllvm.o'
    compiler=TOOL/'clang++'
    compile=[compiler,*defines,'-O3','-DNDEBUG','-fPIC','-c',file,'-o',obj]
    subprocess.run(compile,env=ENV,check=True)
    system=shlex.split(config('--link-static','--system-libs','all'))
    system=[str(NATIVE/Path(item).name) if item.startswith('/') and (NATIVE/Path(item).name).exists() else item for item in system]
    common=[compiler,'--ld-path='+str(TOOL/'ld.lld'),'-shared','-Wl,-Bsymbolic-functions,-z,nodelete,--build-id=sha1,--no-undefined,--strip-all',
            '-Wl,-soname,'+SONAME,'-Wl,--version-script='+str(script),'-L'+str(NATIVE),obj,
            '-Wl,--whole-archive',*components,'-Wl,--no-whole-archive',*system,'-lffi','-ledit']
    receipt=[]
    for mode in ('rela','relr'):
        destination=work/'dso'/mode
        destination.mkdir(parents=True,exist_ok=False)
        artifact=destination/SONAME
        extra=['-Wl,-z,pack-relative-relocs'] if mode=='relr' else []
        cmd=[*common,*extra,'-o',artifact]
        (ROOT/f'evidence/{mode}.build-argv.out').write_text(shlex.join(map(str,cmd))+'\n')
        subprocess.run(cmd,env=ENV,check=True)
        dyn=subprocess.check_output(['readelf','-dW',artifact],text=True)
        assert ('(RELR)' in dyn)==(mode=='relr') and f'[{SONAME}]' in dyn
        receipt.append({'mode':mode,'soname':SONAME,'bytes':artifact.stat().st_size,'sha256':sha(artifact),'added_option':extra})
    (ROOT/'public-evidence/build-config.json').write_text(json.dumps({'source_tag':'llvmorg-22.1.8','source_sha256':SOURCE_SHA,
      'llvm_sdk':'apt.llvm.org Noble 22.1.8 paired SDK from lightweight-linkage','llvm_config_build_mode':config('--build-mode'),
      'targets':config('--targets-built').split(),'same_component_archives':len(components), 'component_manifest_sha256':sha(ROOT/'public-evidence/component-inputs.json'),
      'driver_object_sha256':sha(obj),'ld_lld_sha256':sha(TOOL/'ld.lld'),'clang_sha256':sha(compiler),
      'common_flags':['-shared','-Bsymbolic-functions','-z nodelete','--build-id=sha1','--no-undefined','--strip-all','LLVM_22.1 version script','--whole-archive'],
      'config_compiler_flags':['-O3','-DNDEBUG','-fPIC'],'single_variable':'-z pack-relative-relocs','variants':receipt},indent=2)+'\n')
    print(f'Built {len(receipt)} shared libLLVM variants from {len(components)} identical archives')


if __name__=='__main__':
    main()
