// Reports: a few numbers to read at a glance. Every number is counted from the CRM on this page. YouTube is left out because outreach there is retired.
const reportsPage=(()=>{
 const box=$('#reportsView');let picked='',sig=''
 const onCall=['Booked','Completed','No show','Paid','Helped client','Systems built'],paid=['Paid','Helped client','Systems built']
 function count(){
  const people=rows.filter(r=>ordinary(r)&&r.platform!=='YouTube'&&r.messages.some(m=>m.side==='in'||m.side==='out')),ids=new Set(people.map(r=>r.id))
  const calls=callRecords.filter(c=>ids.has(c.lead)),by=Object.fromEntries(people.map(r=>[r.id,r])),pick=f=>calls.filter(f).map(c=>by[c.lead])
  const replied=people.filter(answered),offered=new Set(calls.map(c=>c.lead)),booked=new Set(pick(c=>onCall.includes(c.stage)).map(r=>r.id)),clients=people.filter(r=>r.client||calls.some(c=>c.lead===r.id&&paid.includes(c.stage)))
  clients.forEach(r=>{offered.add(r.id);booked.add(r.id)})
  const last=r=>r.messages.filter(m=>m.side!=='note').at(-1)
  return {tiles:[
    ['waiting','Need a reply',people.filter(r=>!r.cold&&!r.client&&last(r).side==='in'&&!agentsDesk.settled(r.id))],
    ['offers','Call offers, no answer yet',pick(c=>['Offered','Interested'].includes(c.stage)).filter(r=>!r.client&&!r.cold)],
    ['calls','Calls coming up',pick(c=>c.stage==='Booked'&&Date.parse(c.scheduled)>Date.now())],
    ['clients','Clients',clients]],
   steps:[['Messaged',people.length],['Replied',replied.length],['Offered a call',offered.size],['Booked a call',booked.size],['Became a client',clients.length]],
   places:[...new Set(people.map(r=>r.platform))].map(p=>{const a=people.filter(r=>r.platform===p);return [p,a.filter(answered).length,a.length]}).filter(p=>p[2]>=5).sort((a,b)=>b[1]/b[2]-a[1]/a[2])}
 }
 const bar=(label,pct,value,note)=>'<div class="barRow" title="'+esc(label+': '+value+(note?', '+note:''))+'"><span>'+esc(label)+'</span><div class="track"><i style="width:'+Math.max(pct,pct?.6:0)+'%"></i></div><b>'+esc(value)+'</b><small>'+esc(note)+'</small></div>'
 function draw(){
  const d=count(),s=d.steps,next=JSON.stringify([d.tiles.map(t=>[t[0],t[2].map(r=>r.id)]),s,d.places,picked])
  if(next===sig)return
  sig=next
  const chosen=d.tiles.find(t=>t[0]===picked)
  box.innerHTML='<div class="tiles">'+d.tiles.map(([k,label,list])=>'<button data-tile="'+k+'" class="'+(k===picked?'picked':'')+'" aria-expanded="'+(k===picked)+'"><strong>'+list.length+'</strong><span>'+label+'</span></button>').join('')+'</div>'
   +(chosen?'<div class="names">'+(chosen[2].map(r=>'<button data-open="'+r.id+'">'+esc(r.name)+'</button>').join('')||'<p>Nobody right now.</p>')+'</div>':'')
   +'<section class="plot"><h2>From first message to client</h2>'+s.map(([label,n],i)=>bar(label,s[0][1]?100*n/s[0][1]:0,String(n),label==='Replied'&&n?'About '+Math.round(10*n/s[0][1])+' in 10 reply':'')).join('')+'</section>'
   +'<section class="plot"><h2>Where people reply</h2>'+d.places.map(([p,n,of])=>bar(p,100*n/of,Math.round(100*n/of)+'%',n+' of '+of+' replied')).join('')+'</section>'
 }
 box.onclick=e=>{const b=e.target.closest('button');if(!b)return;if(b.dataset.open)return openChat(b.dataset.open);picked=b.dataset.tile===picked?'':b.dataset.tile;draw()}
 return {show:draw}
})()
