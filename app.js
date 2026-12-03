'use strict';
const $=id=>document.getElementById(id), esc=s=>String(s??'').replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
const labels={NEW:'Новая',PREPARATION:'Подготовка',PREPAYMENT_INVOICE:'Счёт',EXECUTING:'В работе',WON:'Успех',LOSE:'Отказ'};
const statusLabels={pending:'Ожидает',sending:'Отправляется',sent:'Отправлена',review:'Проверить вручную'};
let state={deals:[],tasks:[],audit:[],mode:'static'}, staticMode=location.hostname.endsWith('.github.io');
const money=(minor,currency='RUB')=>new Intl.NumberFormat('ru-RU',{maximumFractionDigits:0,style:'currency',currency}).format(minor/100);
const days=d=>Math.max(0,Math.floor((Date.now()-Date.parse(d.modified))/86400000));
function note(s){$('notice').textContent=s;}
async function request(url,body){const res=await fetch(url,body===undefined?{}:{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(body)});if(!res.ok)throw Error('Ошибка операции: '+res.status);return res.json();}
function localRules(){let n=0; for(const d of state.deals.filter(x=>x.semantic==='P'&&x.owner>0)){for(const [rule,title,match] of [['stale','Связаться с клиентом',Date.now()-Date.parse(d.modified)>5*86400000],['high_value','Проверить условия крупной сделки',d.currency==='RUB'&&d.amount_minor>=20000000]])if(match&&!state.tasks.some(t=>t.deal_id===d.id&&t.rule===rule)){state.tasks.push({id:state.tasks.length+1,deal_id:d.id,rule,title,owner:d.owner,status:'pending'});n++;}}return n;}
function localAudit(action,detail){state.audit.unshift({action,detail,at:new Date().toISOString()});}
async function load(){
  if(!staticMode){try{state=await request('/api/state');render();return;}catch(e){if(!location.pathname.endsWith('/index.html'))throw e;staticMode=true;}}
  const rows=await fetch('docs/sample-deals.json').then(r=>{if(!r.ok)throw Error('Не удалось загрузить данные');return r.json();});
  state={mode:'static',deals:rows.map(r=>({id:r.ID,title:r.TITLE,stage:r.STAGE_ID,amount_minor:Number(r.OPPORTUNITY)*100,currency:r.CURRENCY_ID,owner:r.ASSIGNED_BY_ID,modified:r.DATE_MODIFY,semantic:r.STAGE_SEMANTIC_ID})),tasks:[],audit:[]};
  localRules();localAudit('demo','Загружены тестовые данные');render();
}
function render(){
 const d=state.deals,p=d.filter(x=>x.semantic==='P'),w=d.filter(x=>x.semantic==='S'),lost=d.filter(x=>x.semantic==='F'),stale=p.filter(x=>Date.now()-Date.parse(x.modified)>5*86400000).sort((a,b)=>days(b)-days(a));
 $('mode').textContent=state.mode==='live'?'Подключено к CRM':'Демонстрационный режим';
 const amounts={};for(const x of p)amounts[x.currency]=(amounts[x.currency]||0)+x.amount_minor;
 const cards=[['Открытые сделки',p.length,'В активной воронке'],['Потенциал воронки',Object.entries(amounts).map(([c,v])=>money(v,c)).join(' / ')||'0 ₽','Без закрытых сделок'],['Конверсия закрытых',w.length+lost.length?Math.round(100*w.length/(w.length+lost.length))+'%':'—',w.length+' успешных / '+lost.length+' отказов'],['Требуют внимания',stale.length,'Без обновлений > 5 дней']];
 $('metrics').innerHTML=cards.map(([a,b,c])=>'<div class="metric"><small>'+esc(a)+'</small><strong>'+esc(b)+'</strong><small>'+esc(c)+'</small></div>').join('');
 const stages=[...new Set(d.map(x=>x.stage))];
 $('funnel').innerHTML=stages.map(s=>{const n=d.filter(x=>x.stage===s).length;return '<div class="barrow"><span>'+esc(labels[s]||s)+'</span><div class="bar"><i style="width:'+100*n/Math.max(1,d.length)+'%"></i></div><b>'+n+'</b></div>';}).join('');
 $('risks').innerHTML=stale.slice(0,6).map(x=>'<div class="item"><div>'+esc(x.title)+'<small>'+esc(money(x.amount_minor,x.currency))+'</small></div><span class="warn">'+days(x)+' дн.</span></div>').join('')||'Нет просроченных сделок';
 const old=$('stage').value;$('stage').innerHTML='<option value="">Все стадии</option>'+stages.map(s=>'<option value="'+esc(s)+'">'+esc(labels[s]||s)+'</option>').join('');$('stage').value=old;
 renderDeals();$('taskcount').textContent=state.tasks.filter(t=>t.status==='pending').length;
 $('taskrows').innerHTML=state.tasks.map(t=>'<div class="item"><div>'+esc(t.title)+'<small>Сделка #'+esc(t.deal_id)+' · менеджер '+esc(t.owner)+' · '+esc(statusLabels[t.status]||t.status)+'</small></div>'+(t.status==='pending'?'<button data-approve="'+esc(t.id)+'">Подтвердить</button>':'')+'</div>').join('')||'Очередь пуста';
 $('auditrows').innerHTML=state.audit.map(a=>'<div class="item"><div>'+esc(a.action)+'<small>'+esc(a.detail)+'</small></div><small>'+esc(new Date(a.at).toLocaleString('ru-RU'))+'</small></div>').join('')||'Нет событий';
}
function filtered(){return state.deals.filter(d=>(!$('stage').value||d.stage===$('stage').value)&&(d.id+' '+d.title).toLowerCase().includes($('query').value.toLowerCase()));}
function renderDeals(){$('dealrows').innerHTML=filtered().map(d=>'<tr><td><b>#'+esc(d.id)+'</b> '+esc(d.title)+'</td><td>'+esc(labels[d.stage]||d.stage)+'</td><td>'+esc(money(d.amount_minor,d.currency))+'</td><td>№ '+esc(d.owner)+'</td><td>'+esc(new Date(d.modified).toLocaleDateString('ru-RU'))+'</td></tr>').join('');}
for(const b of document.querySelectorAll('.nav'))b.onclick=()=>{document.querySelectorAll('.nav').forEach(x=>x.classList.toggle('active',x===b));document.querySelectorAll('.page').forEach(x=>x.hidden=x.id!==b.dataset.tab);$('heading').textContent=b.textContent.replace(/\d+$/,'').trim();};$('query').oninput=renderDeals;$('stage').onchange=renderDeals;
$('sync').onclick=async()=>{try{if(staticMode){localAudit('sync','Демо: синхронизация без CRM');render();}else{await request('/api/sync',{});await load();}note('Синхронизация завершена');}catch(e){note(e.message);}};
$('run').onclick=async()=>{try{let n;if(staticMode){n=localRules();localAudit('rules',n);render();}else{n=(await request('/api/rules',{})).created;await load();}note('Новых задач: '+n);}catch(e){note(e.message);}};
$('taskrows').onclick=async e=>{const id=Number(e.target.dataset.approve);if(!id)return;e.target.disabled=true;try{if(staticMode){state.tasks.find(t=>t.id===id).status='sent';localAudit('approve',id);render();}else{await request('/api/approve',{id});await load();}note('Задача подтверждена');}catch(err){note(err.message);e.target.disabled=false;}};
$('export').onclick=()=>{const cell=x=>'"'+String(x).replace(/^[=+\-@\t\r]/,"'$&").replaceAll('"','""')+'"';const csv='\ufeff'+[['ID','Название','Стадия','Сумма','Валюта','Менеджер'],...filtered().map(d=>[d.id,d.title,d.stage,d.amount_minor/100,d.currency,d.owner])].map(r=>r.map(cell).join(';')).join('\n');const u=URL.createObjectURL(new Blob([csv],{type:'text/csv;charset=utf-8'}));const a=document.createElement('a');a.href=u;a.download='deals.csv';a.click();URL.revokeObjectURL(u);};
load().catch(e=>note(e.message));
