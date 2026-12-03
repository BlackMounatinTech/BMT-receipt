#!/usr/bin/env python3
"""Bounded native-browser recruiting runs on Michael's awake, signed-in Mac."""
import fcntl
import json
import os
import signal
import subprocess
import sys
import time
from pathlib import Path

try:
    from .client import action
except ImportError:
    from client import action

ROOT=Path(__file__).resolve().parent
LOCAL=Path.home()/'.config/bmt-setter-recruiting'


def codex_path():
    sys.path.insert(0,str(ROOT.parent/'outreach_worker'))
    from cli import resolve
    config=json.loads((Path.home()/'.config/bmt-outreach-system/config.json').read_text())
    return resolve(config)


def keep_alive(process,prompt,run_id,timeout):
    deadline=time.monotonic()+timeout;data=prompt.encode()
    while True:
        remaining=deadline-time.monotonic()
        if remaining<=0:raise subprocess.TimeoutExpired(process.args,timeout)
        try:process.communicate(data,timeout=min(60,remaining));return
        except subprocess.TimeoutExpired:
            data=None
            if time.monotonic()>=deadline:raise
            try:action({'op':'heartbeat','run_id':run_id,'state':'AI recruiting worker checking candidate conversations'})
            except Exception:pass


def tick():
    LOCAL.mkdir(parents=True,exist_ok=True);os.chmod(LOCAL,0o700)
    # Share the same browser lock as the existing contractor-outreach worker.
    with (LOCAL.parent/'bmt-browser-worker.lock').open('w') as lock:
        try:fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
        except BlockingIOError:return
        status=action({'op':'heartbeat','state':'Mac recruiting worker connected'})
        if status.get('enabled') is False:return
        claim=action({'op':'claim'})
        run_id=claim.get('run_id') or claim.get('run')
        if not run_id:return
        folder=LOCAL/'runs'/run_id;folder.mkdir(parents=True,exist_ok=True);os.chmod(folder,0o700)
        prompt=(ROOT/'workflow.txt').read_text()
        for key,value in {'{{RUN_ID}}':run_id,'{{CLIENT}}':str(ROOT/'client.py'),'{{RUN_DIR}}':str(folder),
                          '{{WORK_MINUTES}}':str(claim.get('work_minutes',10)),'{{INTRO_LIMIT}}':str(claim.get('intro_limit',0))}.items():prompt=prompt.replace(key,value)
        (folder/'prompt.txt').write_text(prompt)
        command=[codex_path(),'-a','never','-c','mcp_servers.playwright.enabled=false','-c','mcp_servers.mobile-next.enabled=false',
                 'exec','--ephemeral','--json','-s','danger-full-access','--skip-git-repo-check','-C',str(ROOT),'-o',str(folder/'summary.txt'),'-']
        summary='Recruiting run ended without a verified summary.'
        try:
            with (folder/'events.jsonl').open('w') as log:
                os.chmod(folder/'events.jsonl',0o600)
                process=subprocess.Popen(command,stdin=subprocess.PIPE,stdout=log,stderr=subprocess.STDOUT,start_new_session=True)
                try:keep_alive(process,prompt,run_id,claim.get('timeout_seconds',720))
                except subprocess.TimeoutExpired:
                    os.killpg(process.pid,signal.SIGTERM)
                    try:process.wait(timeout=10)
                    except subprocess.TimeoutExpired:os.killpg(process.pid,signal.SIGKILL);process.wait()
                    summary='Recruiting run reached its time limit. Review any unresolved delivery before continuing.'
                if (folder/'summary.txt').exists():summary=(folder/'summary.txt').read_text().strip()[-5000:] or summary
                if process.returncode:
                    action({'op':'attention','run_id':run_id,'reason':'AI recruiting run stopped unexpectedly; inspect its last delivery state.'})
        except Exception as error:
            summary='Recruiting worker stopped: '+str(error)
            try:action({'op':'attention','run_id':run_id,'reason':summary[:500]})
            except Exception:pass
        finally:
            try:action({'op':'finish','run_id':run_id,'summary':summary})
            except Exception:pass


if __name__=='__main__':
    while True:
        try:tick()
        except Exception as error:print(time.strftime('%Y-%m-%d %H:%M:%S')+' recruiting worker: '+str(error),file=sys.stderr,flush=True)
        if '--daemon' not in sys.argv:break
        time.sleep(60)
