#!/usr/bin/env python3
"""Replace one ELF archive member using the archived shared LLD link recipe."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import shlex
import shutil
import subprocess

ROOT = Path(__file__).resolve().parents[1]
PRIOR = ROOT.parent/'lightweight-linkage'
BUILD = PRIOR/'work/build'
SOURCE = PRIOR/'work/source'
SDK = PRIOR/'work/llvm-sdk/usr/lib'
TOOLS = SDK/'llvm-22/bin'
ENV = os.environ | {'LC_ALL':'C','LD_LIBRARY_PATH':f'{SDK}/x86_64-linux-gnu:{SDK}/llvm-22/lib'}
EVIDENCE = ROOT/'public-evidence'


def sha(path):
    with Path(path).open('rb') as stream:
        return hashlib.file_digest(stream, 'sha256').hexdigest()


def build(mode, patch):
    scratch = ROOT/'work/variants'/mode
    scratch.mkdir(parents=True)
    compilation = json.loads((PRIOR/'evidence/build/shared.compile_commands.json').read_text())
    if patch:
        for name in ('InputSection.cpp','SyntheticSections.cpp'):
            dst = scratch/'lld/ELF'/name
            dst.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(SOURCE/'lld/ELF'/name, dst)
        subprocess.run(['git','apply','--check',patch], cwd=scratch,check=True)
        subprocess.run(['git','apply',patch], cwd=scratch,check=True)
    originals = BUILD/'lib/liblldELF.a'
    archive = scratch/'liblldELF.a'
    shutil.copyfile(originals, archive)
    members = []
    for name in ('InputSection.cpp','SyntheticSections.cpp'):
        base = SOURCE/'lld/ELF'/name
        override = scratch/'lld/ELF'/name
        if not override.exists() or sha(override)==sha(base):
            continue
        record, = [row for row in compilation if Path(row['file'])==base]
        definition = shlex.split(record['command'])
        output = scratch/f'{name}.o'
        definition[definition.index('-o')+1] = str(output)
        definition[definition.index('-c')+1] = str(override)
        subprocess.run(definition,env=ENV,cwd=BUILD,check=True)
        subprocess.run([TOOLS/'llvm-ar','rD',archive,output],env=ENV,check=True)
        members.append({'member':output.name,'original_source_sha256':sha(base),
                        'modified_source_sha256':sha(override),'object_sha256':sha(output)})
    link_command = (PRIOR/'evidence/build/shared.link-cmd.out').read_text().split(' && ')[1]
    link = shlex.split(link_command)
    link[link.index('lib/liblldELF.a')] = str(archive)
    unstripped = scratch/'lld.unstripped'
    link[link.index('-o')+1] = str(unstripped)
    subprocess.run(link,env=ENV,cwd=BUILD,check=True)
    executable = scratch/'ld.lld'
    subprocess.run(['objcopy','--strip-unneeded',unstripped,executable],check=True)
    version = subprocess.check_output([executable,'--version'],env=ENV,text=True).strip()
    dependencies = subprocess.check_output(['readelf','-dW',executable],text=True)
    assert 'LLD 22.1.8' in version and '[libLLVM.so.22.1]' in dependencies
    receipt = {'variant':mode,'version':version,'input_lib_lld_elf_sha256':sha(originals),
               'archive_sha256':sha(archive),'replacement_members':members,
               'linker_sha256':sha(executable),'bytes':executable.stat().st_size,
               'libLLVM_sha256':sha(SDK/'x86_64-linux-gnu/libLLVM.so.22.1'),
               'compile_flags':'archived shared build Release -O3 -DNDEBUG C++17 no LTO',
               'archived_shared_linker_match':sha(executable)==sha(PRIOR/'work/variants/shared/ld.lld'),
               'patch_sha256':sha(patch) if patch else None}
    if mode=='baseline':
        assert not members and receipt['archived_shared_linker_match']
    if mode=='candidate':
        assert [row['member'] for row in members]==['InputSection.cpp.o']
    assert sha(originals)==receipt['input_lib_lld_elf_sha256']
    (EVIDENCE/f'build-{mode}.json').write_text(json.dumps(receipt,indent=2)+'\n')
    print(mode, receipt['linker_sha256'], len(members))


if __name__=='__main__':
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument('mode', choices=('baseline','profile','candidate'))
    cli.add_argument('--patch', type=Path)
    args = cli.parse_args()
    assert bool(args.patch)==(args.mode!='baseline')
    build(args.mode,args.patch.resolve() if args.patch else None)
