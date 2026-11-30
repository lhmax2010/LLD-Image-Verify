#!/usr/bin/env python3
"""Apply the experimental CMake-only linkage switch to a fresh LLVM 22.1.8 extraction."""
from pathlib import Path
import sys

source = Path(sys.argv[1])
top = source/'lld/CMakeLists.txt'
anchor = '  find_package(LLVM REQUIRED HINTS "${LLVM_CMAKE_DIR}")\n'
switch = ('  option(LLD_AB_COMPONENT_LINKAGE "Use LLVM components inside this LLD subtree" OFF)\n'
          '  if(LLD_AB_COMPONENT_LINKAGE)\n'
          '    set(LLVM_LINK_LLVM_DYLIB OFF)\n'
          '  endif()\n')
data = top.read_text()
assert data.count(anchor) == 1
if switch not in data:
    top.write_text(data.replace(anchor, anchor+switch))
driver = source/'lld/tools/lld/CMakeLists.txt'
declaration = 'export_executable_symbols_for_plugins(lld)\n'
fixed = ('# Keep the driver indicator identical for both Linux ELF comparison builds.\n'
         'target_compile_definitions(lld PRIVATE LLVM_BUILD_STATIC)\n')
data = driver.read_text()
assert data.count(declaration) == 1
if fixed not in data:
    driver.write_text(data.replace(declaration,fixed+declaration))
