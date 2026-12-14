#!/usr/bin/env python3
"""Draft wrapper: deterministic use of the existing release snapshot generator.
Run from a clean full clone of the exact reviewed develop commit.
"""
import argparse, os, re, subprocess
from pathlib import Path
from release_snapshot import snapshot
BASE='e524478a2dce2250aa2f75f5ed43fb936db79081'
def git(*args):
    return subprocess.check_output(['git',*args],text=True,encoding='utf-8').strip()
def main():
    p=argparse.ArgumentParser(); p.add_argument('--source',required=True); p.add_argument('--inventory',required=True,type=Path); a=p.parse_args()
    if not re.fullmatch('[a-f0-9]{40}',a.source) or git('rev-parse','HEAD')!=a.source or git('status','--porcelain'):
        raise SystemExit('Exact clean source required')
    if git('ls-remote','origin','refs/heads/main').split()[0]!=BASE:
        raise SystemExit('Public main advanced; stop')
    date='@'+git('show','-s','--format=%ct',a.source)+' +0000'
    os.environ.update(GIT_AUTHOR_NAME=git('show','-s','--format=%an',a.source),GIT_AUTHOR_EMAIL=git('show','-s','--format=%ae',a.source),GIT_COMMITTER_NAME=git('show','-s','--format=%cn',a.source),GIT_COMMITTER_EMAIL=git('show','-s','--format=%ce',a.source),GIT_AUTHOR_DATE=date,GIT_COMMITTER_DATE=date,GIT_CONFIG_COUNT='2',GIT_CONFIG_KEY_0='commit.gpgsign',GIT_CONFIG_VALUE_0='false',GIT_CONFIG_KEY_1='i18n.commitEncoding',GIT_CONFIG_VALUE_1='UTF-8')
    sha=snapshot(a.source,BASE,'Release PokeMMO Companion 0.9.0 Beta',a.inventory)
    if git('rev-parse',sha+'^')!=BASE or git('show',sha+':RELEASE-SOURCE')!=a.source:
        raise SystemExit('Snapshot provenance mismatch')
    subprocess.run(['git','diff','--exit-code',a.source,sha,'--','companion','ui'],check=True)
    print(sha)
if __name__=='__main__': main()
