#!/usr/bin/env python3
"""Capture compatibility-neutral build configuration, dependency counts and staged file sizes."""
import argparse
from collections import Counter
import csv
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import statistics
import subprocess

ROOT=Path(__file__).resolve().parents[1]
WORK=ROOT/'work'
SDK=WORK/'llvm-sdk/usr'
SDK_NATIVE=SDK/'lib/x86_64-linux-gnu'
SDK_LLVM=SDK/'lib/llvm-22'
LLVM=SDK_NATIVE/'libLLVM.so.22.1'
BASE_RPMS='https://download.tizen.org/snapshots/TIZEN/Tizen/Tizen-Base-Toolchain/tizen-base-toolchain_20261030.120529/repos/standard/packages/'
LOADER='/lib64/ld-linux-x86-64.so.2'
RUNTIME={'llvm-22','llvm-22-linker-tools','libllvm22','clang-22','libclang-cpp22','libclang1-22','libclang-common-22-dev','lld-22'}
ENV=os.environ|{'LD_LIBRARY_PATH':str(SDK_NATIVE)+':'+str(SDK_LLVM/'lib'),'LC_ALL':'C'}


def sha(path):
    with path.open('rb') as stream:
        return hashlib.file_digest(stream,'sha256').hexdigest()


def text(cmd, env=ENV):
    return subprocess.check_output([str(x) for x in cmd],env=env,text=True)


def relocations(artifact):
    dump=text(['readelf','-rW','--use-dynamic',artifact])
    counts=Counter(re.findall(r'\bR_X86_64_[A-Z0-9_]+\b',dump))
    relr=sum(map(int,re.findall(r'^\s*(\d+) offsets?\b',dump,re.M)))
    return {'dynamic_records':sum(counts.values())+relr,'relr_decoded_offsets':relr,'by_type':dict(sorted(counts.items()))}


def dyn_info(exe):
    dyn=text(['readelf','-dW',exe]); needed=re.findall(r'Shared library: \[([^\]]+)\]',dyn)
    dependencies=[]
    for line in text([LOADER,'--list',exe]).splitlines():
        if 'not found' in line: raise ValueError(line)
        match=re.search(r'(\/\S+)\s+\(0x',line)
        if match:
            dependencies.append(Path(match[1]).resolve())
    return needed,sorted(set(dependencies),key=lambda p:p.name)


def loader_stats(exe):
    samples=[]
    for _ in range(12):
        p=subprocess.run([exe,'--version'],env=ENV|{'LD_DEBUG':'statistics'},capture_output=True,text=True,check=True)
        names={'startup_cycles':'total startup time in dynamic loader','symbolic_relocations':'number of relocations',
               'relative_relocations':'number of relative relocations','object_load_cycles':'time needed to load objects',
               'relocation_cycles':'time needed for relocation'}
        sample={key:int(re.search(r':\s*'+label+r':\s*(\d+)',p.stderr)[1]) for key,label in names.items()}
        samples.append(sample)
    return samples


def tree_size(root):
    files=[p for p in root.rglob('*') if p.is_file() and not p.is_symlink()]
    sizes={(p.stat().st_dev,p.stat().st_ino):p.stat().st_size for p in files}
    return {'regular_entries':len(files),'unique_regular_files':len(sizes),'installed_regular_file_bytes':sum(sizes.values()),
            'symlink_entries':sum(p.is_symlink() for p in root.rglob('*'))}


def verify_staging(run, selected):
    receipt={}
    for mode in selected:
        path=WORK/f'variants/{mode}/ld.lld'
        original=text([path,'--version']).strip()
        destination=run/f'runtime-{mode}/usr/lib/llvm-22/bin/ld.lld'
        assert sha(path)==sha(destination)
        root=run/f'runtime-{mode}/usr/lib'
        paths=[root/'x86_64-linux-gnu', root/'llvm-22/lib', SDK_NATIVE]
        staged=text([destination,'--version'],env=ENV|{'LD_LIBRARY_PATH':':'.join(map(str,paths))}).strip()
        assert original==staged
        receipt[mode]={'elf_alias':'ld.lld','sha256':sha(destination),'version':staged}
    (run/'staged-layout-verification.json').write_text(json.dumps(receipt,indent=2)+'\n')


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('output',type=Path)
    parser.add_argument('--include-small-dso',action='store_true')
    args=parser.parse_args()
    run=args.output.resolve();run.mkdir()
    selected=['shared','component']+(['small-dso'] if args.include_small_dso else [])
    dep_receipt=[]
    emitted=[]
    hints={}
    for mode in selected+['clang-constant']:
        target=SDK_LLVM/'bin/clang' if mode=='clang-constant' else WORK/f'variants/{mode}/ld.lld'
        direct,dependencies=dyn_info(target)
        artifacts=[target.resolve(),*dependencies]
        for path in set(artifacts):
            if path==LLVM.resolve(): owner='same-sdk libLLVM'
            elif path==target.resolve(): owner='executable'
            elif path.is_relative_to(SDK): owner='same-sdk dependency'
            elif path.is_relative_to(WORK): owner='prototype DSO'
            else: owner='host library'
            rel=relocations(path)
            dep_receipt.append({'variant':mode,'artifact':path.name,'role':owner,'bytes':path.stat().st_size,**rel})
        snapshot={'executable_sha256':sha(target),'stripped_executable_bytes':target.stat().st_size,
                 'needed':direct,'loader_dependency_basenames':[path.name for path in dependencies],
                 'uses_same_libllvm_as_clang':LLVM.resolve() in dependencies,'executable_dynamic_relocations':relocations(target),
                 'resident_stack_abi':'Linux x86-64 GNU ELF'}
        if mode!='clang-constant':
            sampler=loader_stats(target)
            snapshot['loader_statistics_median']={key:statistics.median(row[key] for row in sampler) for key in sampler[0]}
            emitted.extend({'variant':mode,'sample':i+1,**row} for i,row in enumerate(sampler))
        hints[mode]=snapshot
    for name, data in [('dynamic-closure.json',dep_receipt),('dynamic-linkage.json',hints)]:
        (run/name).write_text(json.dumps(data,indent=2,sort_keys=True)+'\n')
    with (run/'loader-statistics.csv').open('w',newline='') as file:
        writer=csv.DictWriter(file,fieldnames=list(emitted[0]),lineterminator='\n'); writer.writeheader();writer.writerows(emitted)
    stage=run/'runtime-common';stage.mkdir()
    receipt=[]
    for entry in (WORK/'packages/apt-index.tsv').read_text().splitlines():
        name,version,relative,expected=entry.split('\t')
        artifact=WORK/'packages'/Path(relative).name
        assert sha(artifact)==expected
        receipt.append({'package':name,'version':version,'download_path':relative,'sha256':expected,'in_runtime_tree':name in RUNTIME})
        if name in RUNTIME:
            subprocess.run(['dpkg-deb','-x',artifact,stage],check=True)
    original=stage/'usr/lib/llvm-22/bin/lld'
    assert original.is_file() and not original.is_symlink()
    sizes={}
    for mode in selected:
        target=run/('runtime-'+mode)
        shutil.copytree(stage,target,symlinks=True,copy_function=os.link)
        lld=target/'usr/lib/llvm-22/bin/lld';lld.unlink()
        shutil.copy2(WORK/f'variants/{mode}/ld.lld',lld)
        if mode=='small-dso':
            dso=next((WORK/'variants/small-dso').glob('libLLVMForLLD.so.*'))
            shutil.copy2(dso,target/'usr/lib/llvm-22/lib'/dso.name)
        sizes[mode]=tree_size(target)
    (run/'toolchain-sizes.json').write_text(json.dumps({'scope':'Common LLVM/Clang runtime packages including common resource tree and LLD; no SDK archives or OS dependencies',
                                                      'runtime_package_names':sorted(RUNTIME),'staged_measurements':sizes},indent=2)+'\n')

    boundary=ROOT/'evidence/build'
    cc=boundary/'shared.compile_commands.json'
    objects=boundary/'shared.objects.sha256'
    assert objects.read_bytes()==(boundary/'component.objects.sha256').read_bytes()
    sdk_deps=[]
    for pkg in sorted((WORK/'deps').glob('*.deb')):
        fields={k:text(['dpkg-deb','-f',pkg,k]).strip() for k in ('Package','Version','Architecture')}
        sdk_deps.append({'package':fields['Package'],'version':fields['Version'],'arch':fields['Architecture'],'sha256':sha(pkg)})
    config={'source_tag':'llvmorg-22.1.8','source_archive_sha256':'922f1817a0df7b1489272d18134ee0087a8b068828f87ac63b9861b1a9965888',
       'source_tag_commit_prefix':'ca7933e47d3a','source_archive_url':'https://github.com/llvm/llvm-project/releases/tag/llvmorg-22.1.8',
       'published_tizen_exact_build':'UNAVAILABLE_REPOSITORY_404','apt_llvm_origin':'https://apt.llvm.org/noble/',
       'apt_toolchain_packages':receipt,'ubuntu_support_packages':sdk_deps,
       'cmake_version':text([SDK/'bin/cmake','--version']).splitlines()[0],
       'ninja_version':text([SDK/'bin/ninja','--version']).strip(),
       'llvm_sdk_build_mode':text([SDK_LLVM/'bin/llvm-config','--build-mode']).strip(),
       'llvm_sdk_targets':text([SDK_LLVM/'bin/llvm-config','--targets-built']).split(),
       'llvm_sdk_assertions':text([SDK_LLVM/'bin/llvm-config','--assertion-mode']).strip(),
       'lld_self_build_settings':{'build_type':'Release','common_compiler':'Clang 22.1.8 SDK','compiler_sha256':sha(SDK_LLVM/'bin/clang'),
          'common_release_flags':'-O3 -DNDEBUG','build_type_lto':'off for LLD translation units','pgo':'off for LLD translation units',
          'BUILD_SHARED_LIBS':False,'common_driver_compile_macro':'LLVM_BUILD_STATIC','stripping':'objcopy --strip-unneeded',
          'same_object_manifest_sha256':sha(objects),'hashed_objects_and_backends':len(objects.read_text().splitlines()),
          'compile_units':len(json.loads(cc.read_text())),
          'component_relink':json.loads((boundary/'component.relink.json').read_text())},
       'varied_setting':'LLVM_LINK_LLVM_DYLIB in lld subtree only; for measurement execute generated component link on identical objects',
       'exact_tizen_baseline_url':BASE_RPMS,'sysroot_independent_replay':'Phase 12 frozen output and SDK objects pinned',
       'old_target_set':['X86','ARM','AArch64','BPF']}
    (run/'LLD_LINKAGE_BUILD_CONFIG.json').write_text(json.dumps(config,indent=2)+'\n')
    verify_staging(run,selected)
    print('Recorded matched objects, installed sizes, dynamic dependencies and loader statistics')


if __name__=='__main__':
    main()
