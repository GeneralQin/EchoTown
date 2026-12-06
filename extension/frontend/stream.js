(() => {
  const $ = id => document.getElementById(id);
  const list = $('feed-list'), viewport = $('feed-window'), dialog = $('inspector');
  const stageNames = {review:'档案公告', seal:'九点前封存', family:'家属求助'};
  const kinds = {narration:'旁白', dialogue:'对话', thought:'心声'};
  const ns = 'http://www.w3.org/2000/svg';
  let scope = '', rows = [], pos = 0, phase = 'ready', current = null;
  let timer = null, due = 0, remaining = 0, paused = false, finished = false, role = '';
  const node = (tag, cls, text) => Object.assign(document.createElement(tag), {className:cls, textContent:text ?? ''});
  const readTime = text => Math.max(2000, 700 + Array.from(text).length * 95);
  const strikeTime = 680;
  const held = () => paused || dialog.open || document.hidden;
  let machine=null, stationTimer=null, stationDue=0, stationRemaining=0;
  function stopStations(){
    if(stationTimer!==null){
      stationRemaining=Math.max(0,stationDue-performance.now());
      clearTimeout(stationTimer);stationTimer=null;
    }
  }
  function resumeStations(){
    if(!machine || held() || machine.index===3 || stationTimer!==null)return;
    stationDue=performance.now()+stationRemaining;
    stationTimer=setTimeout(()=>{
      stationTimer=null;
      machine.index++;
      paintStation();
      stationRemaining=900;
      resumeStations();
    },stationRemaining);
  }
  function freeze() {
    $('relay-screen').classList.add('hold');
    stopStations();
    if (timer !== null) {
      remaining = Math.max(0, due - performance.now());
      clearTimeout(timer); timer = null;
    }
  }
  function wake() {
    if(held())return;
    $('relay-screen').classList.remove('hold');
    resumeStations();
    if(timer!==null || !scope)return;
    if (phase === 'ready' && pos >= rows.length) {
      if (finished) { $('ending').hidden=false;
        $('progress').textContent='本局放映完毕';
        $('again').hidden=Boolean(new URLSearchParams(location.search).get('host_run'));
      }
      return;
    }
    due = performance.now() + remaining;
    timer = setTimeout(() => { timer=null; remaining=0; step(); },remaining);
  }
  function scrollLatest() { viewport.scrollTop=viewport.scrollHeight; }
  function showScene(stageId) {
    const map=$('branch-town-stage');
    if (map.dataset.stage===stageId && map.dataset.role===role) return;
    map.dataset.stage=stageId; map.dataset.role=role;
    $('stage-title').textContent=stageNames[stageId] || '档案馆支线';
    window.dispatchEvent(new Event('branch-scene-change'));
  }
  const outcomes = {quote:'固定引用',story_variant:'剧情传闻',preserve:'原样转述',omit:'省略细节',drop_hedge:'弱化不确定性',infer:'加入推断',exaggerate:'夸大',taint:'加入评价'};
  const sources = {rules:'规则决策',live:'模型决策',fallback:'模型失败 · 规则回退'};
  const traits = {R:'激进倾向',D:'理性倾向'};
  const pct = n => (100*n).toFixed(1)+'%';
  const signed = n => (n>0?'+':'')+n.toFixed(3);
  let hops = new Map(), decisions = new Map(), beliefs = new Map();
  const inspector = $('inspect-body');
  function detail(title,value){
    if(value == null || value==='')return;
    inspector.append(node('h3','detail-title',title),node('p','detail-value',value));
  }
  function traceButton(label,run){
    const b=node('button','trace-link',label);
    b.type='button'; b.onclick=run; return b;
  }
  function evidenceLink(id){
    const event=rows.slice(0,pos).find(row=>row.id===id);
    if(!event)return;
    inspector.append(traceButton('回看 · '+event.speaker,()=>{
      if(hops.has(id)){inspect(event);return;}
      detail(event.speaker+' · 原始记录',event.text);
      inspector.lastElementChild.scrollIntoView({block:'nearest'});
    }));
  }
  function inspect(line) {
    freeze(); inspector.replaceChildren();
    const hop=hops.get(line.id), d=decisions.get(line.id), ev=line.evidence;
    if(hop){
      $('inspect-title').textContent=outcomes[hop.outcome] || '传递记录';
      detail('上一跳原话 · '+hop.source,hop.original);
      evidenceLink(hop.source_line_id);
      detail(hop.sender+' → '+hop.receiver,hop.retelling);
      detail('措辞变化',ev?.change);
      const personality=hop.inputs?.personality, selection=hop.selection;
      if(personality){
        for(const [key,weight] of Object.entries(personality.trait_weights)){
          detail((traits[key]||key)+' '+key,pct(personality.trait_values[key])+' · 权重 '+signed(weight)+' · 对倍率贡献 '+signed(personality.contributions[key]));
        }
        detail('性格倍率','× '+personality.multiplier.toFixed(3));
      }
      if(selection){
        const label=k=>outcomes[k] || '版本 '+(selection.candidates.indexOf(k)+1);
        detail('候选概率',selection.candidates.map(k=>label(k)+' '+pct(selection.probabilities[k])).join('　'));
        const draw={fixed:'固定引用',uniform_index:'抽中第 '+(selection.roll+1)+' 个版本',cumulative_probability:'抽签值 '+Number(selection.roll).toFixed(4)};
        detail('本次结果',draw[selection.draw_kind]+' · '+label(selection.selected));
      }
    }else if(d){
      $('inspect-title').textContent=d.choice;
      detail(sources[d.source] || '行动记录',d.explanation);
      if(d.source==='fallback')detail('回退原因',d.audit?.model?.reason);
      if(d.source==='live'){
        const stances={trust:'信任',neutral:'中立',suspect:'怀疑'};
        for(const judgment of d.judgments || []){
          const score=Number.isFinite(judgment.score)?' · 评分 '+judgment.score:'';
          detail('模型判断 · '+(stances[judgment.stance] || judgment.stance)+score,judgment.about);
          for(const id of judgment.basis || []){
            const record=beliefs.get(id) || d.audit?.evidence?.find(e=>e.belief_id===id);
            const lineId=record?.line_id ?? id;
            const event=rows.slice(0,pos).find(row=>row.id===lineId);
            detail('判断引用',record?.text || event?.text || id);
            evidenceLink(lineId);
          }
        }
      }
      for(const e of d.audit?.evidence || []){
        detail(({context:'场景证据',cited:'模型引用',known:'角色已知'})[e.usage] || '证据',e.text);
        evidenceLink(e.line_id);
      }
      detail('行动前性格',(d.audit?.trait_keys || []).map(k=>k+' '+pct(d.audit.trait_values[k])).join('　'));
      detail('候选行动',(d.audit?.candidates || []).map(c=>c.label+(Number.isFinite(c.score)?' '+signed(c.score):'')).join('　'));
    }else if(ev){
      $('inspect-title').textContent='传递记录'; detail('上一跳原话',ev.original); detail('本次转述',ev.retelling); detail('措辞变化',ev.change);
    }
    if(!dialog.open)dialog.showModal();
    dialog.scrollTop=0;
  }
  const shortLabels={preserve:'原样',omit:'省略',drop_hedge:'弱化存疑',infer:'推断',exaggerate:'夸大',taint:'加评价'};
  function paintStation(){
    const {index,workbench,hop}=machine;
    [...workbench.querySelectorAll('.station')].forEach((el,i)=>{
      el.dataset.state=i===index?'active':i<index?'done':'pending';
      if(i===index)el.setAttribute('aria-current','step');else el.removeAttribute('aria-current');
    });
    workbench.dataset.step=String(index);
    workbench.querySelector('.station-message').textContent=[
      hop.original,
      Object.keys(hop.inputs.personality.trait_weights).map(k=>(traits[k]||k)+' '+signed(hop.inputs.personality.contributions[k])).join('　'),
      '抽签值 '+hop.selection.roll.toFixed(4)+'　抽中「'+outcomes[hop.outcome]+'」',
      hop.retelling
    ][index];
  }
  function playerRelay(hop,history,screen){
    const p=hop.inputs.personality, sel=hop.selection;
    const bench=node('div','workbench');
    bench.append(node('p','actor-path',hop.source+' → '+hop.sender+' → '+hop.receiver));
    const stations=node('ol','stations');
    for(const label of ['收到原话','性格修正','按概率抽取','传出版本']){
      stations.append(node('li','station',label));
    }
    bench.append(stations,node('p','station-message'));
    const summary=node('p','distribution-head');
    summary.append(node('span','','性格倍率 ×'+p.multiplier.toFixed(3)),node('strong','','本跳失真 '+pct(1-sel.probabilities.preserve)));
    bench.append(summary);
    const dist=node('div','distribution');
    for(const key of sel.candidates){
      const prob=sel.probabilities[key], item=node('div','prob-item');
      if(key===sel.selected)item.classList.add('picked');
      const label=node('span','prob-label',shortLabels[key]||outcomes[key]||key);
      if(key===sel.selected)label.prepend(node('b','pick-mark','✓ '));
      const bar=node('span','prob-bar'),fill=node('i','');
      fill.style.width=pct(prob);bar.append(fill);
      item.append(label,node('span','prob-value',pct(prob)),bar);dist.append(item);
    }
    bench.append(dist);screen.append(bench);
    machine={index:history || matchMedia('(prefers-reduced-motion: reduce)').matches?3:0,workbench:bench,hop};
    paintStation();stationRemaining=900;resumeStations();
  }
  function showRelay(line,history){
    const hop=hops.get(line.id);
    const d=decisions.get(line.id);
    if(!hop && !d)return;
    const screen=$('relay-screen');
    stopStations();machine=null;screen.replaceChildren();
    const open=$('relay-open');
    open.disabled=false; open.onclick=()=>inspect(line);
    $('relay-heading').textContent=hop?'信息传递':'行动依据';
    open.textContent=hop?'查看本跳':'查看证据';
    if(d && !hop){
      screen.append(node('strong','relay-route',d.choice),node('p','relay-metrics',(sources[d.source] || '行动记录')+' · '+d.explanation));
      return;
    }
    if(hop.inputs?.personality && hop.selection?.draw_kind==='cumulative_probability'){
      playerRelay(hop,history,screen);return;
    }
    const track=node('div','relay-track'+(history?'':' moving'));
    for(const [actor,action] of [[hop.source,'来源'],[hop.sender,outcomes[hop.outcome]||'转述'],[hop.receiver,'接收']]){
      const stop=node('div','relay-stop');
      stop.append(node('i','bead'),node('strong','',actor),node('small','',action));
      track.append(stop);
    }
    screen.append(track);
    const compare=node('div',history?'relay-compare':'relay-compare processing');
    for(const [caption,text] of [['听到',hop.original],['传出',hop.retelling]]){
      const p=node('p','');p.append(node('small','',caption),document.createTextNode(text));compare.append(p);
    }
    screen.append(compare);
  }
  function makeHit(text,line) {
    const b=node('button','trace-hit',text); b.type='button'; b.setAttribute('aria-haspopup','dialog');
    b.title='查看这次转述的原话和变化'; b.onclick=()=>inspect(line); return b;
  }
  function finalText(body,line) {
    body.replaceChildren();
    const chars=Array.from(line.text);
    let offset=0;
    for(const s of line.evidence?.spans || []) {
      if (s.start<offset || s.end<=s.start || s.end>chars.length) continue;
      body.append(chars.slice(offset,s.start).join(''),makeHit(chars.slice(s.start,s.end).join(''),line));
      offset=s.end;
    }
    body.append(chars.slice(offset).join(''));
  }
  function previousText(body,ev) {
    // Mark a documented source value where present. For a deletion or addition without a
    // matching value, compare the differing part of the two exact phrasings.
    const text=ev.original;
    const ranges=[];
    for(const diff of ev.diffs || []) {
      if(typeof diff.before!=='string' || !diff.before || diff.before===diff.after) continue;
      const index=text.indexOf(diff.before);
      if(index>=0) ranges.push([index,index+diff.before.length]);
    }
    if(!ranges.length){
      let a=0,b=text.length,c=ev.retelling.length;
      while(a<b && a<c && text[a]===ev.retelling[a])a++;
      while(b>a && c>a && text[b-1]===ev.retelling[c-1]){b--;c--;}
      if(b>a) ranges.push([a,b]);
      else {
        // A pure insertion changes the meaning of its surrounding original clause.
        const prev=text.slice(0,a).match(/[^，。！？；]*[，。！？；]?$/u)?.[0] || '';
        const next=text.slice(a).match(/^[^，。！？；]*/u)?.[0] || '';
        ranges.push(prev.trim() ? [a-prev.length,a] : [a,a+next.length]);
      }
    }
    let at=0;
    for(const [lo,hi] of ranges.sort((a,b)=>a[0]-b[0] || b[1]-a[1])){
      if(lo<at || hi<=lo)continue;
      body.append(text.slice(at,lo),node('span','scratched',text.slice(lo,hi))); at=hi;
    }
    body.append(text.slice(at));
  }
  function cross(body) {
    // Use a separate stroke per wrapped fragment so the X stays on the actual words.
    body.style.position='relative';
    const marks=Array.from(body.querySelectorAll('.scratched'));
    const base=body.getBoundingClientRect(), layer=node('span','cross-layer');
    layer.setAttribute('aria-hidden','true');
    for(const mark of marks){
      mark.classList.add('crossed');
      for(const r of mark.getClientRects()){
        const svg=document.createElementNS(ns,'svg');
        svg.classList.add('stroke'); svg.setAttribute('viewBox','0 0 100 24');svg.setAttribute('preserveAspectRatio','none');
        Object.assign(svg.style,{left:(r.left-base.left)+'px',top:(r.top-base.top)+'px',width:r.width+'px',height:r.height+'px'});
        for(const d of ['M1 3 L99 21','M2 22 L98 2']){
          const path=document.createElementNS(ns,'path');path.setAttribute('pathLength','1');path.setAttribute('d',d);svg.append(path);
        }
        layer.append(svg);
      }
    }
    body.append(layer);
  }
  function add(line,history=false) {
    const li=node('li','feed-item');li.dataset.id=line.id;li.dataset.kind=line.kind;
    const meta=node('div','meta');
    const isChange=Boolean(line.evidence && line.evidence.original!==line.text);
    meta.append(node('strong','',line.speaker),node('small','',kinds[line.kind]));
    const hop=hops.get(line.id), decision=decisions.get(line.id);
    if(hop || decision || isChange){
      const label=hop ? outcomes[hop.outcome] : decision ? sources[decision.source] : '失真';
      meta.append(traceButton(label || '查看记录',()=>inspect(line)));
    }
    showRelay(line,history);
    const words=node('p','words');li.append(meta,words);
    if(isChange && !history){
      previousText(words,line.evidence);
      meta.querySelector('strong').textContent=line.evidence.source || line.speaker;
      meta.querySelector('small').textContent='上一跳原话';
    }
    else finalText(words,line);
    list.append(li); $('empty').hidden=true; showScene(line.stage_id); return {line,words,meta,isChange};
  }
  function remember(id){try{sessionStorage.setItem('echo.screening.v2.'+scope,id);}catch{}}
  function step(){
    if(held())return;
    if(phase==='ready'){
      if(pos>=rows.length){wake();return;}
      current=add(rows[pos++]);
      if(current.isChange){phase='cross';remaining=readTime(current.line.evidence.original);}
      else{phase='rest';remaining=machine?.hop===hops.get(current.line.id) && machine ? Math.max(5100,readTime(current.line.text)) : readTime(current.line.text);remember(current.line.id);}
    }else if(phase==='cross'){
      cross(current.words);phase='replace';remaining=strikeTime;
    }else if(phase==='replace'){
      finalText(current.words,current.line);current.words.classList.add('arrival');
      current.meta.querySelector('strong').textContent=current.line.speaker;
      current.meta.querySelector('small').textContent='转述';phase='rest';
      remaining=machine?.hop===hops.get(current.line.id) && machine ? Math.max(5100,readTime(current.line.text)) : readTime(current.line.text);remember(current.line.id);
    }else{phase='ready';}
    scrollLatest(); wake();
  }
  function clear(){
    freeze();machine=null;scope='';rows=[];pos=0;phase='ready';remaining=0;current=null;finished=false;
    if(dialog.open)dialog.close();$('ending').hidden=true;$('relay-heading').textContent='信息传递';$('relay-screen').replaceChildren(node('p','relay-idle','等待第一条消息传出…'));$('relay-open').disabled=true;list.replaceChildren();$('empty').hidden=false;$('again').hidden=true;$('progress').textContent='';
  }
  function accept(v){
    const key=JSON.stringify([v.id,v.role]);
    const fresh=key!==scope;
    if(fresh){clear();scope=key;role=v.role;}
    rows=[...v.feed].sort((a,b)=>a.seq-b.seq);finished=v.finished;
    hops=new Map((v.lines || []).filter(l=>l.transmission).map(l=>[l.id,l.transmission]));
    beliefs=new Map((v.lens?.belief_records || []).map(e=>[e.belief_id,e]));
    decisions=new Map((v.decisions || []).flatMap(d=>[[d.line_id,d],[d.thought_id,d]]));
    if(fresh){
      let saved=null;try{saved=sessionStorage.getItem('echo.screening.v2.'+scope);}catch{}
      const last=rows.findIndex(line=>line.id===saved);
      while(pos<=last)add(rows[pos++],true);
      if(!pos)showScene(rows[0]?.stage_id || 'review'); else scrollLatest();
    }
    if(!finished || pos<rows.length || phase!=='ready') $('progress').textContent=paused?'已暂停':'自动放映';
    wake();
  }
  $('pause').onclick=()=>{
    paused=!paused;$('pause').setAttribute('aria-pressed',String(paused));
    $('pause').textContent=paused?'继续阅读':'暂停阅读';$('progress').textContent=paused?'已暂停':'自动放映';
    if(paused)freeze();else wake();
  };
  document.addEventListener('visibilitychange',()=>document.hidden?freeze():wake());
  dialog.addEventListener('close',wake);$('close').onclick=()=>dialog.close();
  window.screening={accept,clear};
})();
