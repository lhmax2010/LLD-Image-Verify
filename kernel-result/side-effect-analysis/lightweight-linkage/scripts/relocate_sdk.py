#!/usr/bin/env python3
"""Adjust the package's one absolute development-library import to the local SDK."""
from pathlib import Path
import sys

sdk = Path(sys.argv[1]).resolve()
exports = sdk/'lib/llvm-22/lib/cmake/llvm/LLVMExports.cmake'
old = '/usr/lib/x86_64-linux-gnu/libz3.so'
new = str(sdk/'lib/x86_64-linux-gnu/libz3.so')
assert Path(new).exists()
text = exports.read_text()
if new not in text:
    assert text.count(old) == 1
    exports.write_text(text.replace(old, new))
