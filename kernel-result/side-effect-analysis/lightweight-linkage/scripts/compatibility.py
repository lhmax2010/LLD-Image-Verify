#!/usr/bin/env python3
"""Exercise LLD with three ELF targets, executable/DSO output and both LTO modes."""
import argparse
from pathlib import Path
import re
import shutil
import subprocess

from common import PUBLISHED, ROOT, TOOLS, edit_recipe, frozen_recipe, modes, sha, write_csv, write_json

TARGETS = {
    'ARMv7l': ('armv7a-unknown-linux-gnueabi','armelf_linux_eabi','ARM','qemu-arm-static',
               '.syntax unified\n.arm\nbl probe_main\nmov r7, #1\nsvc #0'),
    'AArch64': ('aarch64-unknown-linux-gnu','aarch64linux','AArch64','qemu-aarch64-static',
                'bl probe_main\nmov x8, #93\nsvc #0'),
    'x86-64': ('x86_64-unknown-linux-gnu','elf_x86_64','Advanced Micro Devices X86-64',None,
               'call probe_main\nmov %eax, %edi\nmov $60, %eax\nsyscall'),
}
LOADERS = {
    'ARMv7l': ('arm-linux-gnueabi', '/lib/ld-linux.so.3'),
    'AArch64': ('aarch64-linux-gnu', '/lib/ld-linux-aarch64.so.1'),
    'x86-64': (None, '/lib64/ld-linux-x86-64.so.2'),
}
COMPILE_FLAGS = ('-O2','-g','-fPIC','-ffreestanding','-fno-stack-protector','-fno-unwind-tables','-fno-asynchronous-unwind-tables')


def checked(cmd, label, path, expected=0):
    result=subprocess.run(cmd,capture_output=True,check=False)
    (path/(label+'.stderr')).write_bytes(result.stderr)
    if result.returncode != expected:
        raise ValueError(f'{label} returned {result.returncode}, expected {expected}')
    return result.stdout.decode('utf-8',errors='replace')


def elf(path, machine, kind):
    headers=subprocess.check_output(['readelf','-h',str(path)],text=True)
    assert re.search(rf'^\s*Machine:\s*{re.escape(machine)}\s*$',headers,re.M), path
    assert re.search(rf'^\s*Type:\s*{kind}\b',headers,re.M), path


def main():
    cli=argparse.ArgumentParser(description=__doc__)
    cli.add_argument('run',type=Path)
    cli.add_argument('--include-small-dso',action='store_true')
    args=cli.parse_args()
    run=args.run.resolve()
    run.mkdir()
    selected=modes(args.include_small_dso)
    recipe,frozen=frozen_recipe()
    output=run/'kdbus.o'
    notice=[]
    rows=[]
    expected={}
    for mode in selected:
        exe=Path(edit_recipe(recipe,mode,output)[0])
        checked(edit_recipe(recipe,mode,output),mode+'-kdbus',run)
        elf(output,'ARM','REL')
        debug=subprocess.check_output(['readelf','-SW',str(output)],text=True)
        assert '.debug_str' in debug
        digest=sha(output)
        equal=digest==expected.setdefault('kdbus',digest)
        rows.append(dict(target='ARMv7l',input_kind='frozen kdbus native ELF',output_kind='ET_REL',variant=mode,
                         verification='ELF header and debug string section',execution_result='N/A',
                         result='PASS' if equal else 'FAIL',matches_shared='YES' if equal else 'NO',
                         sha256=digest,bytes=output.stat().st_size,consumer_sha256=''))
        notice.append({'variant':mode,'phase12_published_sha256_match':digest==PUBLISHED,'sha256':digest})
        output.replace(run/f'kdbus-{mode}.o')
        (run/(mode+'.dynamic')).write_text(subprocess.check_output(['readelf','-dW',str(exe)],text=True))
    for arch,(triple,emulation,machine,emulator,instructions) in TARGETS.items():
        if emulator and not shutil.which(emulator) and arch=='AArch64':
            emulator='qemu-arm64-static'
        case=run/arch
        case.mkdir()
        callee=case/'callee.c'
        caller=case/'caller.c'
        startup=case/'start.S'
        callee.write_text('unsigned probe_value(unsigned x) { return x*3u+6u; }\n')
        caller.write_text('extern unsigned probe_value(unsigned);\nunsigned probe_main(void) { return probe_value(12u); }\n')
        startup.write_text('.text\n.globl _start\n_start:\n'+instructions+'\n.section .note.GNU-stack,""\n')
        compile_base=[str(TOOLS/'clang'),'--target='+triple]
        checked([*compile_base,'-c',str(startup),'-o',str(case/'start.o')],'compile-start',case)
        for kind,lto in (('ELF',()),('full LTO',('-flto=full',)),('ThinLTO',('-flto=thin',))):
            tag=kind.replace(' ','-')
            objects=[]
            for src in (callee,caller):
                obj=case/(tag+'-'+src.stem+'.o')
                checked([*compile_base,*COMPILE_FLAGS,*lto,'-c',str(src),'-o',str(obj)],'compile-'+obj.stem,case)
                assert obj.read_bytes()[:4]==(b'\x7fELF' if not lto else b'BC\xc0\xde')
                objects.append(str(obj))
            # Same output path across variants. This also controls debug paths and SONAMEs.
            work=case/(tag+'-test')
            for goal in ('ET_EXEC','ET_DYN') + (('ET_REL',) if not lto else ()):
                for mode in selected:
                    exe=edit_recipe(recipe,mode,work)[0]
                    option=('-e','_start',str(case/'start.o')) if goal=='ET_EXEC' else (
                           ('-shared','-soname','libprobe.so') if goal=='ET_DYN' else ('-r',))
                    test=tag+'-'+goal+'-'+mode
                    cmd=[exe,'-m',emulation,'-o',str(work),*option,*objects]
                    checked(cmd,test,case)
                    elf(work,machine,goal.removeprefix('ET_'))
                    execution='N/A'
                    consumer_digest=''
                    consumer_equal=True
                    check='ELF type and machine'
                    if goal=='ET_EXEC':
                        execute=([emulator,str(work)] if emulator else [str(work)])
                        checked(execute,'execute-'+test,case,42)
                        execution='exit 42'
                        check+='; freestanding execution'
                    if goal=='ET_DYN':
                        dyn=subprocess.check_output(['readelf','--dyn-syms','--wide',str(work)],text=True)
                        dynamic=subprocess.check_output(['readelf','-dW',str(work)],text=True)
                        assert re.search(r'\bprobe_value\s*$',dyn,re.M) and 'Library soname: [libprobe.so]' in dynamic
                        check+='; SONAME and dynamic export'
                        # Link and execute a separate dynamic consumer of the test DSO.
                        dso_name=case/'libprobe.so'
                        dso_name.symlink_to(work.name)
                        consumer=case/'dynamic-consumer'
                        cross_dir, interpreter=LOADERS[arch]
                        checked([exe,'-m',emulation,'-o',str(consumer),'-e','_start','--dynamic-linker',
                             interpreter,'-rpath','$ORIGIN',str(case/'start.o'),str(dso_name)],'consumer-link-'+test,case)
                        elf(consumer,machine,'EXEC')
                        execute=[str(consumer)]
                        if emulator:
                            prefix=ROOT/'work/cross-runtimes/usr'/cross_dir
                            assert (prefix/interpreter.removeprefix('/')).is_file()
                            execute=[emulator,'-L',str(prefix),*execute]
                        checked(execute,'consumer-execute-'+test,case,42)
                        execution='DSO consumer exit 42'
                        check+='; dynamic consumer execution'
                        consumer_digest=sha(consumer)
                        consumer_equal=consumer_digest==expected.setdefault((arch,kind,'consumer'),consumer_digest)
                        consumer.unlink()
                        dso_name.unlink()
                    digest=sha(work)
                    key=(arch,kind,goal)
                    equal=digest==expected.setdefault(key,digest) and consumer_equal
                    rows.append(dict(target=arch,input_kind=kind,output_kind=goal,variant=mode,
                                     verification=check,execution_result=execution,
                                     result='PASS' if equal else 'FAIL', matches_shared='YES' if equal else 'NO',
                                     sha256=digest,bytes=work.stat().st_size,consumer_sha256=consumer_digest))
                    work.unlink()
    write_csv(run/'LLD_LINKAGE_COMPATIBILITY_MATRIX.csv',rows)
    write_json(run/'kdbus-output-identity.json',notice)
    for row in frozen:
        assert sha(row['guest_path'])==row['sha256']
    if any(row['result']!='PASS' for row in rows):
        raise ValueError('At least one variant differs. Inspect retained matrix.')
    print(f'{len(rows)} compatibility rows PASS with equal A/B outputs')


if __name__=='__main__':
    main()
