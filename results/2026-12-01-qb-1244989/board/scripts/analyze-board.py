#!/usr/bin/env python3
"""Compare the read-only board capture to the exact QB 1244989 image inventories."""
from collections import Counter, defaultdict
import csv
import json
from pathlib import Path
import re
from urllib.parse import urlsplit

ROOT = Path(__file__).resolve().parents[1]
EVIDENCE = ROOT/'evidence'
OUT = ROOT/'out'
REFERENCE = ROOT/'reference'
CSI = re.compile(r'\x1b\[[0-?]*[ -/]*[@-~]')
HEADED = 'tizen-headed-armv7l'
BOOT = 'tizen-boot-armv7l-rpi'
SNAPSHOT = 'tizen-unified-toolchain_20261201.085118'
LIVE = {'rootfs', 'system-data', 'boot', 'hal', 'modules', 'user'}
SHA = re.compile(r'^[a-f0-9]{64}$')
SMOKE_WORDS = ('symbol lookup error', 'version `', 'relocation',
               'cannot open shared object', 'Unknown symbol', 'module verification',
               'segfault', 'SIGSEGV', 'SIGILL', 'SIGBUS')
STATS = {}


def rows(path):
    with path.open(newline='') as f:
        return list(csv.DictReader(f))


def emit(name, fields, data):
    with (OUT/name).open('w',newline='') as f:
        w=csv.writer(f)
        w.writerow(fields)
        w.writerows(data)


def decode(value):
    return re.sub(r'\\([\\tnr])',lambda m: {'\\':'\\','t':'\t','n':'\n','r':'\r'}[m[1]],value)


def groups(filename):
    sections={}
    name=None
    for line in (EVIDENCE/filename).read_text(errors='replace').splitlines():
        if line.startswith('SECTION\t'):
            assert name is None,(filename,line)
            name=line.split('\t')[1]
            bucket=[]
        elif line.startswith('SECTION_END\t'):
            _,closed,status=line.split('\t')
            assert closed==name,(filename,line)
            sections[name]=(int(status),bucket)
            name=None
        elif name is not None:
            bucket.append(line)
    assert name is None,filename
    return sections


def aliases(core):
    found={}
    for line in core['aliases'][1]:
        if line.startswith('ALIAS\t'):
            _,name,target,left,right=line.split('\t')
            if left and left==right and target.startswith('/') and target!=name:
                found[name]=target

    def canonical(path):
        for prefix,target in sorted(found.items(),key=lambda row:-len(row[0])):
            if path==prefix or path.startswith(prefix+'/'):
                return target+path[len(prefix):]
        return path

    STATS['aliases']=found
    return canonical


def rpm_counts(core):
    assert core['rpm'][0]==0
    board=defaultdict(set)
    expected=defaultdict(set)
    raw=core['rpm'][1]
    (OUT/'rpm-board-sorted.txt').write_text('\n'.join(raw)+'\n')
    for line in raw:
        name,value=line.split()
        epoch,_,vr=value.partition(':')
        if epoch=='(none)':
            epoch='0'
        assert epoch.isnumeric() and vr,line
        board[name].add((int(epoch),vr))
    epochs=defaultdict(set)
    for meta in rows(REFERENCE/'published-epochs.csv'):
        epochs[meta['name_arch'],meta['version_release'],meta['vcs']].add(int(meta['epoch']))
    for line in (REFERENCE/'headed.packages').read_text().splitlines():
        name,version,*extra = line.split()
        if ':' in version:
            epoch,version=version.split(':',1)
        else:
            candidates=epochs[name,version,extra[0] if extra else '']
            epoch=next(iter(candidates)) if len(candidates)==1 else None
        expected[name].add((int(epoch) if epoch is not None else None,version))

    counts=Counter()
    results=[]
    for name in sorted(board.keys()|expected.keys()):
        a,b=board.get(name,set()),expected.get(name,set())
        if not a:
            status='image-only'
        elif not b:
            status='board-only'
        elif ({v for _,v in a}!={v for _,v in b} or
              any(e is not None and (e,v) not in a for e,v in b)):
            status='version differs'
        else:
            status='matched'
        counts[status]+=1
        results.append((name,' | '.join(f'{e}:{v}' for e,v in sorted(a)),
                       ' | '.join(v if e is None else f'{e}:{v}' for e,v in sorted(b,key=str)),
                       status))
    emit('rpm-comparison.csv',('name_arch','board_epoch_version_release','image_version_release','status'),results)
    STATS['rpm']=dict(board_name_arch=len(board),image_name_arch=len(expected),status=dict(counts),
                      board_nonzero_epochs=sum(any(e for e,_ in v) for v in board.values()),
                      image_explicit_epochs=sum(any(e is not None for e,_ in v) for v in expected.values()))


def inventory():
    elfs={}
    errors=[]
    totals=None
    pipe_status=None
    for line in (EVIDENCE/'inventory.txt').read_text(errors='replace').splitlines():
        kind,*fields=line.split('\t')
        if kind=='ELF':
            digest,name=fields
            path=decode(name)
            assert path not in elfs and SHA.fullmatch(digest),line
            elfs[path]=digest
        elif kind in {'FIND_ERROR','UNREADABLE','HASH_ERROR'}:
            errors.append((kind,decode(fields[0])))
        elif kind=='ELF_COUNTS':
            totals=tuple(map(int,fields))
        elif kind=='ELF_FIND_PIPE_STATUS':
            pipe_status=int(fields[0])
        elif not kind.startswith('BOARD_STREAM_'):
            errors.append(('DIAGNOSTIC',line))
    assert totals and totals[1]==len(elfs)
    assert totals[2]==sum(kind=='UNREADABLE' for kind,_ in errors)
    assert totals[3]==sum(kind=='HASH_ERROR' for kind,_ in errors)
    emit('elf-access.csv',('kind','path_or_diagnostic'),errors)
    STATS['scan']=dict(regular_paths_examined=totals[0],readable_elf_paths=totals[1],
                       unreadable_regular_paths=totals[2],sha256_errors=totals[3],
                       find_error_rows=sum(kind=='FIND_ERROR' for kind,_ in errors),
                       other_diagnostics=sum(kind=='DIAGNOSTIC' for kind,_ in errors),
                       find_pipe_status=pipe_status)
    return elfs


def profile(row):
    return row['image'].removeprefix(SNAPSHOT+'_')


def compare_elfs(elfs,images,canonical):
    summaries={}
    records=[]
    for scope,population in (
        ('headed profile',[r for r in images if profile(r)==HEADED]),
        ('headed plus RPi boot',images),
        ('live partitions',[r for r in images if r['partition'] in LIVE]),
    ):
        image_by_path=defaultdict(list)
        board_by_path=defaultdict(list)
        for r in population:
            image_by_path[canonical(r['path'])].append(r)
        for path,digest in elfs.items():
            board_by_path[canonical(path)].append((path,digest))
        bc,ic=Counter(),Counter()
        for path,digest in sorted(elfs.items()):
            key=canonical(path)
            candidates=image_by_path[key]
            status=('matched' if any(r['sha256']==digest for r in candidates) else
                   'different sha256' if candidates else 'board-only')
            bc[status]+=1
            records.append((scope,'board',status,key,path,digest,'','','','',''))
        for r in population:
            key=canonical(r['path'])
            candidates=board_by_path[key]
            status=('matched' if any(digest==r['sha256'] for _,digest in candidates) else
                    'different sha256' if candidates else 'image-only')
            ic[status]+=1
            records.append((scope,'image',status,key,' | '.join(p for p,_ in candidates),
                            ' | '.join(d for _,d in candidates),profile(r),r['partition'],
                            r['path'],r['sha256'],r['verdict']))
        summaries[scope]=dict(board_paths=len(elfs),image_instances=len(population),
                              board=dict(bc),image=dict(ic))
    emit('elf-comparison.csv',('scope','side','status','canonical_path','board_path','board_sha256',
          'image','partition','image_path','image_sha256','verdict'),records)
    STATS['elf']=summaries


def module_evidence(core,images,exceptions,elfs,canonical):
    module_files={}
    for line in core['module-paths'][1]:
        if line.startswith('MODULE_FILE\t'):
            _,name,method,path,digest=line.split('\t')
            module_files[name]=(method,path,digest)
    evidence={(canonical(r['path']),r['sha256']):r for r in exceptions
              if profile(r)==BOOT and r['cause']=='Kbuild LLD module link'}
    archive=defaultdict(list)
    for r in images:
        if profile(r)==BOOT and r['partition']=='modules':
            archive[canonical(r['path'])].append(r)
    result=[]
    counts=Counter()
    for line in core['modules'][1]:
        name=line.split()[0]
        method,path,digest=module_files.get(name,('','',''))
        matches=[r for r in archive.get(canonical(path),[]) if r['sha256']==digest]
        observed=matches[0] if len(matches)==1 else {}
        src=evidence.get((canonical(path),digest),{}) if observed else {}
        status=('path, SHA256 and Kbuild' if src else 'path and SHA256' if observed else
                'different SHA256' if canonical(path) in archive else 'unverified module path')
        counts[status]+=1
        result.append((name,line,method,path,digest,elfs.get(path,''),status,
                       observed.get('path',''),observed.get('sha256',''),observed.get('sourcerpm',''),
                       src.get('log_url',''),src.get('cause_evidence','')))
    emit('loaded-modules.csv',('module','proc_modules_line','path_resolution','installed_path','installed_sha256',
          'inventory_sha256','match','published_path','published_sha256','source_rpm','kbuild_log_url','kbuild_lines'),result)
    STATS['modules']=dict(loaded=len(result),status=dict(counts),archived_module_instances=sum(map(len,archive.values())))


def classify(fun,reference,details,installed_packages,paths,digest):
    hits=[]
    for path in paths:
        key=fun(path.removesuffix(' (deleted)'))
        hits.extend(r for r in reference[key] if r['sha256']==digest)
    if not hits:
        return 'UNKNOWN','','','no exact published path and SHA256 match','','',''
    # A path may appear in more than one published partition. Accept a single fact set.
    facts=[]
    for r in hits:
        meta=details.get((r['image'],r['path'],r['sha256']),{})
        cause=meta.get('cause','')
        status='prebuilt' if cause.startswith('prebuilt') else r['verdict']
        if status not in {'prebuilt','LLD','LLD-OTHER','NOT-LLD','UNKNOWN'}:
            status='UNKNOWN'
        pkg,source=r['rpm'],r['sourcerpm']
        proof=meta.get('cause_evidence','')
        if status=='prebuilt' and ' · source RPM SHA256 ' in proof and ' · matched member ' in proof:
            receipt=proof.split(' · ',1)[0]
            source_name=Path(urlsplit(receipt).path).name
            if not source and source_name.endswith('.src.rpm'):
                source=source_name
            app=re.match(r'^/usr/apps/([^/]+)/',r['path'])
            if not pkg and app and app[1] in installed_packages and source_name.startswith(app[1]+'-'):
                pkg=f'{app[1]} (installed app RPM; file owner unassigned)'
        facts.append((status,pkg,source,cause,r['path'],meta.get('log_url',''),proof))
    if len(set(facts))!=1:
        shared={v[:4] for v in facts}
        if len(shared)!=1:
            return 'UNKNOWN','','','published evidence conflicts for the observed aliases','','',''
    return facts[0]


def runtime(images,exceptions,canonical):
    pids={}
    status=defaultdict(dict)
    paths=defaultdict(set)
    uses=defaultdict(set)
    exeuses=defaultdict(set)
    mem=defaultdict(dict)
    objs={}
    collector=''
    diagnostics=[]
    pid_end={}
    path_evidence=defaultdict(list)
    for r in images:
        path_evidence[canonical(r['path'])].append(r)
    details={(r['image'],r['path'],r['sha256']):r for r in exceptions}
    installed_packages={line.split()[0].rsplit('.',1)[0]
                        for line in (OUT/'rpm-board-sorted.txt').read_text().splitlines()}
    for line in (EVIDENCE/'runtime.txt').read_text(errors='replace').splitlines():
        tag,*fields=line.split('\t')
        if tag=='COLLECTOR':
            collector=fields[0]
        elif tag=='PID':
            pid,name=fields
            pids[pid]=decode(name)
        elif tag=='EXE':
            pid,dev,inode,path=fields
            obj=(dev,inode)
            paths[obj].add(decode(path))
            exeuses[obj].add(pid)
        elif tag=='MAP':
            pid,_range,_mode,dev,inode,path=fields
            obj=(dev,inode)
            paths[obj].add(decode(path).replace('\\012','\n'))
            uses[obj].add(pid)
        elif tag=='MEM':
            pid,span,dev,inode,pss,rss=fields
            mem[dev,inode][pid,span]=(int(pss),int(rss))
        elif tag=='OBJECT':
            dev,inode,kind,digest,location=fields
            assert (dev,inode) not in objs,line
            assert kind!='elf' or SHA.fullmatch(digest),line
            objs[dev,inode]=(kind,digest,decode(location))
        elif tag=='PID_END':
            pid_end[fields[0]]=fields[1]
        elif tag.endswith('_STATUS'):
            pid,code=fields
            status[pid][tag]=int(code)
        elif not tag.startswith('BOARD_STREAM_'):
            diagnostics.append(line)
    process_rows=[]
    with_maps=set().union(*uses.values()) if uses else set()
    with_mem={pid for vmas in mem.values() for pid,_ in vmas}
    for pid,name in sorted(pids.items(),key=lambda x:int(x[0])):
        process_rows.append((pid,name,status[pid].get('EXE_STATUS',''),
                             status[pid].get('MAP_STATUS',''),
                             status[pid].get('SMAPS_STATUS',''),
                             pid in with_maps,pid in with_mem,pid_end.get(pid,'')))
    emit('process-coverage.csv',('pid','comm','exe_status','maps_status','smaps_status','file_backed_maps','rx_file_smaps','present_at_end'),process_rows)

    counts=defaultdict(lambda:[0,0,0,0])
    mapped=set(uses)|set(exeuses)
    records=[]
    extra=[]
    observed_nonelf=(0,0)
    observed_nonregular=(0,0)
    unavailable_pss=unavailable_rss=0

    def proc(names):
        return ' | '.join(f'{pid}:{pids.get(pid,"")}' for pid in sorted(names,key=int))

    fields=('device','inode','object_kind','sha256','verdict','package','source_rpm','cause','archive_path',
            'log_url','cause_evidence','hash_route','observed_paths','mapping_process_count','mapping_processes','exe_processes',
            'rx_pss_kib','rx_rss_kib')
    for key in sorted(mapped|set(mem)):
        kind,digest,route=objs.get(key,('unreadable','',''))
        pss=sum(v[0] for v in mem[key].values())
        rss=sum(v[1] for v in mem[key].values())
        candidates=sorted(paths[key])
        verdict,pkg,source,cause,article,link,proof=('','','','','','','')
        if kind=='elf':
            verdict,pkg,source,cause,article,link,proof=classify(
                canonical,path_evidence,details,installed_packages,candidates,digest)
            counts[verdict]=[a+b for a,b in zip(counts[verdict],(1,len(uses[key]),pss,rss))]
        elif kind=='unreadable':
            unavailable_pss+=pss
            unavailable_rss+=rss
        elif kind=='non-elf':
            observed_nonelf=(observed_nonelf[0]+pss,observed_nonelf[1]+rss)
        elif kind=='non-regular':
            observed_nonregular=(observed_nonregular[0]+pss,observed_nonregular[1]+rss)
        record=(*key,kind,digest,verdict,pkg,source,cause,article,link,proof,route,' | '.join(candidates),
                len(uses[key]),proc(uses[key]),proc(exeuses[key]),pss,rss)
        records.append(record)
        if kind=='elf' and verdict!='LLD':
            extra.append(record)
    emit('runtime-objects.csv',fields,records)
    emit('runtime-outside-lld.csv',fields,extra)
    emit('runtime-verdicts.csv',('verdict','unique_objects','process_object_pairs','rx_pss_kib','rx_rss_kib'),
         [(k,*counts[k]) for k in ('LLD','LLD-OTHER','NOT-LLD','UNKNOWN','prebuilt')])
    (OUT/'runtime-diagnostics.txt').write_text('\n'.join(diagnostics)+('\n' if diagnostics else ''))
    bad_maps=[dict(pid=pid,comm=name,present_at_end=pid_end.get(pid,'')) for pid,name,_,maps,*_ in process_rows if maps!=0]
    bad_smaps=[dict(pid=pid,comm=name,present_at_end=pid_end.get(pid,'')) for pid,name,_,_,smaps,*_ in process_rows if smaps!=0]
    STATS['runtime']=dict(enumerated_pids=len(pids),collector_pid=collector,exe_read_pids=sum(s.get('EXE_STATUS')==0 for s in status.values()),
                          maps_opened_pids=sum(s.get('MAP_STATUS')==0 for s in status.values()),
                          smaps_opened_pids=sum(s.get('SMAPS_STATUS')==0 for s in status.values()),
                          pids_with_file_backed_maps=len(with_maps),pids_with_rx_smaps=len(with_mem),
                          unreadable_maps=bad_maps,unreadable_smaps=bad_smaps,
                          all_potential_objects=len(records),object_types=dict(Counter(r[2] for r in records)),
                          unavailable_rx_pss_kib=unavailable_pss,unavailable_rx_rss_kib=unavailable_rss,
                          non_elf_rx_pss_kib=observed_nonelf[0],non_elf_rx_rss_kib=observed_nonelf[1],
                          non_regular_rx_pss_kib=observed_nonregular[0],non_regular_rx_rss_kib=observed_nonregular[1],
                          counts={k:dict(zip(('unique','process_object_pairs','rx_pss_kib','rx_rss_kib'),v)) for k,v in counts.items()})


def check_smoke(core):
    def visible_errors(lines):
        return [line for line in lines if line.strip() and not line.startswith('-- ')]
    journal=visible_errors(core['journal-errors'][1])
    dmesg=[CSI.sub('',line) for line in core['dmesg-raw'][1]]
    errors=[line for line in dmesg if (m:=re.match(r'^<(\d+)>',line)) and int(m[1])%8<=3]
    hits=[]
    counts=Counter()
    for source,lines in [('journal',core['journal-keywords'][1]),('dmesg',dmesg)]:
        for line in lines:
            found=[word for word in SMOKE_WORDS if word.lower() in line.lower()]
            if found:
                for word in found:
                    counts[source,word]+=1
                hits.append((source,' | '.join(found),line))
    emit('smoke-keywords.csv',('stream','matched_terms','exact_line'),hits)
    emit('smoke-keyword-counts.csv',('stream','term','count'),
         [(source,word,counts[source,word]) for source in ('journal','dmesg') for word in SMOKE_WORDS])
    (OUT/'dmesg-errors.txt').write_text('\n'.join(errors)+('\n' if errors else ''))
    (OUT/'journal-errors.txt').write_text('\n'.join(core['journal-errors'][1])+'\n')
    statuses={k:v[0] for k,v in core.items()}
    failed={k:sum(bool(re.search(r'\bloaded\s+failed\s+failed\b',line)) for line in core[k][1])
            for k in ('systemctl-failed','systemctl-state-failed')}
    STATS['smoke']=dict(command_status=statuses,failed_unit_rows=failed,journal_error_lines=len(journal),
                        dmesg_error_records=len(errors),dmesg_numbered_records=sum(bool(re.match(r'^<\d+>',l)) for l in dmesg),
                        keyword_counts={source:{word:counts[source,word] for word in SMOKE_WORDS} for source in ('journal','dmesg')},
                        keyword_lines=len(hits),boot_time=core['boot-time'][1],blame=core['boot-blame-20'][1])


def main():
    OUT.mkdir(exist_ok=True)
    core=groups('core.txt')
    smk=groups('smoke.txt')
    canon=aliases(core)
    elfs=inventory()
    images=rows(REFERENCE/'files.csv')
    exceptions=rows(REFERENCE/'exception-instances.csv')
    assert len(images)==3288
    rpm_counts(core)
    compare_elfs(elfs,images,canon)
    module_evidence(core,images,exceptions,elfs,canon)
    runtime(images,exceptions,canon)
    check_smoke(smk)
    boot=core['boot-id'][1][0]
    assert all(f'BOOT_ID={boot}' in (EVIDENCE/k).read_text()
               for k in ('before-root-on.txt','after-root-on.txt','after-root-off.txt'))
    STATS['boot_id']=boot
    STATS['kernel_config_capture']=core['kernel-config'][1]
    (OUT/'summary.json').write_text(json.dumps(STATS,indent=2)+'\n')


if __name__=='__main__':
    main()
