// The mock call on Michael's phone. Safari turns his speech into text, the buyer on his Mac answers, and the phone plays the voice.
// They take turns: the phone listens only when the buyer is quiet, so it never hears itself.
(function(){
 const post=async(path,data)=>{const r=await fetch('/trades/mock/'+path,{method:'POST',headers:{'Content-Type':'application/json','X-CSRF-Token':document.querySelector('meta[name=csrf]').content},body:JSON.stringify(data)});const b=await r.json().catch(()=>null);if(!r.ok)throw Error(typeof b==='string'?b:b&&b.error||'That did not work. Try again.');return b}
 async function ask(op,data,limit=60){
  const {id}=await post('ask',{op,data}),end=Date.now()+limit*1000
  while(Date.now()<end){const r=await fetch('/trades/mock/answer/'+id);if(!r.ok)throw Error('Lost the call. Try again.');const b=await r.json();if(b.done){if(b.error)throw Error(b.error);return b}}
  throw Error('Your Mac did not answer. Make sure it is on and online.')
 }
 // Raw 24 kHz sound from the Mac, wrapped as a WAV file. An audio tag plays even with the phone on silent.
 function wav(b64){
  const raw=atob(b64||''),n=raw.length&~1,out=new Uint8Array(44+n),v=new DataView(out.buffer),w=(o,t)=>[...t].forEach((c,i)=>out[o+i]=c.charCodeAt(0))
  w(0,'RIFF');v.setUint32(4,36+n,true);w(8,'WAVEfmt ');v.setUint32(16,16,true);v.setUint16(20,1,true);v.setUint16(22,1,true);v.setUint32(24,24000,true);v.setUint32(28,48000,true);v.setUint16(32,2,true);v.setUint16(34,16,true);w(36,'data');v.setUint32(40,n,true)
  for(let i=0;i<n;i++)out[44+i]=raw.charCodeAt(i);return new Blob([out],{type:'audio/wav'})
 }
 const sentences=t=>(t.match(/[^.?!]+(?:[.?!]+(?=\s|$)|[.?!]|$)+/g)||[]).map(x=>x.trim()).filter(Boolean)
 // show({status,line,listening,talk,error,began}) redraws the screen.
 function begin(lead,show){
  const Rec=window.SpeechRecognition||window.webkitSpeechRecognition,audio=new Audio(),session={id:crypto.randomUUID(),turns:[],startedAt:new Date().toISOString()}
  let id='',over=false,rec=null,heard='',partial='',timer=0,mine=false,url='',wake=null
  const add=(role,text)=>session.turns.push({id:crypto.randomUUID(),role,text,at:new Date().toISOString()})
  const play=b64=>new Promise(ok=>{if(over||!b64)return ok();if(url)URL.revokeObjectURL(url);url=URL.createObjectURL(wav(b64));audio.src=url;audio.onended=audio.onerror=()=>ok();audio.play().catch(()=>ok())})
  const deaf=()=>{const r=rec;rec=null;try{r&&r.abort()}catch(e){}}
  function listen(){
   if(over||!mine||rec)return
   const r=rec=new Rec();r.lang='en-US';r.continuous=true;r.interimResults=true
   r.onstart=()=>{if(rec===r&&mine)show({status:'Your turn, talk',talk:false})}
   r.onresult=e=>{if(rec!==r)return;partial='';for(let i=e.resultIndex;i<e.results.length;i++){const t=e.results[i][0].transcript;if(e.results[i].isFinal)heard+=' '+t;else partial+=' '+t}
    if((heard+partial).trim()){clearTimeout(timer);timer=setTimeout(answer,1100)}}
   r.onerror=e=>{if(rec===r&&!['no-speech','aborted'].includes(e.error)){rec=null;show({status:'Tap Talk, then speak',talk:true,error:e.error==='not-allowed'?'Allow the microphone and speech recognition for this page.':''})}}
   r.onend=()=>{if(rec!==r)return;rec=null;heard+=' '+partial;partial='';if(!heard.trim())setTimeout(listen,150)}
   try{r.start()}catch(e){rec=null;show({status:'Tap Talk, then speak',talk:true})}
  }
  const turn=()=>{if(over)return;mine=true;heard=partial='';show({status:'Your turn, talk',talk:true});listen()}
  async function answer(){
   const text=(heard+' '+partial).replace(/\s+/g,' ').trim();if(!text||!mine||over)return
   mine=false;deaf();add('user',text);show({status:'Thinking',talk:false,error:''})
   try{
    const r=await ask('talk',{id,turns:session.turns});if(over)return
    add('assistant',r.text);show({status:'Talking',line:r.text})
    // The rest is made while the first sentence plays, one sentence ahead.
    const more=r.more?ask('rest',{id}).then(x=>x.text||'',()=>''):Promise.resolve('')
    let first=play(r.audio);const rest=await more;if(over)return
    if(rest){session.turns[session.turns.length-1].text+=' '+rest;show({line:r.text+' '+rest})}
    const say=t=>t?ask('say',{id,text:t}).then(x=>x.audio,()=>''):Promise.resolve('')
    const parts=sentences(rest);let next=say(parts[0]);await first
    for(let i=0;i<parts.length&&!over;i++){const a=await next;next=say(parts[i+1]);await play(a)}
    turn()
   }catch(e){if(!over){session.turns.pop();show({error:e.message});turn()}}
  }
  async function start(){
   if(!Rec)throw Error('Open this page in Safari to do a mock call.')
   // Both of these need the tap itself: permission to listen, and permission to play sound later.
   audio.setAttribute('playsinline','');audio.src=URL.createObjectURL(wav('AAAA'.repeat(400)));audio.play().catch(()=>{})
   await new Promise(ok=>{const r=new Rec(),t=setTimeout(ok,15000),end=()=>{clearTimeout(t);ok()};r.onstart=()=>setTimeout(()=>{try{r.abort()}catch(e){}},200);r.onend=r.onerror=end;try{r.start()}catch(e){end()}})
   if(over)return;show({status:'Calling'})
   try{wake=await navigator.wakeLock.request('screen')}catch(e){}
   const r=await ask('start',{lead,mood:'cautious'});id=r.id;if(over){ask('hang',{id}).catch(()=>{});return}
   session.startedAt=new Date().toISOString();add('assistant','Hello?');show({status:'Talking',line:'Hello?',began:Date.now()});await play(r.audio);turn()
  }
  function stop(){if(over)return;over=true;mine=false;clearTimeout(timer);deaf();audio.pause();try{wake&&wake.release()}catch(e){}if(id)ask('hang',{id}).catch(()=>{});return session}
  return {start,stop,talk:()=>{if(mine&&!rec)listen()},session}
 }
 window.mockCall={begin,ask,pair:key=>post('pair',{key}),ready:()=>fetch('/trades/mock/ready').then(r=>r.json())}
})()
