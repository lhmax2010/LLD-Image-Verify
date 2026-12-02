#!/usr/bin/env python3
"""Extract the board's comparison baseline from the published archive commit."""
import csv
import gzip
import hashlib
import io
import json
from pathlib import Path
import subprocess
from urllib.parse import urljoin
import xml.etree.ElementTree as ET

ROOT=Path(__file__).resolve().parents[1]
AUDIT=ROOT.parent
WORKSPACE=AUDIT.parent.parent
REFERENCE=ROOT/'reference'
REPO=WORKSPACE/'LLD-Image-Verify'
COMMIT='6d478e21f77d8ec2b5ea9bfb73380a5bf417f263'
RESULT='results/2026-12-01-qb-1244989/'
PREVIOUS_RESULT='results/2026-11-30-unified-074219/'
PREVIOUS_COMMIT='d0ec30e3665c7421d3c0eb05f1c1d1f719e9c535'
SNAP='tizen-unified-toolchain_20261201.085118'
HEADED='tizen-headed-armv7l'
BOOT='tizen-boot-armv7l-rpi'
ROOTS=(
 'https://download.tizen.org/RBS/TIZEN/Tizen/Tizen-Unified-Toolchain/'+SNAP,
 'https://download.tizen.org/snapshots/TIZEN/Tizen/Tizen-Base-Toolchain/tizen-base-toolchain_20261127.122133',
)


def git_file(revision,path):
    return subprocess.check_output(['git','-C',str(REPO),'show',revision+':'+path])


def cached(url):
    filename=hashlib.sha1(url.encode()).hexdigest()[:16]+'-'+Path(url).name[-80:]
    return AUDIT/'scratch/work/cache'/filename


def repo_epoch(root,targets):
    repomd_url=root+'/repos/standard/packages/repodata/repomd.xml'
    repomd=ET.parse(cached(repomd_url))
    row=repomd.find("{*}data[@type='primary']")
    md_url=urljoin(root+'/repos/standard/packages/',row.find('{*}location').get('href'))
    c=row.find('{*}checksum')
    metadata=cached(md_url)
    raw=metadata.read_bytes()
    assert hashlib.new(c.get('type'),raw).hexdigest()==c.text
    records=[]
    for p in ET.fromstring(gzip.decompress(raw)).findall('{*}package'):
        name=p.findtext('{*}name')
        arch=p.findtext('{*}arch')
        v=p.find('{*}version')
        key=(name+'.'+arch, v.get('ver')+'-'+v.get('rel'), v.get('vcs'))
        if key in targets:
            records.append((*key,int(v.get('epoch','0')),root.rsplit('/',1)[-1],md_url,c.text))
    return records


def main():
    REFERENCE.mkdir(exist_ok=True)
    pkg=git_file(COMMIT,RESULT+f'evidence/new/{HEADED}/packages')
    (REFERENCE/'headed.packages').write_bytes(pkg)
    fields=[tuple(l.split()[:3]) for l in pkg.decode().splitlines()]
    targets={r for r in fields if len(r)==3}
    records=[r for root in ROOTS for r in repo_epoch(root,targets)]
    with (REFERENCE/'published-epochs.csv').open('w',newline='') as f:
        writer=csv.writer(f)
        writer.writerow(('name_arch','version_release','vcs','epoch','snapshot','primary_url','primary_checksum'))
        writer.writerows(sorted(records))
    for src,out in [('out/combined/files.csv','files.csv'),('out/exception-instances.csv','exception-instances.csv')]:
        raw=gzip.decompress(git_file(COMMIT,RESULT+src+'.gz')).decode()
        assert (AUDIT/src).read_bytes()==raw.encode(),src
        records=csv.DictReader(io.StringIO(raw))
        with (REFERENCE/out).open('w',newline='') as stream:
            writer=csv.DictWriter(stream,fieldnames=records.fieldnames)
            writer.writeheader()
            writer.writerows(r for r in records if r['image'] in {SNAP+'_'+HEADED,SNAP+'_'+BOOT})
    (REFERENCE/'qb1243921-board-summary.json').write_bytes(git_file(PREVIOUS_COMMIT,PREVIOUS_RESULT+'board/summary.json'))
    (REFERENCE/'publication.json').write_text(json.dumps(
        dict(repository='lhmax2010/LLD-Image-Verify',commit=COMMIT,result=RESULT,comparison_commit=PREVIOUS_COMMIT,
             profiles=[HEADED,BOOT]),indent=2)+'\n')
    print(f'{len(targets)} profile package rows and {len({r[:3] for r in records_epochs()})} exact NEVR plus VCS epoch receipts.')


def records_epochs():
    with (REFERENCE/'published-epochs.csv').open(newline='') as f:
        reader=csv.reader(f)
        next(reader)
        return [tuple(r) for r in reader]


if __name__=='__main__':
    main()
