#!/usr/bin/env python3
"""Verify fixed ARM relocations, mapping symbols, DWARF and general LLD outputs."""
from collections import Counter
from pathlib import Path
import re
import struct
import subprocess
import sys

from debug_common import ROOT, OUT, MODES, PUBLISHED, frozen_recipe, linker, link_command, verify_inputs
from common import TOOLS, sha, write_csv, write_json
import compatibility


def arm_inventory(path):
    blob = path.read_bytes()
    assert blob[:7]==b'\x7fELF\x01\x01\x01' and struct.unpack_from('<HH',blob,16)==(1,40)
    header, entsize, count, names = struct.unpack_from('<I10xHHH',blob,32)
    table = [struct.unpack_from('<10I',blob,header+i*entsize) for i in range(count)]
    name_base = table[names][4]
    labels = [blob[name_base+t[0]:blob.index(0,name_base+t[0])].decode() for t in table]
    string_idx = labels.index('.debug_str')
    _,_,flags,_,data_start,data_size,*_ = table[string_idx]
    assert flags&0x30==0x30 and not flags&0x800
    sym = table[labels.index('.symtab')]
    names_for_symbols = table[sym[6]][4]
    symbols = [struct.unpack_from('<IIIBBH',blob,o) for o in range(sym[4],sym[4]+sym[5],sym[9])]
    reloc_types = Counter()
    debug_targets = Counter()
    references = set()
    previous = {}
    consecutive_exact_hits = 0
    interior_matches = 0
    for idx,t in enumerate(table):
        if t[1]!=9:
            continue
        assert t[9]==8
        site = table[t[7]]
        for row in range(t[4],t[4]+t[5],t[9]):
            offset, info = struct.unpack_from('<II',blob,row)
            reloc_types[info&255]+=1
            symbol = symbols[info>>8]
            if symbol[-1]!=string_idx:
                continue
            addend = struct.unpack_from('<I',blob,site[4]+offset)[0]
            assert offset+4<=site[5] and info&255==2 and symbol[1]+addend < data_size
            target = symbol[1]+addend
            assert blob.find(0,data_start+target,data_start+data_size)>=0
            debug_targets['section-symbol' if symbol[3]&15==3 else 'other-symbol']+=1
            references.add(target)
            if previous.get(idx)==target:
                consecutive_exact_hits+=1
            previous[idx]=target
            interior_matches+=bool(target and blob[data_start+target-1]!=0)
    maps=Counter()
    for st_name,_,_,_,_,_ in symbols:
        name = blob[names_for_symbols+st_name:blob.index(0,names_for_symbols+st_name)]
        if hit := re.fullmatch(rb'\$([atd])(?:\..+)?',name):
            maps[hit[1].decode()]+=1
    return {'output_bytes':len(blob),'sha256':sha(path),'debug_str_bytes':data_size,'relocations':dict(reloc_types),
            'debug_str_relocation_targets':dict(debug_targets),'distinct_debug_str_offsets':len(references),
            'consecutive_exact_offset_hits':consecutive_exact_hits,
            'interior_debug_str_references':interior_matches,'arm_mapping_symbols':dict(maps),
            'kernel_symbol_table_entries':len(symbols)}


def test_fixed(run, recipe):
    result = run/'kdbus.o'
    evidence = []
    for mode in MODES:
        subprocess.run(link_command(recipe,mode,result),check=True)
        assert sha(result)==PUBLISHED
        dwarf = subprocess.run([TOOLS/'llvm-dwarfdump','--verify',result],capture_output=True,text=True)
        (run/f'{mode}-dwarf-verify.log').write_text(dwarf.stdout+dwarf.stderr)
        assert dwarf.returncode==0 and 'No errors.' in dwarf.stdout
        summary = arm_inventory(result)
        evidence.append({'mode':mode,'dwarf_verify':'PASS',**summary})
        result.replace(run/f'kdbus-{mode}.o')
    assert {tuple(sorted(x['arm_mapping_symbols'].items())) for x in evidence}=={
        tuple(sorted(evidence[0]['arm_mapping_symbols'].items()))}
    write_json(OUT/'KDBUS_OUTPUT_VERIFICATION.json',evidence)
    raw_inputs = [arm_inventory(Path(path)) for path in Path(recipe[-1][1:]).read_text().split()]
    write_json(OUT/'INPUT_RELOCATION_PROFILE.json',{
        'objects':len(raw_inputs),
        'debug_str_symbol_types':dict(sum((Counter(x['debug_str_relocation_targets']) for x in raw_inputs),Counter())),
        'sum_distinct_offsets_per_object':sum(x['distinct_debug_str_offsets'] for x in raw_inputs),
        'consecutive_exact_offset_hits_within_each_relocation_section':sum(x['consecutive_exact_offset_hits'] for x in raw_inputs),
        'interior_debug_str_references':sum(x['interior_debug_str_references'] for x in raw_inputs)})


def test_debug_fixtures(run):
    output = run/'fixture.out'
    a,b = [run/x for x in ('a.s','b.s')]
    a.write_text(r'''
.section .debug_str,"MS",%progbits,1
.Lempty: .asciz ""
.La: .asciz "shared-tail"
.Lodd: .asciz "odd"
.section .debug_probe,"",%progbits
.long .Lempty, .La, .La+7, .La+11, .Lodd
''')
    b.write_text(r'''
.section .debug_str,"MS",%progbits,1
.Lb: .asciz "shared-tail"
.Lsuffix: .asciz "tail"
.Lz: .asciz "another"
.Lend: .asciz "end"
.section .debug_probe,"",%progbits
.long .Lend, .Lsuffix, .Lb+6, .Lb, .Lz
''')
    rows=[]
    for arch,(triple,emulation,*_) in compatibility.TARGETS.items():
        compiled = [run/'a.o',run/'b.o']
        for src,dst in zip((a,b),compiled):
            subprocess.run([TOOLS/'clang','--target='+triple,'-c',src,'-o',dst],check=True)
        for level in (1,2):
            expected=None
            for mode in MODES:
                subprocess.run([linker(mode),'-m',emulation,'-r',f'-O{level}','-o',output,*compiled],check=True)
                digest=sha(output)
                expected=expected or digest
                assert digest==expected
                symbols=subprocess.check_output(['readelf','-rW',output],text=True)
                assert len(re.findall(r'^\s*[0-9a-f]+\s+[0-9a-f]+\s+R_',symbols,re.M))==10
                rows.append({'target':arch,'optimization':level,'mode':mode,
                             'debug_string_relocations':10,'sha256':digest,'result':'PASS'})
    write_csv(OUT/'DEBUG_STR_FIXTURE_MATRIX.csv',rows)


def main():
    run = ROOT/'work/compat'
    run.mkdir()
    recipe, inputs = frozen_recipe()
    test_fixed(run,recipe)
    test_debug_fixtures(run)
    compatibility.edit_recipe = link_command
    compatibility.modes = lambda _: MODES
    sys.argv = [sys.argv[0],str(run/'general')]
    compatibility.main()
    original = run/'general/LLD_LINKAGE_COMPATIBILITY_MATRIX.csv'
    (OUT/'DEBUG_STRING_COMPATIBILITY_MATRIX.csv').write_bytes(original.read_bytes())
    verify_inputs(inputs)


if __name__=='__main__':
    main()
