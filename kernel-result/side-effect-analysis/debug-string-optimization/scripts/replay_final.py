#!/usr/bin/env python3
"""Relink frozen final modules with each tool and reuse Phase 12 postprocessing."""
import json
from pathlib import Path
import shlex
import subprocess

from build_variants import ROOT, sha

PRIOR = ROOT.parents[1]/'phase12_controlled_benchmark'
REPLAY = PRIOR/'evidence/replay'
WORK = ROOT/'work/final'


def main():
    WORK.mkdir()
    replay = json.loads((REPLAY/'link-replay.json').read_text())
    reference = replay['products']['lld']
    recipe = replay['commands']['lld']['final_argv']
    post = REPLAY/'lld-final.sh'
    assert sha(post)==replay['commands']['lld']['final_postprocessing_script']['sha256']
    old_final, old_intermediate = recipe[recipe.index('-o')+1:recipe.index('-o')+3]
    post_body = post.read_text().split('\n)\n',1)[1]
    tizen = (PRIOR/'evidence/preflight/tizen-arm-root.txt').read_text().strip()
    mount = '/tmp/debugmerge-final'
    native = ['bwrap','--unshare-user','--uid','1000','--gid','1000',
              '--ro-bind','/usr','/usr','--symlink','usr/bin','/bin',
              '--symlink','usr/lib','/lib','--symlink','usr/lib64','/lib64',
              '--dev','/dev','--proc','/proc','--tmpfs','/tmp',
              '--ro-bind',tizen,'/armroot',
              '--ro-bind',PRIOR/'work/sdk/boot','/boot',
              '--ro-bind',PRIOR/'work/tool-overlays/emul','/emul',
              '--ro-bind',PRIOR/'work/tool-overlays/dwarves','/dwarves',
              '--bind',WORK,mount,'--clearenv','--setenv','LC_ALL','C',
              '--setenv','TZ','UTC','--setenv','PATH','/emul/usr/bin:/usr/bin:/bin',
              '--chdir','/boot/kernel/devel/kernel-devel-arm-rpi4','--']
    rows = []
    for mode in ('baseline','candidate'):
        result = WORK/mode
        result.mkdir()
        (result/'stripped').mkdir()
        output = f'/debugmerge/work/final/{mode}/kdbus.ko'
        intermediate = f'/debugmerge/work/compat/kdbus-{mode}.o'
        assert sha(ROOT/f'work/compat/kdbus-{mode}.o')==reference['intermediate']['sha256']
        command = [f'/debugmerge/work/variants/{mode}/ld.lld', *
                   (output if entry==old_final else intermediate if entry==old_intermediate else entry
                    for entry in recipe[1:])]
        subprocess.run([ROOT/'scripts/replay_namespace.sh',*command],check=True)
        pre_btf = sha(result/'kdbus.ko')
        update = post_body.replace(old_final.replace('/kdbus.ko','/stripped/kdbus.ko'),
                                   output.replace('/kdbus.ko','/stripped/kdbus.ko'))
        update = update.replace(old_final,output)
        update = update.replace('/debugmerge/work/final',mount)
        assert old_final not in update
        pahole, resolve, copy, _, _strip = map(shlex.split,update.strip().splitlines())
        assert Path(pahole[1]).name=='pahole' and Path(resolve[0]).name=='resolve_btfids'
        qemu = ['/usr/bin/qemu-arm-static','-L','/armroot']
        commands = [
            [*qemu,'-E','LD_LIBRARY_PATH=/dwarves/usr/lib',
             '-E','LLVM_OBJCOPY=/emul/usr/bin/llvm-objcopy','/dwarves/usr/bin/pahole',*pahole[2:]],
            [*qemu,*resolve], copy, ['/bin/bash','-ec',update.strip().splitlines()[-1]],
        ]
        for invocation in commands:
            subprocess.run([*native,*invocation],check=True,timeout=45)
        for kind,name in (('unstripped','kdbus.ko'),('stripped','stripped/kdbus.ko')):
            digest = sha(result/name)
            assert digest==reference[kind]['sha256']
            rows.append({'mode':mode,'stage':kind,'sha256':digest,'bytes':(result/name).stat().st_size,
                         'phase12_exact_match':True,'pre_btf_sha256':pre_btf})
    (ROOT/'public-evidence/kdbus-final-replay.json').write_text(json.dumps(rows,indent=2)+'\n')
    print('Final module BTF and strip replay PASS for both arms')


if __name__=='__main__':
    main()
