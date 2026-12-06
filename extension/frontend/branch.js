(() => {
  const $=id=>document.getElementById(id);
  const params=new URLSearchParams(location.search), host=params.get('host_run') || '';
  const key='echo.branch.v1.'+JSON.stringify(host);
  const saved=k=>{try{return sessionStorage.getItem(key+k)}catch{return null}};
  const save=(k,v)=>{try{if(v)sessionStorage.setItem(key+k,v);else sessionStorage.removeItem(key+k)}catch{}};
  let role=params.get('role') || saved('.role');
  if(!['resident','teacher'].includes(role))role='resident';
  const ending=$('ending');
  let id=params.get('session') || saved('.id'), version=0, timer=0, loading=false, ended=false;
  function forgetSession(){
    id=null;
    save('.id',null);
    const url=new URL(location.href);
    url.searchParams.delete('session');
    history.replaceState(null,'',url);
  }
  async function sync(){
    if(loading || document.hidden)return;
    loading=true;const token=version;
    try{
      const path='/api/branch/sessions';
      const response=await fetch(id?path+'/'+encodeURIComponent(id)+'?role='+role:path,id?{cache:'no-store'}:{
        method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(host?{host_run:host,role}:{role})});
      if(token!==version)return;
      if(response.status===404 && id){forgetSession();window.screening.clear();throw Error();}
      if(!response.ok)throw Error();
      const v=await response.json();
      if(token!==version || v.role!==role)return;
      if((v.host_run || '')!==host){forgetSession();window.screening.clear();throw Error();}
      id=v.id;save('.id',id);ended=v.finished;
      $('error').hidden=true;$('role').disabled=false;
      if(ended){
        const query=new URLSearchParams({session:id,role});
        if(host)query.set('host_run',host);
        ending.href='./ending.html?'+query;
      }
      window.screening.accept(v);
    }catch{
      if(token===version){$('error').textContent='连接中断，正在重新接入…';$('error').hidden=false;}
    }finally{
      if(token===version){loading=false;clearTimeout(timer);if(!ended&&!document.hidden)timer=setTimeout(sync,1500);}
    }
  }
  $('role').value=role;$('role').disabled=!id;
  $('role').onchange=()=>{
    role=$('role').value;save('.role',role);const url=new URL(location.href);url.searchParams.set('role',role);history.replaceState(null,'',url);
    version++;loading=false;ended=false;clearTimeout(timer);window.screening.clear();sync();
  };
  $('again').onclick=()=>{forgetSession();location.reload();};
  document.addEventListener('visibilitychange',()=>{clearTimeout(timer);if(!document.hidden&&!ended)sync();});
  window.addEventListener('online',()=>{if(!ended)sync();});sync();
})();
