document.querySelector('form').onsubmit=async e=>{
 e.preventDefault()
 try{
 const r=await fetch('/trades/login',{method:'POST',headers:{'Content-Type':'application/json','X-CSRF-Token':document.querySelector('meta[name=csrf]').content},body:JSON.stringify({code:document.querySelector('input[type=password]').value.trim()})})
 if(r.ok)location.reload()
 else document.querySelector('p').textContent=r.status===401?'Check the access code and try again.':'Refresh this page and try again.'
 }catch{document.querySelector('p').textContent='Connection unavailable. Try again.'}
}
