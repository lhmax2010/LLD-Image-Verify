#!/usr/bin/env python3
"""Count ELF relocation operations and ABI exports without exporting file addresses."""
import argparse
from collections import Counter
import hashlib
import json
from pathlib import Path
import re
import struct
import subprocess

ROOT=Path(__file__).resolve().parents[1]
PREVIOUS=ROOT.parent/'lightweight-linkage'
SONAME='libLLVM.so.22.1'
TIZEN=ROOT.parents[1]/f'phase12_controlled_benchmark/work/tool-overlays/emul/usr/lib64/{SONAME}'
SDK=PREVIOUS/f'work/llvm-sdk/usr/lib/x86_64-linux-gnu/{SONAME}'
R_X86={1:'64',5:'COPY',6:'GLOB_DAT',7:'JUMP_SLOT',8:'RELATIVE',16:'DTPMOD64',17:'DTPOFF64',18:'TPOFF64',36:'TLSDESC',37:'IRELATIVE',38:'RELATIVE64'}


def unpack_sections(data):
    assert data[:7]==b'\x7fELF\x02\x01\x01' and struct.unpack_from('<H',data,18)[0]==62
    base=struct.unpack_from('<Q',data,40)[0]
    entsize,count,strings=struct.unpack_from('<HHH',data,58)
    assert entsize==64 and strings<count
    headers=[struct.unpack_from('<IIQQQQIIQQ',data,base+entsize*i) for i in range(count)]
    string_offset=headers[strings][4]
    return {data[string_offset+sh[0]:data.index(0,string_offset+sh[0])].decode():sh for sh in headers}


def content(data,header):
    return memoryview(data)[header[4]:header[4]+header[5]]


def extract_abi(file):
    text=subprocess.check_output(['readelf','--dyn-syms','--wide',file],text=True)
    all_symbols={}
    exports=set()
    for line in text.splitlines():
        fields=line.split()
        if len(fields)<7 or not re.fullmatch(r'\d+:',fields[0]): continue
        idx=int(fields[0][:-1])
        _, _, size, typ,bind,vis,section,*rest=fields
        name=rest[0] if rest else ''
        all_symbols[idx]=(section,typ,name)
        if section!='UND' and name and bind in ('GLOBAL','WEAK','UNIQUE') and vis in ('DEFAULT','PROTECTED'):
            exports.add((name,typ,bind,vis,int(size,16 if size.startswith('0x') else 10) if typ in ('OBJECT','TLS') else None))
    return all_symbols,exports


def decode_relr(words):
    addresses=set()
    base=None
    for word, in struct.iter_unpack('<Q',words):
        if word%2==0:
            assert word not in addresses
            addresses.add(word); base=word+8
        else:
            assert base is not None
            for i in range(63):
                if (word>>(i+1))&1:
                    address=base+8*i
                    assert address not in addresses
                    addresses.add(address)
            base+=63*8
    return len(addresses)


def inspect(file):
    data=file.read_bytes()
    sections=unpack_sections(data)
    symbols,abi=extract_abi(file)
    counts={}; symbol_refs={}
    for section in ('.rela.dyn','.rela.plt','.relr.dyn'):
        if section not in sections: continue
        encoded=content(data,sections[section]); types=Counter(); bindings=Counter()
        if section=='.relr.dyn':
            types['RELATIVE']=decode_relr(encoded)
        else:
            for _,info,_ in struct.iter_unpack('<QQq',encoded):
                typ=R_X86.get(info&0xffffffff,'RAW_'+str(info&0xffffffff))
                types[typ]+=1
                index=info>>32
                if index:
                    dest,kind,_=symbols[index]
                    bindings[(typ,'undefined_import' if dest=='UND' else 'defined_here',kind)]+=1
        counts[section]=dict(sorted(types.items()))
        symbol_refs[section]=[{'type':t,'symbol_scope':s,'symbol_type':k,'count':n} for (t,s,k),n in sorted(bindings.items())]
    dynamic=subprocess.check_output(['readelf','-dW',file],text=True)
    versions=subprocess.check_output(['readelf','-VW',file],text=True)
    sizes={name:sections[name][5] for name in ('.rela.dyn','.rela.plt','.relr.dyn','.dynsym','.dynstr','.gnu.hash','.gnu.version',
       '.gnu.version_d','.gnu.version_r','.plt','.plt.got','.got','.got.plt','.data.rel.ro','.text','.rodata','.init_array') if name in sections}
    normalized='\n'.join(map(repr,sorted(abi))).encode()
    return dict(bytes=len(data),sha256=hashlib.sha256(data).hexdigest(),section_bytes=sizes,
                relocations_by_section=counts,relocation_symbol_references=symbol_refs,
                decoded_relative_operations=sum(n for section in counts.values() for key,n in section.items() if key=='RELATIVE'),
                decoded_relocation_operations=sum(sum(x.values()) for x in counts.values()),
                exported_symbols=len(abi),exported_types=dict(Counter(x[1] for x in abi)),export_abi_sha256=hashlib.sha256(normalized).hexdigest(),
                needed=re.findall(r'Shared library: \[([^\]]+)\]',dynamic),relr_present='(RELR)' in dynamic,
                relr_version_required='Name: GLIBC_ABI_DT_RELR' in versions,bind_now=bool(re.search(r'\b(BIND_NOW|NOW)\b',dynamic))),abi


def main():
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--published-only',action='store_true');a=p.parse_args()
    paths={'tizen-accelerator':TIZEN,'sdk-original':SDK}
    if not a.published_only:
        paths.update({name:ROOT/f'work/dso/{name}/{SONAME}' for name in ('rela','relr')})
    inventory={};exports={}
    for name,path in paths.items():
        inventory[name],exports[name]=inspect(path)
    contrasts={}
    if not a.published_only:
        assert exports['rela']==exports['relr'], 'RELR changed the exported ABI tuple set'
        assert inventory['relr']['relr_version_required'] and not inventory['rela']['relr_present']
        assert inventory['rela']['decoded_relative_operations']==inventory['relr']['decoded_relative_operations']
        assert inventory['rela']['decoded_relocation_operations']==inventory['relr']['decoded_relocation_operations']
        dropped=exports['sdk-original']-exports['rela']; added=exports['rela']-exports['sdk-original']
        contrasts={'ab_export_identical':True,'sdk_exports_missing_in_both_rebuilds':len(dropped),
                   'sdk_exports_added_in_both_rebuilds':len(added),'abi_boundary':'A/B equality only, compared with SDK separately',
                   'examples_missing':sorted(x[0] for x in dropped)[:15],'examples_added':sorted(x[0] for x in added)[:15]}
    out=ROOT/'public-evidence'/('published-elf-audit.json' if a.published_only else 'elf-relocation-abi-audit.json')
    out.write_text(json.dumps({'inventories':inventory,'comparisons':contrasts},indent=2)+'\n')
    print(out.name)


if __name__=='__main__':
    main()
