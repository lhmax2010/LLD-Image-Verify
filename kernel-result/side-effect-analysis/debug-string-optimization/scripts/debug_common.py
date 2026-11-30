"""Load immutable Phase 12 replay inputs and helpers from the shared baseline."""
from pathlib import Path
import sys

ROOT = Path('/debugmerge')
sys.path.insert(0,'/light/scripts')
from common import PUBLISHED, frozen_recipe, sha  # noqa: E402

OUT = ROOT/'public-evidence'
MODES = ('baseline','candidate')
VARIANTS = ROOT/'work/variants'


def linker(mode):
    return VARIANTS/mode/'ld.lld'


def link_command(recipe, mode, result, extra=()):
    cmd = recipe.copy()
    cmd[0] = str(linker(mode))
    cmd[cmd.index('-o')+1] = str(result)
    return cmd+list(extra)


def verify_inputs(records):
    assert all(sha(row['guest_path'])==row['sha256'] for row in records)
