#!/usr/bin/env python3
"""Recompute public result checks from the CSV and JSON receipts."""
from collections import Counter
import csv
import hashlib
import json
from pathlib import Path
import statistics

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT/'public-evidence'
MODES = ('baseline','candidate')


def records(name):
    with (OUT/name).open(newline='') as stream:
        return list(csv.DictReader(stream))


def metadata(name):
    return json.loads((OUT/name).read_text())


def check_benchmark(kind, expected, count):
    raw = records(f'DEBUG_STRING_{kind}_RAW.csv')
    assert len(raw)==count*4
    assert {row['output_sha256'] for row in raw}=={expected}
    assert {int(row['output_bytes']) for row in raw}=={1998564}
    assert Counter((r['mode'],r['profile']) for r in raw)=={
        (mode,profile):count for mode in MODES for profile in ('default','serial')}
    for row in records(f'DEBUG_STRING_{kind}_SUMMARY.csv'):
        for mode in MODES:
            values = sorted(float(r[row['metric']]) for r in raw if r['profile']==row['profile'] and r['mode']==mode)
            assert len(values)==int(row['paired_blocks'])
            assert statistics.median(values)==float(row[mode+'_median'])
            assert values[(95*len(values)+99)//100-1]==float(row[mode+'_p95'])


def main():
    design = metadata('benchmark-design.json')
    expected = design['output_sha256']
    check_benchmark('BENCHMARK',expected,design['paired_blocks'])
    check_benchmark('MEMORY',expected,design['pss_paired_blocks'])
    timings = records('MERGE_OFFSET_LOOKUP_COUNTS.csv')
    assert len(timings)==14 and all(int(row['debug_str_lookups'])==65005 for row in timings)
    scopes = records('TRACE_SCOPES_RAW.csv')
    assert len({(r['mode'],r['sample']) for r in scopes})==14
    assert sum(r['scope']=='Merge strings: exact dedup/finalize (.debug_str)' for r in scopes)==14
    assert len(metadata('INPUT_RELOCATION_PROFILE.json')['debug_str_symbol_types'])==1
    assert metadata('INPUT_RELOCATION_PROFILE.json')['debug_str_symbol_types']['section-symbol']==64986
    fixed = metadata('KDBUS_OUTPUT_VERIFICATION.json')
    assert len(fixed)==2 and all(x['sha256']==expected and x['dwarf_verify']=='PASS' for x in fixed)
    without_modes = [{k:v for k,v in row.items() if k!='mode'} for row in fixed]
    assert without_modes[0]==without_modes[1]
    final = metadata('kdbus-final-replay.json')
    assert len(final)==4 and all(x['phase12_exact_match'] for x in final)
    assert all(len({row['sha256'] for row in final if row['stage']==stage})==1
               for stage in ('unstripped','stripped'))
    for file,count in (('DEBUG_STR_FIXTURE_MATRIX.csv',12),('DEBUG_STRING_COMPATIBILITY_MATRIX.csv',44)):
        rows = records(file)
        assert len(rows)==count and all(row['result']=='PASS' for row in rows)
    stats = metadata('frozen-debug-str-inventory.json')
    assert stats['input_bytes']-stats['output_debug_str_bytes']==506147
    assert stats['output_debug_str_bytes']==fixed[0]['debug_str_bytes']==95814
    a,b = (metadata(f'build-{mode}.json') for mode in MODES)
    assert a['archived_shared_linker_match'] and a['libLLVM_sha256']==b['libLLVM_sha256']
    assert [row['member'] for row in b['replacement_members']]==['InputSection.cpp.o']
    patch = ROOT/'CANDIDATE_DEBUG_STR_LOOKUP.patch'
    assert hashlib.sha256(patch.read_bytes()).hexdigest()==b['patch_sha256']
    print('PASS: retained outputs, profile counts, benchmark medians/P95, build scope and compatibility checks')


if __name__=='__main__':
    main()
