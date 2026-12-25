;(()=>{
 const desk=$('#desk'), notice=$('#notice'), filter=$('#kindFilter'), status=$('#statusDesk'), search=$('#searchDesk')
 let run='',actions=false,records=[],fields=[],visible=[],sort='',dir=1,seq=0
 const api=(data,path='/reports')=>post(path,data)
 const stamp=s=>new Date(s).toLocaleString('en-CA',{timeZone:'America/Creston',dateStyle:'medium',timeStyle:'short'})
 function el(parent,tag,text,click){
  const e=document.createElement(tag);e.textContent=text;parent.append(e)
  if(click)e.onclick=click
  return e
 }
 function card(title,value){
  let e=el($('#metrics'),'div','')
  el(e,'strong',value);el(e,'span',title)
 }
 function summary(r){
  const s=r.stats,m=r.meta,total=Object.values(s).reduce((a,b)=>a+b,0),approved=(s.Verified||0)+(s.Recorded||0)
  return {Session:r.id,Started:stamp(m.started),Type:m.kind,Method:m.method,Platform:m.platform||'Mixed',Minutes:+m.minutes,
   'Verified leads/h':m.kind==='Qualification'?(approved*60/m.minutes).toFixed(2):'—',Rows:total,Verified:approved,Pending:s.Pending||0,Held:s.Held||0,Rejected:s.Rejected||0,Recorded:s.Recorded||0,Model:m.model,Prompt:m.prompt,Search:m.search||'',Research:+m.research||0,Night:m.night_start||'',Cycle:r.cycle||'Standalone'}
 }
 async function load(reset=true){
  const turn=++seq
  notice.textContent='Loading…'
  if(reset){search.value=status.value=sort='';dir=1}
  try{
   const shifts=!run&&!actions?await api({op:'history'},'/night'):[]
   const list=run?[await api({op:'read',id:run})]:await api({op:'list'})
   if(turn!==seq)return
   const chosen=list.filter(x=>run||!filter.value||x.meta.kind===filter.value)
   const ctx=$('#context')
   ctx.replaceChildren();$('#metrics').replaceChildren()
   if(!run&&!actions){
    records=chosen.map(summary)
    const q=records.filter(x=>x.Type==='Qualification'), mins=filter.value&&filter.value!=='Qualification'?0:q.filter(x=>!x.Night).reduce((n,x)=>n+x.Minutes,0)+shifts.reduce((n,s)=>n+Math.max(0,(Date.parse(s.finished||new Date().toISOString())-Date.parse(s.started))/60000),0)
    const sum=(a,k)=>a.reduce((n,x)=>n+x[k],0)
    card('Verified leads / hour',mins?(60*sum(q,'Verified')/mins).toFixed(2):'—')
    card('Qualification hours',(mins/60).toFixed(2));card('Awaiting review',sum(records,'Pending'));card('Actions recorded',sum(records,'Recorded'))
    ctx.textContent='Rates include pending reviews. Night totals use elapsed switch time including idle periods. Session rows show active processing time.'
    if(shifts.length&&(!filter.value||filter.value==='Qualification')){
     const detail=el(ctx,'details','');el(detail,'summary','Night history · '+shifts.length+' runs')
     for(const s of shifts){
      const batches=q.filter(x=>x.Night===s.started),v=sum(batches,'Verified')
      const hrs=Math.max(0,((s.finished?Date.parse(s.finished):Date.now())-Date.parse(s.started))/3600000)
      el(detail,'div',s.mode+' · '+stamp(s.started)+' → '+(s.finished?stamp(s.finished):'Running')+' · '+hrs.toFixed(2)+' h · '+sum(batches,'Rows')+' new records · '+sum(batches,'Research')+' research flags · '+v+' verified · '+(hrs?v/hrs:0).toFixed(2)+' verified/h')
     }
    }
   }else{
    const reports=run?chosen:await Promise.all(chosen.filter(x=>x.stats.Recorded||x.stats.Verified||x.stats.Rejected||x.stats.Held).map(x=>api({op:'read',id:x.id})))
    if(turn!==seq)return
    if(actions){
     records=reports.flatMap(x=>x.rows.flatMap(y=>y.events.map(e=>({Session:x.id,Name:y.finding.name,Status:e.decision,Time:stamp(e.stamp),Reason:e.note,'Message ID':e.proof,Message:e.message?.body||'',Lead:e.lead}))))
     card('Review events',records.length);card('Confirmed actions',records.filter(x=>x.Status==='Recorded').length)
    }else{
     const x=reports[0],m=x.meta,n=x.rows.length,count=s=>x.rows.filter(y=>y.status===s).length
     const v=count('Verified')+count('Recorded'),raw=x.rows.filter(y=>!y.reason).length
     if(m.kind==='Qualification'){
      card('Verified leads / hour',(60*v/m.minutes).toFixed(2));card('Candidates / hour',(60*raw/m.minutes).toFixed(2))
      card('Verified / screened',v+' / '+n);card('Pending review',count('Pending'));if(m.night_start)card('Research flags',m.research)
     }else{
      card('Rows / hour',(60*n/m.minutes).toFixed(1));card('Pending',count('Pending'))
      if(m.snapshot==='yes'){card('CRM threads',n);card('Native inboxes checked',0);card('Awaiting review',m.awaiting||0)}else if(m.kind==='Check')card('Opened / scope',x.rows.filter(y=>y.finding.coverage==='opened').length+' / '+n)
     }
     card('Recorded actions',count('Recorded'))
     if(m.snapshot==='yes')el(ctx,'div',m.summary||'CRM only. Native inboxes unchecked.')
     el(ctx,'b',m.kind+' · '+m.method+' · '+m.minutes+' min · '+stamp(m.started)+' MST')
     const info=el(ctx,'details','');el(info,'summary','Session details and audit')
     for(const [k,v] of Object.entries({...m,session:x.id,cycle:x.cycle||'Standalone'}))el(info,'div',k+' · '+v)
     el(ctx,'button','Copy Codex review brief',async()=>{
      await navigator.clipboard.writeText('Read the BMT handoff first. Review Astra report '+x.id+' using python3 "BMT Trades CRM/astra_bridge.py" read '+x.id+'. Inspect original evidence and history, verify or hold each pending row and explain the decision. No sending or browser automation authorized by this brief.')
      notice.textContent='Review brief copied.'
     })
     if(m.gap_summary)el(ctx,'div','Gaps · '+m.gap_summary)
     records=x.rows.map(y=>({Name:y.finding.name,Status:y.status,...(m.prompt==='ig-native-v2'?{coverage:y.finding.coverage,step:y.finding.step,notes:y.finding.notes,observations:y.finding.observations,remedy:y.finding.remedy}:{}),Review:y.events.map(e=>stamp(e.stamp)+' '+e.decision+' · '+e.note+(e.message?' · '+e.message.body:'')).join('\n'),Hold:y.reason,...y.finding,Lead:y.lead,Row:y.n,_row:y}))
    }
   }
   fields=[...new Set(records.flatMap(x=>Object.keys(x)))].filter(k=>k!=='_row'&&k!=='name')
   notice.textContent=records.length?'':'No rows yet. Start a report with /bmt in Astra Local.'
   draw()
  }catch(e){notice.textContent='Could not refresh reports. '+e.message}
 }
 async function decide(y,decision,msg,evidence){
  const note=prompt('What evidence supports this decision? Include the next step.')
  if(!note?.trim())return
  if(decision==='Verified'&&!confirm('Reviewed original evidence, current playbook, profile, exclusions, duplicates and conversation history? This does not send.'))return
  if(msg&&!confirm('Confirm exact verified CRM action for this row?\n'+msg.body))return
  try{
   await api({op:'review',id:run,n:y.n,version:y.events.length,decision,note,evidence,audit:true,proof:msg?.id,body:msg?.body})
   await load(false)
  }catch(e){notice.textContent='Decision unsaved or uncertain. Refresh and verify before retrying.'}
 }
 function draw(){
  const h=$('#heads'),body=$('#cells')
  h.replaceChildren();body.replaceChildren()
  const tr=el(h,'tr','')
  for(const f of fields)el(tr,'th',f+(sort===f?(dir>0?' ↑':' ↓'):''),()=>{dir=sort===f?-dir:1;sort=f;draw()})
  visible=records.filter(x=>(!status.value||x.Status===status.value||(!x.Status&&x[status.value]>0))&&fields.some(f=>String(x[f]??'').toLowerCase().includes(search.value.toLowerCase())))
  if(sort)visible.sort((a,b)=>dir*String(a[sort]??'').localeCompare(String(b[sort]??''),undefined,{numeric:true}))
  $('#countDesk').textContent=visible.length+' / '+records.length+' rows'
  for(const x of visible){
   const tr=el(body,'tr',''),y=x._row
   for(const f of fields){
    const td=el(tr,'td',''),val=String(x[f]??'')
    if(f==='Session')el(td,'button',val,()=>{run=val;actions=false;load()})
    else if(f==='Name'&&x.Lead)el(td,'button',val,()=>{desk.close();id=x.Lead;view='all';target='';$('main').classList.add('open');render()})
    else if(f==='Review'&&y){
     td.className='log';td.textContent=val
     if(y.status!=='Recorded'){
      const buttons=el(td,'div','')
      for(const d of ['Verified','Held','Rejected'])if(d!==y.status&&!(d==='Verified'&&y.reason&&y.reason!=='Model hold'))el(buttons,'button',d,()=>decide(y,d))
      if(!y.lead&&y.reason&&!['Model hold','Repeated profile','Existing CRM identity','Excluded or previous contact','Regional review required'].includes(y.reason)){
       const box=el(td,'details','');el(box,'summary','Add verified evidence')
       const inputs={}
       for(const k of ['platform','profile','name','country','location','owner','trade','launch','launch_evidence','launch_url','pain','pain_date','source']){
        const label=el(box,'label',k.replaceAll('_',' ')+' ')
        const field=inputs[k]=el(label,'input','')
        if(k==='launch'||k==='pain_date')field.type='date'
        field.value=y.finding[k]||''
        el(box,'br','')
       }
       el(box,'button','Verify with evidence',()=>decide(y,'Verified',null,Object.fromEntries(Object.entries(inputs).map(([k,v])=>[k,v.value]))))
      }
      for(const m of y.options)el(td,'button','Match action · '+m.body.slice(0,70),()=>decide(y,'Recorded',m))
     }
    }else if(/^https:\/\//.test(val)){const a=el(td,'a','Open ↗');a.href=val;a.target='_blank';a.rel='noopener noreferrer'}
    else td.textContent=val
   }
  }
 }
 $('#openDesk').onclick=()=>{desk.showModal();load()}
 $('#exitDesk').onclick=()=>desk.close()
 $('#allRuns').onclick=filter.onchange=()=>{run='';actions=false;load()}
 $('#actionView').onclick=()=>{run='';actions=true;load()}
 $('#syncDesk').onclick=()=>load(false)
 search.oninput=status.onchange=draw
 $('#exportDesk').onclick=()=>{
  const quote=s=>'"'+String(s??'').replace(/^([\s]*[=+@-])/,"'$1").replaceAll('"','""')+'"'
  const data=[fields,...visible.map(x=>fields.map(k=>x[k]))].map(r=>r.map(quote).join(',')).join('\r\n')
  const a=document.createElement('a');a.href=URL.createObjectURL(new Blob(['\ufeff',data],{type:'text/csv'}));a.download=(run||'BMT-reports')+'.csv';a.click();setTimeout(()=>URL.revokeObjectURL(a.href),2000)
 }
})()
;(()=>{
 const toggle=$('#nightSwitch'),state=$('#nightState')
 let last=null,working=false
 async function refresh(op='status'){
  if(working)return
  working=true;toggle.disabled=true
  try{
   const choice=$('#nightMode')
   const mode=choice.value
   const consent=op==='on'&&mode!=='feeds'&&confirm('Allow Astra Local to use Playwright independently for this Night run to read public '+(mode==='x'?'X':'Instagram, X and YouTube comments')+' pages? No signed-in sessions, inbox access or messaging. Collection pauses at login prompts, restrictions or challenges.')
   if(op==='on'&&mode!=='feeds'&&!consent){toggle.disabled=false;return}
   last=await post('/night',{op,changed:last?.changed,mode,public_read_consent:consent})
   choice.disabled=!!last.token
   if(last.token)choice.value=last.mode
   const live=last.heartbeat&&Date.now()-Date.parse(last.heartbeat)<100000
   toggle.textContent=last.token?'☾ Night · ON':'☾ Night · OFF'
   toggle.classList.toggle('primary',!!last.token)
   toggle.setAttribute('aria-checked',String(!!last.token))
   state.textContent=(live?'Mac connected':'Mac offline or not reporting')+' · '+last.detail+(last.heartbeat?' · '+new Date(last.heartbeat).toLocaleTimeString():'')
   toggle.disabled=false
  }catch(e){state.textContent=e.message+' · Refreshing state shortly.'}
  finally{working=false}
 }
 toggle.onclick=()=>refresh(last.token?'off':'on')
 $('#openDesk').addEventListener('click',()=>refresh())
 setInterval(()=>{if($('#desk').open)refresh()},8000)
})()
