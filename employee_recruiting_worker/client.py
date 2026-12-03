#!/usr/bin/env python3
"""Fixed recruiting API client; credentials remain in the existing private config."""
import http.cookiejar
import json
import re
import sys
from pathlib import Path
from urllib.error import HTTPError
from urllib.parse import urlencode
from urllib.request import Request,build_opener,HTTPCookieProcessor

CONFIG=Path.home()/'.config/bmt-outreach-system/config.json'


def request(path='/api/employees/recruiting/automation',method='GET',payload=None,owner=False):
    if not re.fullmatch(r'/api/employees(?:/\d+(?:/recruiting(?:/(?:screening|discovery-booking))?)?)?(?:\?.*)?|/api/employees/recruiting/(?:automation|settings|slots)(?:\?.*)?',path):
        raise ValueError('Use a recruiting endpoint.')
    if not owner and method=='PATCH' and isinstance(payload,dict) and any(key in payload for key in ('stage','role')):
        raise ValueError('The recruiting worker cannot change a candidate decision or role.')
    if not owner and method=='POST' and path=='/api/employees' and isinstance(payload,dict):
        if payload.get('role')!='setter' or payload.get('stage')!='Sourced':raise ValueError('Only add sourced setter candidates.')
    config=json.loads(CONFIG.read_text())
    base=config['base_url'].rstrip('/')
    if base!='https://bmt-receipt.onrender.com':raise ValueError('The recruiting worker is restricted to the BMT CRM.')
    opener=build_opener(HTTPCookieProcessor(http.cookiejar.CookieJar()))
    with opener.open(base+'/',timeout=25) as response:page=response.read().decode()
    match=re.search(r'name="csrf" content="([^"]+)"',page)
    if not match:raise ValueError('The CRM is restarting; try again later.')
    body=json.dumps(payload).encode() if payload is not None else None
    headers={'Content-Type':'application/json','X-CSRF-Token':match[1],'X-BMT-Outreach-Key':config['key']}
    if owner:
        headers['X-BMT-Recruiting-Control']=(Path.home()/'.config/bmt-setter-recruiting/owner-key').read_text().strip()
    try:
        with opener.open(Request(base+path,data=body,method=method,headers=headers),timeout=75 if path.endswith('/discovery-booking') else 30) as response:return json.load(response)
    except HTTPError as error:
        try:detail=json.loads(error.read().decode()).get('error','Recruiting request rejected.')
        except (ValueError,UnicodeError):detail='The CRM is temporarily unavailable. Check saved state before retrying a write.'
        raise ValueError(str(detail)) from None


def action(payload,owner=False):return request(method='POST',payload=payload,owner=owner)


if __name__=='__main__':
    try:
        args=sys.argv[1:]
        if not args or args[0]=='snapshot':result=request()
        elif args[0]=='action' and len(args)==2:result=action(json.loads(Path(args[1]).read_text()))
        elif args[0]=='admin-action' and len(args)==2:result=action(json.loads(Path(args[1]).read_text()),owner=True)
        elif args[0]=='candidates' and len(args)==1:result=request('/api/employees')
        elif args[0]=='add' and len(args)==2:result=request('/api/employees','POST',json.loads(Path(args[1]).read_text()))
        elif args[0]=='update' and len(args)==3:result=request('/api/employees/'+str(int(args[1])),'PATCH',json.loads(Path(args[2]).read_text()))
        elif args[0] in ('candidate','workflow') and len(args)==2:
            ident=int(args[1]);result=request(f'/api/employees/{ident}'+('/recruiting' if args[0]=='workflow' else ''))
        elif args[0]=='settings' and len(args)==1:result=request('/api/employees/recruiting/settings')
        elif args[0]=='slots' and len(args)==2:result=request('/api/employees/recruiting/slots?'+urlencode({'date':args[1]}))
        elif args[0] in ('screen','book') and len(args)==3:
            ident=int(args[1]);suffix='screening' if args[0]=='screen' else 'discovery-booking'
            result=request(f'/api/employees/{ident}/recruiting/{suffix}','POST',json.loads(Path(args[2]).read_text()))
        else:raise ValueError('Use snapshot, action FILE, candidates, add FILE, update ID FILE, candidate ID, workflow ID, settings, slots DATE, screen ID FILE, or book ID FILE.')
        print(json.dumps(result,ensure_ascii=False))
    except Exception as error:
        print(json.dumps({'error':str(error)}));raise SystemExit(1)
