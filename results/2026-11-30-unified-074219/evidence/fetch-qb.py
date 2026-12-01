import argparse
from concurrent.futures import ThreadPoolExecutor
import json
from pathlib import Path
import re
from urllib.parse import urljoin, urlsplit
import requests
from bs4 import BeautifulSoup

host = 'quickbuild.tizen.org'
state = Path('/home/linhao/.qb_session/state.json')
cookies = [c for c in json.loads(state.read_text())['cookies'] if c['domain'].lstrip('.') == host]

def session():
    s = requests.Session()
    for c in cookies:
        s.cookies.set(c['name'],c['value'],domain=c['domain'],path=c['path'])
    return s

def scrub(s):
    s=re.sub(r'-----BEGIN [^\r\n]*PRIVATE KEY-----.*?-----END [^\r\n]*PRIVATE KEY-----','[redacted key]',s,flags=re.S)
    s=re.sub(r'(https?://)[^\s/@]+:[^\s/@]+@',r'\1[redacted]@',s)
    return '\n'.join('[redacted credential-labelled line]' if re.search(r'password|passwd|credential|authorization:|cookie:|access[_-]?token|refresh[_-]?token|secret[_-]?key',line,re.I) else line for line in s.splitlines())

def fetch(job):
    build, kind = job
    s=session()
    u=f'https://{host}/build/{build}'+('/'+kind if kind else '')
    r=s.get(u,timeout=24,allow_redirects=False)
    if r.status_code!=200:
        print(build,kind or 'overview',r.status_code,flush=True)
        return
    dom=BeautifulSoup(r.content,'html.parser')
    dest=Path(__file__).parent/str(build)
    dest.mkdir(exist_ok=True)
    if kind=='log':
        a=dom.select_one('a[title="Save full log as text file"]')
        if a:
            local=u
            url=urljoin(local,a['href'])
            assert urlsplit(url).hostname==host
            f=s.get(url,timeout=45,allow_redirects=False)
            print(build,'full-log',f.status_code,len(f.content),flush=True)
            if f.ok: (dest/'full-log.txt').write_text(scrub(f.text)+'\n')
    links=[(a.get_text(' ',strip=True),urljoin(u,a['href'])) for a in dom.select('a[href]') if re.match(r'^/(build|configuration|download|rest)/',a['href']) and not re.search(r'logout|token=',a['href'],re.I)]
    name=kind or 'overview'
    (dest/f'{name}-links.json').write_text(scrub(json.dumps(links,indent=2))+'\n')
    (dest/f'{name}.txt').write_text(scrub(dom.body.get_text(' ',strip=True))+'\n')
    print(build,name,r.status_code,len(r.content),flush=True)

if __name__=='__main__':
    p=argparse.ArgumentParser()
    p.add_argument('builds', nargs='+', type=int)
    args=p.parse_args()
    with ThreadPoolExecutor(max_workers=6) as executor:
        list(executor.map(fetch,[(i,k) for i in args.builds for k in ('','log','gbs_reports')]))
