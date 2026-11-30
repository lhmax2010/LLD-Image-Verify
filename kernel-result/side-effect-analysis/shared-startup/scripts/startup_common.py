"""Reuse the pinned LLVM SDK, archived producer and frozen input loader."""
import os
from pathlib import Path
import sys

sys.path.insert(0, '/light/scripts')
from common import edit_recipe as prior_edit, TOOLS  # noqa: E402

ROOT = Path('/startup')
SDK_ENV = os.environ['LD_LIBRARY_PATH']
LLD = Path('/light/work/variants/shared/ld.lld')
MODES = ('rela', 'relr')
ALL_MODES = ('sdk-reference', *MODES)


def environment(mode):
    assert mode in ALL_MODES
    path = SDK_ENV if mode == 'sdk-reference' else f'/startup/work/dso/{mode}:{SDK_ENV}'
    return os.environ | {'LD_LIBRARY_PATH': path}


def link_args(recipe, output):
    return prior_edit(recipe, 'shared', output)
