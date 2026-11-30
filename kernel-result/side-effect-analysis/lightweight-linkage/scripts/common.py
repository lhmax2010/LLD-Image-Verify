"""IO and identity checks for the Phase 12 frozen replay."""
import csv
import json
import os
from pathlib import Path
import re
import subprocess
import sys

ROOT = Path('/light')
PRIOR = Path('/phase12')
TOOLS = ROOT/'work/llvm-sdk/usr/lib/llvm-22/bin'
VARIANTS = ROOT/'work/variants'
AVAILABLE_CPUS=os.sched_getaffinity(0)
PUBLISHED = 'e5b8c3d1bcb0b9ddc180c842269c435ffc95840831ad75c313ba3f42682b7c99'
sys.path.insert(0, str(PRIOR/'scripts'))
from benchmark_linkers import paired_ci, quantile, sha  # noqa: E402


def write_csv(path, rows):
    with path.open('w',newline='',encoding='utf-8') as stream:
        writer = csv.DictWriter(stream,fieldnames=list(rows[0]),lineterminator='\n')
        writer.writeheader()
        writer.writerows(rows)


def write_json(path, value):
    path.write_text(json.dumps(value,indent=2)+'\n')


def frozen_recipe():
    frozen = json.loads((PRIOR/'evidence/replay/frozen-inputs.json').read_text())
    records = frozen['ordered_response_and_objects'] + frozen['sdk_resources']
    for row in records:
        assert sha(row['guest_path']) == row['sha256']
    replay = json.loads((PRIOR/'evidence/replay/link-replay.json').read_text())
    argv = replay['commands']['lld']['plain']['argv'].copy()
    assert replay['products']['lld']['intermediate']['sha256'] == PUBLISHED
    assert len(Path(argv[-1][1:]).read_text().split()) == 19
    return argv, records


def resolve_affinity(text):
    cpus = {int(cpu) for cpu in text.split(',')}
    assert cpus <= AVAILABLE_CPUS, f'CPU mask unavailable: {text}'
    os.sched_setaffinity(0,cpus)
    return ','.join(map(str,sorted(cpus)))


def link_command(mode, output, extra=()):
    recipe,_ = frozen_recipe()
    return edit_recipe(recipe,mode,output,extra)


def edit_recipe(recipe, mode, output, extra=()):
    argv=recipe.copy()
    argv[0]=str(VARIANTS/mode/'ld.lld')
    argv[argv.index('-o')+1]=str(output)
    return argv+list(extra)


def modes(extra):
    selected = ['shared','component'] + (['small-dso'] if extra else [])
    for mode in selected:
        exe = VARIANTS/mode/'ld.lld'
        assert exe.is_file() and re.search(r'LLD 22\.1\.8\b',subprocess.check_output([str(exe),'--version'],text=True))
    return selected
