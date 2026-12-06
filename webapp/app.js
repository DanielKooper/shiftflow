/* ============================================================
   ShiftFlow Mini App — vanilla, no build step.
   Live API + полноценный демо-режим при отсутствии Telegram.
   ============================================================ */
(() => {
'use strict';

const tg = window.Telegram && window.Telegram.WebApp ? window.Telegram.WebApp : null;
const INIT = tg ? (tg.initData || '') : '';
const DEV_ID = new URLSearchParams(location.search).get('user_id');
const API = location.origin;

const K = { set:'sf.settings', order:'sf.order', views:'sf.views', rest:'sf.rest', demo:'sf.demo.v1' };
const MONTHS = ['январь','февраль','март','апрель','май','июнь','июль','август','сентябрь','октябрь','ноябрь','декабрь'];
const MONTHS_SHORT = ['янв','фев','мар','апр','май','июн','июл','авг','сен','окт','ноя','дек'];
const WD = ['пн','вт','ср','чт','пт','сб','вс'];
const WD_FULL = ['понедельник','вторник','среда','четверг','пятница','суббота','воскресенье'];
const PALETTE = ['#FFB020','#22D3EE','#34D399','#F0468C','#A78BFA','#60A5FA','#FB7185','#A3E635'];
const EMOJI = ['☀️','🌙','🛌','🌴','⚡','🏥','🚑','🍽️','🚗','📦','🎓','🏋️','✈️','💻','🔧','🛡️','💤','🎉'];
const REST_WORDS = ['выход','отдых','отсып','отгул','rest','off','свобод'];

const VIEWS = [
  { id:'calendar', icon:'i-cal',    label:'Календарь' },
  { id:'pattern',  icon:'i-wand',   label:'График' },
  { id:'team',     icon:'i-users',  label:'Команда' },
  { id:'types',    icon:'i-tag',    label:'Смены' },
  { id:'overview', icon:'i-chart',  label:'Обзор' },
];

const PRESETS = [
  { id:'2x2',  emoji:'☀️', title:'2 через 2', desc:'День · День · Выходной · Выходной',
    types:[['День','☀️','#FFB020',false],['Выходной','🌴','#34D399',true]], cycle:[0,0,1,1] },
  { id:'dnov', emoji:'🌙', title:'День / Ночь / Отсыпной / Выходной', desc:'Классическая четырёхсменка',
    types:[['День','☀️','#FFB020',false],['Ночь','🌙','#22D3EE',false],['Отсыпной','🛌','#A78BFA',true],['Выходной','🌴','#34D399',true]], cycle:[0,1,2,3] },
  { id:'5x2',  emoji:'⚡', title:'Пятидневка', desc:'Пять рабочих · два выходных',
    types:[['Работа','⚡','#F0468C',false],['Выходной','🌴','#34D399',true]], cycle:[0,0,0,0,0,1,1] },
  { id:'3x3',  emoji:'🔧', title:'3 через 3', desc:'Три смены · три свободных',
    types:[['Смена','🔧','#60A5FA',false],['Выходной','🌴','#34D399',true]], cycle:[0,0,0,1,1,1] },
];

/* ---------- state ---------- */
const S = {
  mode:'live', uid:null, user:null,
  view:'calendar',
  cur:new Date(),
  scope:'personal',
  teams:[], teamId:null, members:[], memberFilter:new Set(),
  types:[], order:[], rest:{},
  cache:new Map(),
  filter:new Set(),
  search:'', sort:'manual',
  sel:{ on:false, days:new Set() },
  saved:[],
  pattern:{ cycle:[], start:iso(new Date()), length:'month', overwrite:true },
  range:1,
  set:{ theme:'night', density:'cozy', week:1, emoji:true, haptics:true, motion:true },
  sheetCtx:null,
  busy:false,
};

/* ---------- utils ---------- */
const $ = id => document.getElementById(id);
const el = (t,c,h) => { const n=document.createElement(t); if(c) n.className=c; if(h!=null) n.innerHTML=h; return n; };
const esc = s => String(s==null?'':s).replace(/[&<>"']/g,m=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[m]));
function iso(d){ return `${d.getFullYear()}-${String(d.getMonth()+1).padStart(2,'0')}-${String(d.getDate()).padStart(2,'0')}`; }
function fromIso(s){ const [y,m,d]=s.split('-').map(Number); return new Date(y,m-1,d); }
function addDays(d,n){ const x=new Date(d); x.setDate(x.getDate()+n); return x; }
function daysInMonth(y,m){ return new Date(y,m+1,0).getDate(); }
function ck(y,m,scope,tid){ return `${y}-${m}-${scope}-${scope==='team'?(tid||0):0}`; }
function plural(n,a,b,c){ const n10=n%10,n100=n%100; if(n10===1&&n100!==11)return a; if(n10>=2&&n10<=4&&(n100<10||n100>=20))return b; return c; }
function rgba(hex,a){ const h=(hex||'#888888').replace('#',''); const n=parseInt(h.length===3?h.split('').map(c=>c+c).join(''):h,16); return `rgba(${(n>>16)&255},${(n>>8)&255},${n&255},${a})`; }
function load(k,f){ try{ const v=localStorage.getItem(k); return v?JSON.parse(v):f; }catch(e){ return f; } }
function save(k,v){ try{ localStorage.setItem(k,JSON.stringify(v)); }catch(e){} }
function buzz(kind){ if(!S.set.haptics||!tg||!tg.HapticFeedback) return; try{ kind==='sel'?tg.HapticFeedback.selectionChanged():tg.HapticFeedback.notificationOccurred(kind); }catch(e){} }
function typeById(id){ return S.types.find(t=>t.id===id); }
function isRest(t){ if(!t) return false; if(S.rest[t.id]!=null) return !!S.rest[t.id]; const n=(t.name||'').toLowerCase(); return REST_WORDS.some(w=>n.includes(w)); }
function orderedTypes(){
  const map=new Map(S.types.map(t=>[t.id,t]));
  const out=[]; S.order.forEach(id=>{ if(map.has(id)){ out.push(map.get(id)); map.delete(id); } });
  map.forEach(t=>out.push(t)); return out;
}
function syncOrder(){ const ids=S.types.map(t=>t.id); S.order=S.order.filter(i=>ids.includes(i)); ids.forEach(i=>{ if(!S.order.includes(i)) S.order.push(i); }); save(K.order,S.order); }
function fmtDate(d){ return `${d.getDate()} ${MONTHS[d.getMonth()]}`; }
function weekdayIdx(d){ return (d.getDay()+6)%7; }
function startIdx(){ return S.set.week===1?0:6; }
function itemOf(dateStr,tid){ const d=fromIso(dateStr); return {year:d.getFullYear(),month:d.getMonth()+1,day:d.getDate(),shift_type_id:tid}; }
function keyOf(i){ return `${i.year}-${String(i.month).padStart(2,'0')}-${String(i.day).padStart(2,'0')}`; }

/* ---------- toast ---------- */
function toast(text,{kind='ok',action=null,ttl=4200}={}){
  const box=$('toasts');
  const t=el('div',`toast toast--${kind}`);
  const ic = kind==='err'?'i-x':kind==='info'?'i-spark':'i-check';
  t.innerHTML=`<div class="toast__i"><svg><use href="#${ic}"/></svg></div><div class="toast__t">${esc(text)}</div>`;
  let done=false;
  const kill=()=>{ if(done)return; done=true; t.classList.add('out'); setTimeout(()=>t.remove(),240); };
  if(action){ const b=el('button','toast__a',esc(action.label)); b.onclick=()=>{ kill(); Promise.resolve(action.fn()).catch(e=>toast('Ошибка: '+e.message,{kind:'err'})); }; t.appendChild(b); }
  const bar=el('div','toast__bar'); bar.style.animationDuration=ttl+'ms'; t.appendChild(bar);
  box.appendChild(t);
  const timer=setTimeout(kill,ttl);
  t.addEventListener('click',e=>{ if(e.target.closest('.toast__a'))return; clearTimeout(timer); kill(); });
  while(box.children.length>3) box.firstChild.remove();
  return kill;
}

/* ============================================================
   DEMO BACKEND — believable seeded data, fully mutable
   ============================================================ */
const Demo = {
  data:null,
  init(){
    this.data = load(K.demo,null);
    if(this.data && this.data.v===1) return;
    const types=[
      {id:1,name:'День',emoji:'☀️',color_hex:'#FFB020'},
      {id:2,name:'Ночь',emoji:'🌙',color_hex:'#22D3EE'},
      {id:3,name:'Отсыпной',emoji:'🛌',color_hex:'#A78BFA'},
      {id:4,name:'Выходной',emoji:'🌴',color_hex:'#34D399'},
      {id:5,name:'Подмена',emoji:'⚡',color_hex:'#F0468C'},
    ];
    const entries={}; const now=new Date();
    const cycle=[1,2,3,4];
    for(let off=-2;off<=3;off++){
      const base=new Date(now.getFullYear(),now.getMonth()+off,1);
      for(let d=1;d<=daysInMonth(base.getFullYear(),base.getMonth());d++){
        const dt=new Date(base.getFullYear(),base.getMonth(),d);
        const idx=Math.floor((dt-new Date(2024,0,1))/86400000);
        entries[iso(dt)]=cycle[((idx%4)+4)%4];
      }
    }
    entries[iso(addDays(now,2))]=5;
    const others={ 101:[2,1,4,4], 102:[4,4,1,2], 103:[1,1,4,4] };
    const team={};
    Object.keys(others).forEach(uid=>{
      team[uid]={};
      const c=others[uid];
      for(let off=-1;off<=2;off++){
        const base=new Date(now.getFullYear(),now.getMonth()+off,1);
        for(let d=1;d<=daysInMonth(base.getFullYear(),base.getMonth());d++){
          const dt=new Date(base.getFullYear(),base.getMonth(),d);
          const idx=Math.floor((dt-new Date(2024,0,3))/86400000);
          team[uid][iso(dt)]=c[((idx%4)+4)%4];
        }
      }
    });
    this.data={ v:1, seq:100, types, entries, team,
      teams:[{id:1,name:'Бригада №4'}],
      people:[{id:101,name:'Аня Ковалёва',username:'anya_k'},{id:102,name:'Максим Орлов',username:'max_orlov'},{id:103,name:'Лера Ким',username:'lera_kim'}]
    };
    save(K.demo,this.data);
  },
  persist(){ save(K.demo,this.data); },
  shiftObj(tid){ const t=this.data.types.find(x=>x.id===tid); return t?{emoji:t.emoji,name:t.name,color:t.color_hex,type_id:t.id}:null; },
  handle(path,opts){
    const d=this.data, body=opts&&opts.body?JSON.parse(opts.body):null;
    const u=new URL(path,API), p=u.pathname, q=u.searchParams;
    if(p==='/api/me') return {id:0,username:'demo',first_name:'Гость'};
    if(p==='/api/teams') return d.teams.map(t=>({id:t.id,name:t.name}));
    if(p==='/api/shift-types'){
      if(opts&&opts.method==='POST'){ const t={id:++d.seq,name:body.name,emoji:body.emoji,color_hex:body.color_hex}; d.types.push(t); this.persist(); return t; }
      return d.types.map(t=>({...t}));
    }
    if(p.startsWith('/api/shift-types/')){
      const id=+p.split('/').pop();
      if(opts.method==='PATCH'){ const t=d.types.find(x=>x.id===id); Object.assign(t,body); this.persist(); return t; }
      if(opts.method==='DELETE'){ d.types=d.types.filter(x=>x.id!==id); Object.keys(d.entries).forEach(k=>{ if(d.entries[k]===id) delete d.entries[k]; }); this.persist(); return {success:true}; }
    }
    if(p==='/api/calendar'){
      const y=+q.get('year'), m=+q.get('month')-1, mode=q.get('mode')||'personal';
      const shifts={};
      const inMonth=s=>{ const dt=fromIso(s); return dt.getFullYear()===y&&dt.getMonth()===m; };
      if(mode==='personal'){
        Object.keys(d.entries).filter(inMonth).forEach(k=>{ const o=this.shiftObj(d.entries[k]); if(o) shifts[k]=o; });
        return {mode,shifts,legend:[],members:[]};
      }
      const legend=[]; const members=[{id:0,name:'Ты',username:'you'}].concat(d.people);
      Object.keys(d.entries).filter(inMonth).forEach(k=>{ const o=this.shiftObj(d.entries[k]); if(o) (shifts[k]=shifts[k]||[]).push({...o,user:'Ты',user_id:0}); });
      const mine=new Set();
      Object.keys(d.entries).filter(inMonth).forEach(k=>{ const o=this.shiftObj(d.entries[k]); if(o) mine.add(`${o.emoji} ${o.name}`); });
      legend.push({username:'Ты',shifts:[...mine].sort()});
      d.people.forEach(pr=>{
        const set=new Set();
        Object.keys(d.team[pr.id]||{}).filter(inMonth).forEach(k=>{
          const o=this.shiftObj(d.team[pr.id][k]); if(!o)return;
          (shifts[k]=shifts[k]||[]).push({...o,user:pr.name,user_id:pr.id});
          set.add(`${o.emoji} ${o.name}`);
        });
        legend.push({username:pr.name,shifts:[...set].sort()});
      });
      return {mode,shifts,legend,team:d.teams[0],members};
    }
    if(p==='/api/set-shift'){ d.entries[keyOf(body)]=body.shift_type_id; this.persist(); return {success:true}; }
    if(p==='/api/delete-shift'){ delete d.entries[keyOf(body)]; this.persist(); return {success:true}; }
    if(p==='/api/bulk-shifts'){
      body.items.forEach(it=>{ const k=keyOf(it); if(it.shift_type_id==null) delete d.entries[k]; else d.entries[k]=it.shift_type_id; });
      this.persist(); return {success:true,count:body.items.length};
    }
    throw new Error('Демо: неизвестный запрос '+p);
  }
};

/* ---------- api ---------- */
async function raw(path,opts={}){
  if(S.mode==='demo') return Demo.handle(path,opts);
  const headers=Object.assign({},opts.headers||{});
  if(INIT) headers['X-Telegram-Init-Data']=INIT;
  if(opts.body) headers['Content-Type']='application/json';
  let url=path;
  if(!INIT&&DEV_ID){ url+=(url.includes('?')?'&':'?')+'user_id='+DEV_ID; }
  const r=await fetch(API+url,{method:opts.method||'GET',headers,body:opts.body});
  if(r.status===401){ enterDemo(); return Demo.handle(path,opts); }
  if(!r.ok){ let d=''; try{ d=(await r.json()).detail; }catch(e){} throw new Error(d||('Ошибка '+r.status)); }
  return r.json();
}
function enterDemo(){
  if(S.mode==='demo') return;
  S.mode='demo'; Demo.init(); $('demoBadge').hidden=false;
  toast('Демо-режим: данные хранятся на устройстве',{kind:'info',ttl:5200});
}
/* Массовая запись: один запрос, а на старом бэкенде — по дням. */
async function writeMany(items){
  try{
    return await raw('/api/bulk-shifts',{method:'POST',body:JSON.stringify({items})});
  }catch(e){
    if(!/404|405|Not Found|Method Not Allowed/i.test(String(e.message))) throw e;
    for(const it of items){
      const payload={year:it.year,month:it.month,day:it.day};
      if(it.shift_type_id==null){
        await raw('/api/delete-shift',{method:'POST',body:JSON.stringify(payload)});
      }else{
        await raw('/api/set-shift',{method:'POST',body:JSON.stringify({...payload,shift_type_id:it.shift_type_id})});
      }
    }
    return {success:true,count:items.length};
  }
}

/* ---------- data ---------- */
function normalize(payload){
  const out={}; const src=payload.shifts||{};
  Object.keys(src).forEach(k=>{ const v=src[k]; out[k]=Array.isArray(v)?v:[v]; });
  return { entries:out, legend:payload.legend||[], members:payload.members||[], team:payload.team||null };
}
async function loadMonth(y,m,scope=S.scope,tid=S.teamId,force=false){
  const key=ck(y,m,scope,tid);
  if(!force&&S.cache.has(key)) return S.cache.get(key);
  const q=`/api/calendar?year=${y}&month=${m+1}&mode=${scope}${scope==='team'&&tid?`&team_id=${tid}`:''}`;
  const data=normalize(await raw(q));
  S.cache.set(key,data); return data;
}
function peek(y,m,scope=S.scope,tid=S.teamId){ return S.cache.get(ck(y,m,scope,tid))||{entries:{},legend:[],members:[]}; }
function setLocal(dateStr,arr,y,m,scope=S.scope,tid=S.teamId){
  const key=ck(y,m,scope,tid);
  const cur=S.cache.get(key)||{entries:{},legend:[],members:[]};
  const e={...cur.entries};
  if(!arr||!arr.length) delete e[dateStr]; else e[dateStr]=arr;
  S.cache.set(key,{...cur,entries:e});
}
async function refreshTypes(){ S.types=await raw('/api/shift-types'); syncOrder(); }
async function refreshTeams(){ S.teams=await raw('/api/teams'); if(!S.teamId&&S.teams.length) S.teamId=S.teams[0].id; }
function invalidate(y,m){ [...S.cache.keys()].forEach(k=>{ if(k.startsWith(`${y}-${m}-`)) S.cache.delete(k); }); }
function invalidateAll(){ S.cache.clear(); }

/* ============================================================
   RENDER
   ============================================================ */
function applySettings(){
  const r=document.documentElement;
  r.dataset.theme=S.set.theme; r.dataset.density=S.set.density; r.dataset.motion=S.set.motion?'on':'off';
  const ic = S.set.theme==='night'?'i-moon':S.set.theme==='dusk'?'i-dusk':'i-sun';
  $('themeBtn').innerHTML=`<svg><use href="#${ic}"/></svg>`;
  if(tg){ try{
    const c = S.set.theme==='dawn'?'#FFF7EE':S.set.theme==='dusk'?'#150A1E':'#08071A';
    tg.setHeaderColor&&tg.setHeaderColor(c); tg.setBackgroundColor&&tg.setBackgroundColor(c);
    tg.setBottomBarColor&&tg.setBottomBarColor(c);
  }catch(e){} }
}
function buildNav(){
  const html=VIEWS.map(v=>`<button class="tab" data-act="nav" data-view="${v.id}" aria-label="${v.label}"><svg><use href="#${v.icon}"/></svg><span>${v.label}</span></button>`).join('');
  $('rail').innerHTML=html; $('tabbar').innerHTML=html;
}
function syncNav(){
  document.querySelectorAll('.tab').forEach(b=>b.classList.toggle('is-active',b.dataset.view===S.view));
  document.querySelectorAll('.view').forEach(v=>v.classList.toggle('is-active',v.dataset.view===S.view));
  const subs={calendar:'ритм твоих смен',pattern:'автографик за секунды',team:'общий календарь',types:'палитра смен',overview:'аналитика ритма'};
  $('brandSub').textContent=subs[S.view]||'';
}
function mount(view){
  const host=$('v-'+view);
  if(!host||host.dataset.mounted==='1') return;
  host.dataset.mounted='1';
  if(view==='calendar') host.innerHTML=tplCalendar();
  if(view==='pattern')  host.innerHTML=tplPattern();
  if(view==='team')     host.innerHTML=tplTeam();
  if(view==='types')    host.innerHTML=tplTypes();
  if(view==='overview') host.innerHTML=tplOverview();
}
function render(){
  syncNav();
  if(S.view==='calendar') paintCalendar();
  if(S.view==='pattern')  paintPattern();
  if(S.view==='team')     paintTeam();
  if(S.view==='types')    paintTypes();
  paintOverview();
}

/* ---------- calendar ---------- */
function tplCalendar(){
  return `
  <div class="monthhead">
    <div class="monthhead__title"><h2 id="calTitle">—</h2><p id="calSub">—</p></div>
    <div class="monthnav">
      <button class="iconbtn" data-act="m:prev" aria-label="Предыдущий месяц"><svg><use href="#i-left"/></svg></button>
      <button class="iconbtn" data-act="m:today" aria-label="Сегодня"><svg><use href="#i-clock"/></svg></button>
      <button class="iconbtn" data-act="m:next" aria-label="Следующий месяц"><svg><use href="#i-right"/></svg></button>
    </div>
  </div>
  <div class="scrollx yearstrip" id="yearStrip"></div>
  <div class="row row--wrap" style="margin-bottom:10px">
    <button class="chip" data-act="sel:toggle" id="selBtn"><svg style="width:15px;height:15px"><use href="#i-select"/></svg> Выбрать дни</button>
    <button class="chip" data-act="cal:menu"><svg style="width:15px;height:15px"><use href="#i-dots"/></svg> Ещё</button>
    <div style="flex:1"></div>
    <button class="chip" data-act="view:save"><svg style="width:14px;height:14px"><use href="#i-bookmark"/></svg> Сохранить вид</button>
  </div>
  <div class="scrollx" id="savedRow"></div>
  <div class="scrollx" id="filterRow"></div>
  <div class="card gridwrap">
    <div class="weekdays" id="calWd"></div>
    <div class="grid" id="calGrid"></div>
    <div class="legendbar" id="calLegend"></div>
  </div>
  <div id="bulkHost"></div>`;
}
function weekdayRow(){
  const s=startIdx(), out=[];
  for(let i=0;i<7;i++){ const idx=(s+i)%7; out.push(`<span class="${idx>=5?'we':''}">${WD[idx]}</span>`); }
  return out.join('');
}
function paintCalendar(){
  const y=S.cur.getFullYear(), m=S.cur.getMonth();
  const data=peek(y,m,'personal');
  const total=Object.keys(data.entries).length;
  $('calTitle').textContent=MONTHS[m];
  $('calSub').textContent=`${y} · ${total} ${plural(total,'смена','смены','смен')} отмечено`;

  $('yearStrip').innerHTML=MONTHS_SHORT.map((n,i)=>{
    const c=S.cache.get(ck(y,i,'personal'));
    const cnt=c?Object.keys(c.entries).length:0;
    const lvl=cnt===0?0:cnt<10?1:cnt<20?2:3;
    const dots=[0,1,2].map(k=>`<i class="${k<lvl?(lvl===3?'hi':'on'):''}"></i>`).join('');
    return `<button class="mpill ${i===m?'is-on':''}" data-act="m:pick" data-m="${i}"><b>${n}</b><span class="mpill__heat">${dots}</span></button>`;
  }).join('');

  const fkey=[...S.filter].sort().join();
  $('savedRow').innerHTML = S.saved.map(v=>`<span class="chip ${[...v.ids].sort().join()===fkey&&fkey?'is-on':''}" data-act="view:apply" data-id="${v.id}">${esc(v.name)}<span class="chip__x" data-act="view:del" data-id="${v.id}"><svg><use href="#i-x"/></svg></span></span>`).join('');
  $('savedRow').style.display=S.saved.length?'flex':'none';

  const types=orderedTypes();
  $('filterRow').style.display=types.length?'flex':'none';
  $('filterRow').innerHTML = types.length ? `<button class="chip ${S.filter.size===0?'is-on':''}" data-act="f:all"><svg style="width:14px;height:14px"><use href="#i-filter"/></svg> Все</button>` +
    types.map(t=>`<button class="chip ${S.filter.has(t.id)?'is-on':''}" data-act="f:type" data-id="${t.id}"><i class="dot" style="background:${t.color_hex}"></i>${esc(t.name)}</button>`).join('') : '';

  $('calWd').innerHTML=weekdayRow();
  $('calGrid').innerHTML=gridHTML(y,m,data.entries,'personal');
  $('calLegend').innerHTML=types.map(t=>`<span class="lg"><i style="background:${t.color_hex}"></i>${t.emoji} ${esc(t.name)}</span>`).join('');
  $('selBtn').classList.toggle('is-on',S.sel.on);
  paintBulk();
}
function gridHTML(y,m,entries,scope){
  const first=new Date(y,m,1);
  const off=(weekdayIdx(first)-startIdx()+7)%7;
  const n=daysInMonth(y,m), today=iso(new Date());
  const cells=[];
  for(let i=0;i<off;i++) cells.push('<div class="cell cell--empty"></div>');
  for(let d=1;d<=n;d++){
    const dt=new Date(y,m,d), key=iso(dt), arr=entries[key]||[];
    const we=weekdayIdx(dt)>=5;
    let cls='cell', style='', inner='';
    if(we) cls+=' we';
    if(key===today) cls+=' today';
    if(S.sel.on&&scope==='personal'&&S.sel.days.has(key)) cls+=' sel';
    if(arr.length){
      if(scope==='personal'){
        const t=arr[0]; cls+=' has';
        style=`background:${rgba(t.color,.24)};border-color:${rgba(t.color,.75)}`;
        inner=`<span class="cell__n">${d}</span>${S.set.emoji?`<span class="cell__e">${t.emoji}</span>`:''}<span class="cell__nm">${esc(t.name)}</span>`;
        if(S.filter.size&&!S.filter.has(t.type_id)) cls+=' dim';
      }else{
        const dots=arr.slice(0,3).map(x=>`<i style="background:${x.color}"></i>`).join('');
        style=`background:${rgba(arr[0].color,.16)};border-color:${rgba(arr[0].color,.5)}`;
        inner=`<span class="cell__n">${d}</span><span class="cell__multi">${dots}${arr.length>3?`<em>+${arr.length-3}</em>`:''}</span>`;
        if(S.memberFilter.size&&!arr.some(x=>S.memberFilter.has(x.user_id))) cls+=' dim';
      }
    }else{
      inner=`<span class="cell__n">${d}</span>`;
      if(scope==='personal'&&S.filter.size) cls+=' dim';
      if(scope==='team'&&S.memberFilter.size) cls+=' dim';
    }
    cells.push(`<button class="${cls}" style="${style}" data-act="${scope==='personal'?'day':'tday'}" data-date="${key}" aria-label="${d} ${MONTHS[m]}">${inner}</button>`);
  }
  return cells.join('');
}
function paintBulk(){
  const host=$('bulkHost'); if(!host) return;
  if(!S.sel.on){ host.innerHTML=''; return; }
  const n=S.sel.days.size;
  host.innerHTML=`<div class="bulkbar">
    <b>${n} ${plural(n,'день','дня','дней')}</b><div class="spacer"></div>
    <button class="btn btn--sm" data-act="sel:invert">Инвертировать</button>
    <button class="btn btn--sm btn--primary" data-act="sel:apply" ${n?'':'disabled'}>Назначить</button>
    <button class="btn btn--sm btn--danger" data-act="sel:clear" ${n?'':'disabled'} aria-label="Очистить выбранные"><svg><use href="#i-trash"/></svg></button>
    <button class="iconbtn" data-act="sel:toggle" aria-label="Выйти из выбора"><svg><use href="#i-x"/></svg></button>
  </div>`;
}

/* ---------- pattern ---------- */
function tplPattern(){
  return `
  <div class="monthhead"><div class="monthhead__title"><h2>Автографик</h2><p>Собери цикл — расписание построится само</p></div></div>
  <div class="card pad">
    <div class="sec-title" style="margin-top:0"><h3>Цикл смен</h3><span class="tiny muted" id="cycleLen"></span></div>
    <div class="cycle" id="cycle"></div>
    <div class="scrollx" id="presetRow"></div>
  </div>
  <div class="card pad" style="margin-top:12px">
    <div class="formgrid">
      <div class="field"><label>Старт</label><input type="date" class="input" id="pStart" data-field="p:start"></div>
      <div class="field"><label>Длина</label>
        <select class="select" id="pLen" data-field="p:len">
          <option value="month">До конца месяца</option>
          <option value="3">3 месяца</option>
          <option value="6">6 месяцев</option>
          <option value="12">12 месяцев</option>
        </select>
      </div>
    </div>
    <div class="switch" style="margin-top:6px">
      <span class="switch__label"><b>Перезаписывать занятое</b><i>Иначе пропускаем дни со сменой</i></span>
      <button class="toggle" id="pOver" data-act="p:over" aria-label="Перезаписывать"></button>
    </div>
  </div>
  <div class="card pad" style="margin-top:12px">
    <div class="sec-title" style="margin-top:0"><h3>Предпросмотр</h3><span class="tiny muted">первые 21 день</span></div>
    <div class="preview" id="pPreview"></div>
    <button class="btn btn--primary btn--block" data-act="p:apply" id="pApply"><svg><use href="#i-spark"/></svg> <span>Заполнить</span></button>
  </div>`;
}
function patternRange(){
  const start=fromIso(S.pattern.start);
  const end = S.pattern.length==='month'
    ? new Date(start.getFullYear(),start.getMonth()+1,0)
    : new Date(start.getFullYear(),start.getMonth()+(+S.pattern.length),0);
  return {start,end};
}
function patternMonths(){
  const {start,end}=patternRange(); const out=[];
  for(let d=new Date(start.getFullYear(),start.getMonth(),1); d<=end; d=new Date(d.getFullYear(),d.getMonth()+1,1)) out.push([d.getFullYear(),d.getMonth()]);
  return out;
}
function patternItems(){
  const c=S.pattern.cycle; if(!c.length) return [];
  const {start,end}=patternRange();
  const items=[]; let i=0;
  for(let d=new Date(start); d<=end; d=addDays(d,1),i++){
    if(items.length>=400) break;
    const key=iso(d), tid=c[i%c.length];
    const cached=S.cache.get(ck(d.getFullYear(),d.getMonth(),'personal'));
    if(!S.pattern.overwrite && cached && cached.entries[key]) continue;
    items.push({year:d.getFullYear(),month:d.getMonth()+1,day:d.getDate(),shift_type_id:tid});
  }
  return items;
}
function paintPattern(){
  const c=S.pattern.cycle;
  $('cycleLen').textContent=c.length?`${c.length} ${plural(c.length,'шаг','шага','шагов')}`:'пусто';
  $('cycle').innerHTML=c.map((tid,i)=>{
    const t=typeById(tid); if(!t) return '';
    return `<div class="slot" data-slot="${i}" style="background:${rgba(t.color_hex,.28)};border-color:${rgba(t.color_hex,.8)}">
      <span class="slot__i">${i+1}</span><span class="slot__e">${t.emoji}</span><span class="slot__n">${esc(t.name)}</span>
      <button class="slot__x" data-act="p:rm" data-i="${i}" aria-label="Убрать шаг"><svg><use href="#i-x"/></svg></button></div>`;
  }).join('')+`<button class="slot slot--add" data-act="p:add" aria-label="Добавить шаг"><svg style="width:22px;height:22px"><use href="#i-plus"/></svg></button>`;
  $('presetRow').innerHTML=PRESETS.map(p=>`<button class="chip" data-act="p:preset" data-id="${p.id}">${p.emoji} ${esc(p.title)}</button>`).join('');
  $('pStart').value=S.pattern.start; $('pLen').value=S.pattern.length;
  $('pOver').classList.toggle('is-on',S.pattern.overwrite);
  const {start}=patternRange();
  $('pPreview').innerHTML=Array.from({length:21},(_,i)=>{
    const d=addDays(start,i), t=c.length?typeById(c[i%c.length]):null;
    return `<div class="pv ${weekdayIdx(d)>=5?'we':''}" style="${t?`background:${rgba(t.color_hex,.26)};border-color:${rgba(t.color_hex,.7)}`:''}"><b>${d.getDate()}</b><span>${t?t.emoji:'·'}</span></div>`;
  }).join('');
  const items=patternItems(), btn=$('pApply');
  btn.disabled=!items.length||S.busy;
  btn.querySelector('span').textContent=items.length?`Заполнить ${items.length} ${plural(items.length,'день','дня','дней')}`:'Добавь смены в цикл';
  bindDrag($('cycle'),'.slot:not(.slot--add)','x',order=>{
    const next=order.map(i=>S.pattern.cycle[+i]).filter(x=>x!=null);
    if(next.length===S.pattern.cycle.length) S.pattern.cycle=next;
    paintPattern();
  });
}

/* ---------- team ---------- */
function tplTeam(){
  return `
  <div class="monthhead">
    <div class="monthhead__title"><h2 id="teamTitle">Команда</h2><p id="teamSub">—</p></div>
    <div class="monthnav">
      <button class="iconbtn" data-act="m:prev" aria-label="Предыдущий месяц"><svg><use href="#i-left"/></svg></button>
      <button class="iconbtn" data-act="m:next" aria-label="Следующий месяц"><svg><use href="#i-right"/></svg></button>
    </div>
  </div>
  <div id="teamBody"></div>`;
}
function paintTeam(){
  const y=S.cur.getFullYear(), m=S.cur.getMonth();
  const host=$('teamBody');
  if(!S.teams.length){
    $('teamTitle').textContent='Команда'; $('teamSub').textContent='нет команд';
    host.innerHTML=`<div class="card empty">
      <div class="empty__art">👥</div><h3>Команды пока нет</h3>
      <p>Общий календарь создаётся в чате с ботом — там же появится ссылка-приглашение для друзей.</p>
      <div class="note" style="text-align:left"><svg><use href="#i-spark"/></svg><div><p><b>Как пригласить</b></p>
      <ol><li>Открой бота и нажми «👥 Мои команды»</li><li>Создай команду и нажми «📤 Поделиться»</li><li>Друг перейдёт по ссылке — и вы увидите смены друг друга</li></ol></div></div>
    </div>`;
    return;
  }
  const data=peek(y,m,'team',S.teamId);
  const team=S.teams.find(t=>t.id===S.teamId)||S.teams[0];
  $('teamTitle').textContent=team.name;
  const cnt=Object.keys(data.entries).length;
  $('teamSub').textContent=`${MONTHS[m]} ${y} · ${cnt} ${plural(cnt,'день','дня','дней')} со сменами`;
  const members=data.members||[];
  host.innerHTML=`
    <div class="field" style="margin-bottom:12px"><label>Команда</label>
      <select class="select" data-field="team">${S.teams.map(t=>`<option value="${t.id}" ${t.id===S.teamId?'selected':''}>${esc(t.name)}</option>`).join('')}</select>
    </div>
    ${members.length?`<div class="scrollx">${members.map(p=>`<button class="chip ${S.memberFilter.has(p.id)?'is-on':''}" data-act="tm:filter" data-id="${p.id}">${esc(p.name||p.username||('id'+p.id))}</button>`).join('')}</div>`:''}
    <div class="card gridwrap">
      <div class="weekdays">${weekdayRow()}</div>
      <div class="grid">${gridHTML(y,m,data.entries,'team')}</div>
    </div>
    <div class="sec-title"><h3>Кто как работает</h3></div>
    <div class="typelist">${(data.legend||[]).map((p,i)=>{
      const colors=(p.shifts||[]).map(s=>{ const em=s.split(' ')[0]; const t=S.types.find(x=>x.emoji===em); return t?t.color_hex:PALETTE[i%PALETTE.length]; });
      return `<div class="member"><div class="avatar" style="background:linear-gradient(140deg,${PALETTE[i%PALETTE.length]},${PALETTE[(i+3)%PALETTE.length]})">${esc((p.username||'?')[0].toUpperCase())}</div>
        <div class="member__meta"><b>${esc(p.username)}</b><span>${(p.shifts||[]).join(' · ')||'нет смен в этом месяце'}</span></div>
        <div class="member__dots">${colors.slice(0,4).map(c=>`<i style="background:${c}"></i>`).join('')}</div></div>`;
    }).join('')||'<p class="tiny muted">Пока никто не отметил смены.</p>'}</div>`;
}

/* ---------- types ---------- */
function tplTypes(){
  return `
  <div class="monthhead"><div class="monthhead__title"><h2>Смены</h2><p>Палитра твоего ритма</p></div>
    <button class="btn btn--primary btn--sm" data-act="t:new"><svg><use href="#i-plus"/></svg> Новая</button>
  </div>
  <div class="row" style="gap:8px">
    <div class="search"><svg><use href="#i-search"/></svg><input class="input" id="tSearch" placeholder="Поиск смены" data-field="t:search"></div>
    <select class="select select--sort" data-field="t:sort" id="tSort" aria-label="Сортировка">
      <option value="manual">Вручную</option><option value="name">По имени</option><option value="usage">По частоте</option>
    </select>
  </div>
  <div id="typesBody"></div>`;
}
function usageMap(){
  const map={};
  S.cache.forEach((v,k)=>{ if(!k.includes('-personal-')) return; Object.values(v.entries).forEach(a=>{ const id=a[0]&&a[0].type_id; if(id!=null) map[id]=(map[id]||0)+1; }); });
  return map;
}
function paintTypes(){
  const host=$('typesBody'); if(!host) return;
  if($('tSort')) $('tSort').value=S.sort;
  if(!S.types.length){
    host.innerHTML=`<div class="card empty" style="margin-top:14px">
      <div class="empty__art">🎨</div><h3>Ни одной смены</h3>
      <p>Начни с готового шаблона — типы создадутся сами, а автографик заполнит месяцы.</p>
      <div class="presets">${PRESETS.map(p=>`<button class="preset" data-act="p:preset" data-id="${p.id}"><span class="preset__e">${p.emoji}</span><span class="preset__m"><b>${esc(p.title)}</b><span>${esc(p.desc)}</span></span><svg><use href="#i-right"/></svg></button>`).join('')}</div>
      <button class="btn btn--block" style="margin-top:12px" data-act="t:new"><svg><use href="#i-plus"/></svg> Создать вручную</button>
    </div>`;
    return;
  }
  const use=usageMap();
  let list=orderedTypes();
  if(S.sort==='name') list=[...list].sort((a,b)=>a.name.localeCompare(b.name,'ru'));
  if(S.sort==='usage') list=[...list].sort((a,b)=>(use[b.id]||0)-(use[a.id]||0));
  const q=S.search.trim().toLowerCase();
  if(q) list=list.filter(t=>t.name.toLowerCase().includes(q));
  const draggable=S.sort==='manual'&&!q;
  host.innerHTML=`<div class="typelist" id="typeList">${list.map(t=>`
    <div class="trow" data-row="${t.id}">
      ${draggable?`<span class="trow__handle" data-handle aria-hidden="true"><svg><use href="#i-drag"/></svg></span>`:''}
      <span class="trow__sw" style="background:${rgba(t.color_hex,.28)};border:1px solid ${rgba(t.color_hex,.7)}">${t.emoji}</span>
      <span class="trow__meta"><b>${esc(t.name)} ${isRest(t)?'<span class="badge-rest">выходной</span>':''}</b>
        <span>${use[t.id]||0} ${plural(use[t.id]||0,'отметка','отметки','отметок')} · ${t.color_hex}</span></span>
      <span class="trow__acts">
        <button class="iconbtn" data-act="t:edit" data-id="${t.id}" aria-label="Изменить"><svg><use href="#i-edit"/></svg></button>
        <button class="iconbtn" data-act="t:del" data-id="${t.id}" aria-label="Удалить"><svg><use href="#i-trash"/></svg></button>
      </span>
    </div>`).join('')||'<p class="tiny muted" style="padding:14px 2px">Ничего не найдено.</p>'}</div>
    ${draggable?'<p class="tiny muted" style="margin:12px 2px">Перетаскивай за ⠿ — порядок сохранится и в календаре.</p>':''}`;
  if(draggable){
    bindDrag($('typeList'),'.trow','y',order=>{
      const ids=order.map(Number).filter(id=>S.types.some(t=>t.id===id));
      if(ids.length===S.types.length){ S.order=ids; save(K.order,S.order); }
      paintTypes(); paintCalendar();
    });
  }
}

/* ---------- overview ---------- */
function tplOverview(){ return `<div id="ovBody"></div>`; }
function paintOverview(){
  const host=$('ovBody'); if(!host) return;
  const base=new Date(S.cur.getFullYear(),S.cur.getMonth(),1);
  const entries={};
  for(let i=0;i<S.range;i++){
    const d=new Date(base.getFullYear(),base.getMonth()-i,1);
    const c=S.cache.get(ck(d.getFullYear(),d.getMonth(),'personal'));
    if(c) Object.assign(entries,c.entries);
  }
  const counts={}; let work=0,rest=0;
  Object.values(entries).forEach(a=>{ const t=typeById(a[0].type_id); if(!t)return; counts[t.id]=(counts[t.id]||0)+1; if(isRest(t))rest++; else work++; });
  const total=work+rest;
  const keys=Object.keys(entries).sort();
  let best=0,run=0,prev=null;
  keys.forEach(k=>{ const t=typeById(entries[k][0].type_id); if(!t)return;
    if(!isRest(t)){ run=(prev&&(fromIso(k)-fromIso(prev))===86400000)?run+1:1; best=Math.max(best,run); } else run=0;
    prev=k; });
  const today=new Date(); today.setHours(0,0,0,0);
  let next=null;
  for(let i=0;i<120;i++){ const d=addDays(today,i), c=S.cache.get(ck(d.getFullYear(),d.getMonth(),'personal'));
    if(!c) continue; const a=c.entries[iso(d)]; if(a){ const t=typeById(a[0].type_id); if(t&&!isRest(t)){ next={d,t,i}; break; } } }
  const list=Object.keys(counts).map(id=>({t:typeById(+id),n:counts[id]})).filter(x=>x.t).sort((a,b)=>b.n-a.n);
  const max=list.length?list[0].n:1;
  const R=52,C=2*Math.PI*R; let acc=0;
  const rings=list.map(x=>{ const frac=x.n/(total||1);
    const seg=`<circle cx="66" cy="66" r="${R}" stroke="${x.t.color_hex}" stroke-dasharray="${(frac*C).toFixed(2)} ${C.toFixed(2)}" stroke-dashoffset="${(-acc*C).toFixed(2)}" fill="none"/>`;
    acc+=frac; return seg; }).join('');
  host.innerHTML=`
    <div class="sec-title" style="margin-top:0"><h3>Обзор</h3>
      <div class="segment" style="padding:3px">
        ${[1,3,6].map(n=>`<button class="${S.range===n?'is-on':''}" data-act="ov:range" data-n="${n}" style="padding:6px 9px;font-size:12px">${n} мес</button>`).join('')}
      </div>
    </div>
    <div class="kpis">
      <div class="kpi kpi--a"><span>Смен</span><b>${total}</b><i>за ${S.range} ${plural(S.range,'месяц','месяца','месяцев')}</i></div>
      <div class="kpi kpi--b"><span>Рабочих</span><b>${work}</b><i>${total?Math.round(work/total*100):0}% дней</i></div>
      <div class="kpi kpi--c"><span>Выходных</span><b>${rest}</b><i>восстановление</i></div>
      <div class="kpi kpi--d"><span>Серия</span><b>${best}</b><i>${plural(best,'день','дня','дней')} подряд</i></div>
    </div>
    ${next?`<div class="nextcard" style="margin-top:12px"><span class="nextcard__e">${next.t.emoji}</span><div><b>${esc(next.t.name)} · ${fmtDate(next.d)}</b><span>${next.i===0?'сегодня':next.i===1?'завтра':`через ${next.i} ${plural(next.i,'день','дня','дней')}`}</span></div></div>`:''}
    <div class="sec-title"><h3>Распределение</h3></div>
    <div class="card pad">
      ${total?`<div class="donutwrap">
        <div class="donut"><svg viewBox="0 0 132 132"><circle cx="66" cy="66" r="${R}" stroke="var(--surface-2)" fill="none"/>${rings}</svg>
          <div class="donut__c"><b>${total}</b><span>дней</span></div></div>
        <div class="dlegend">${list.map(x=>`<div class="dl"><i style="background:${x.t.color_hex}"></i><b>${esc(x.t.name)}</b><span>${Math.round(x.n/total*100)}%</span></div>`).join('')}</div>
      </div>`:'<p class="tiny muted">Отметь смены в календаре — здесь появится аналитика.</p>'}
    </div>
    <div class="sec-title"><h3>Нагрузка по типам</h3></div>
    <div class="card pad"><div class="bars">
      ${list.map(x=>`<div><div class="bar__top"><b>${x.t.emoji} ${esc(x.t.name)}</b><span>${x.n}</span></div>
        <div class="bar__track"><div class="bar__fill" style="width:${Math.max(6,x.n/max*100)}%;background:linear-gradient(90deg,${rgba(x.t.color_hex,.55)},${x.t.color_hex})"></div></div></div>`).join('')||'<p class="tiny muted">Пока пусто.</p>'}
    </div></div>`;
}

/* ============================================================
   SHEETS
   ============================================================ */
function openSheet(html,ctx){
  const root=$('sheetRoot');
  S.sheetCtx=ctx||null;
  root.hidden=false;
  root.innerHTML=`<div class="sheet__bd" data-act="sheet:close"></div><div class="sheet" role="dialog" aria-modal="true"><div class="sheet__grab"></div>${html}</div>`;
  if(tg&&tg.BackButton){ try{ tg.BackButton.show(); }catch(e){} }
}
function closeSheet(){
  const root=$('sheetRoot'); if(root.hidden) return;
  root.hidden=true; root.innerHTML=''; S.sheetCtx=null;
  if(tg&&tg.BackButton){ try{ tg.BackButton.hide(); }catch(e){} }
}
function typeButtons(current,act){
  const list=orderedTypes();
  if(!list.length) return `<p class="tiny muted">Сначала создай тип смены.</p>`;
  return `<div class="typegrid">${list.map(t=>`<button class="tbtn ${current===t.id?'is-current':''}" data-act="${act}" data-id="${t.id}" style="background:${rgba(t.color_hex,.3)};border-color:${rgba(t.color_hex,.8)}"><span>${t.emoji}</span><b>${esc(t.name)}</b></button>`).join('')}</div>`;
}
function sheetDay(dateStr){
  const d=fromIso(dateStr);
  const cur=(peek(d.getFullYear(),d.getMonth(),'personal').entries[dateStr]||[])[0];
  openSheet(`
    <div class="sheet__head"><div><h3>${d.getDate()} ${MONTHS[d.getMonth()]}</h3><p>${WD_FULL[weekdayIdx(d)]} · ${d.getFullYear()}</p></div>
      <button class="iconbtn" data-act="sheet:close" aria-label="Закрыть"><svg><use href="#i-x"/></svg></button></div>
    ${cur?`<div class="previewchip" style="background:${rgba(cur.color,.24)};border-color:${rgba(cur.color,.8)};margin-bottom:12px"><span>${cur.emoji}</span><b>${esc(cur.name)}</b><div style="flex:1"></div><span class="tiny muted">текущая</span></div>`:''}
    ${typeButtons(cur?cur.type_id:null,'day:set')}
    <div class="sheet__foot">
      ${cur?`<button class="btn btn--danger" data-act="day:clear"><svg><use href="#i-trash"/></svg> Очистить</button>
      <button class="btn" data-act="day:week"><svg><use href="#i-wand"/></svg> +7 дней</button>`
      :`<button class="btn btn--block" data-act="sheet:close">Закрыть</button>`}
    </div>`,{date:dateStr});
}
function sheetTeamDay(dateStr){
  const d=fromIso(dateStr), arr=peek(d.getFullYear(),d.getMonth(),'team',S.teamId).entries[dateStr]||[];
  openSheet(`<div class="sheet__head"><div><h3>${d.getDate()} ${MONTHS[d.getMonth()]}</h3><p>${arr.length} ${plural(arr.length,'смена','смены','смен')} в команде</p></div>
    <button class="iconbtn" data-act="sheet:close" aria-label="Закрыть"><svg><use href="#i-x"/></svg></button></div>
    <div class="daylist">${arr.map(x=>`<div class="member"><span class="trow__sw" style="background:${rgba(x.color,.28)};border:1px solid ${rgba(x.color,.7)}">${x.emoji}</span>
      <span class="member__meta"><b>${esc(x.user||'—')}</b><span>${esc(x.name)}</span></span></div>`).join('')||'<p class="tiny muted">В этот день смен нет.</p>'}</div>`,{date:dateStr});
}
function sheetPicker(title,subtitle,act,ctx){
  openSheet(`<div class="sheet__head"><div><h3>${esc(title)}</h3><p>${esc(subtitle)}</p></div>
    <button class="iconbtn" data-act="sheet:close" aria-label="Закрыть"><svg><use href="#i-x"/></svg></button></div>${typeButtons(null,act)}`,ctx);
}
function sheetEditor(id){
  const t=id?typeById(id):null;
  const ctx={ draft:t?{...t}:{name:'',emoji:'☀️',color_hex:PALETTE[0]}, rest:t?isRest(t):false, id:id||null };
  const html=()=>`
    <div class="sheet__head"><div><h3>${ctx.id?'Изменить смену':'Новая смена'}</h3><p>название, знак и цвет</p></div>
      <button class="iconbtn" data-act="sheet:close" aria-label="Закрыть"><svg><use href="#i-x"/></svg></button></div>
    <div class="previewchip" id="edPreview" style="background:${rgba(ctx.draft.color_hex,.26)};border-color:${rgba(ctx.draft.color_hex,.8)};margin-bottom:14px"><span>${ctx.draft.emoji}</span><b>${esc(ctx.draft.name||'Без названия')}</b></div>
    <div class="field" style="margin-bottom:14px"><label>Название</label><input class="input" id="edName" maxlength="30" value="${esc(ctx.draft.name)}" placeholder="Например, Ночная" data-field="ed:name"></div>
    <div class="field" style="margin-bottom:14px"><label>Знак</label><div class="emogrid">${EMOJI.map(e=>`<button class="${e===ctx.draft.emoji?'is-on':''}" data-act="ed:emoji" data-e="${e}" aria-label="${e}">${e}</button>`).join('')}</div></div>
    <div class="field" style="margin-bottom:8px"><label>Цвет</label><div class="swatches">
      ${PALETTE.map(c=>`<button class="sw ${c.toLowerCase()===ctx.draft.color_hex.toLowerCase()?'is-on':''}" style="background:${c}" data-act="ed:color" data-c="${c}" aria-label="${c}"></button>`).join('')}
      <span class="sw sw--custom" title="Свой цвет"><input type="color" value="${ctx.draft.color_hex}" data-field="ed:custom" aria-label="Свой цвет"></span>
    </div></div>
    <div class="switch"><span class="switch__label"><b>Считать выходным</b><i>Не учитывается в рабочей серии</i></span>
      <button class="toggle ${ctx.rest?'is-on':''}" data-act="ed:rest" aria-label="Считать выходным"></button></div>
    <div class="sheet__foot">
      ${ctx.id?`<button class="btn btn--danger" data-act="t:del" data-id="${ctx.id}" aria-label="Удалить"><svg><use href="#i-trash"/></svg></button>`:''}
      <button class="btn btn--primary" style="flex:1" data-act="ed:save"><svg><use href="#i-check"/></svg> Сохранить</button>
    </div>`;
  openSheet(html(),ctx);
  ctx.repaint=()=>{ const sh=$('sheetRoot').querySelector('.sheet'); if(sh) sh.innerHTML='<div class="sheet__grab"></div>'+html(); };
  setTimeout(()=>{ const n=$('edName'); if(n&&!id) n.focus(); },280);
}
function sheetSettings(){
  openSheet(`<div class="sheet__head"><div><h3>Настройки</h3><p>вид и поведение</p></div>
    <button class="iconbtn" data-act="sheet:close" aria-label="Закрыть"><svg><use href="#i-x"/></svg></button></div>
    <div class="field" style="margin-bottom:14px"><label>Тема</label><div class="segment">
      ${[['night','Ночь'],['dusk','Сумерки'],['dawn','Рассвет']].map(([k,n])=>`<button class="${S.set.theme===k?'is-on':''}" data-act="set:theme" data-v="${k}">${n}</button>`).join('')}
    </div></div>
    <div class="field" style="margin-bottom:14px"><label>Плотность</label><div class="segment">
      ${[['cozy','Просторно'],['compact','Плотно']].map(([k,n])=>`<button class="${S.set.density===k?'is-on':''}" data-act="set:density" data-v="${k}">${n}</button>`).join('')}
    </div></div>
    <div class="field" style="margin-bottom:8px"><label>Начало недели</label><div class="segment">
      ${[[1,'Понедельник'],[0,'Воскресенье']].map(([k,n])=>`<button class="${S.set.week===k?'is-on':''}" data-act="set:week" data-v="${k}">${n}</button>`).join('')}
    </div></div>
    <div class="switch"><span class="switch__label"><b>Эмодзи в клетках</b><i>Крупные знаки смен</i></span><button class="toggle ${S.set.emoji?'is-on':''}" data-act="set:emoji" aria-label="Эмодзи"></button></div>
    <div class="switch"><span class="switch__label"><b>Отклик Telegram</b><i>Вибрация при действиях</i></span><button class="toggle ${S.set.haptics?'is-on':''}" data-act="set:haptics" aria-label="Вибрация"></button></div>
    <div class="switch"><span class="switch__label"><b>Анимации</b><i>Плавные переходы и фон</i></span><button class="toggle ${S.set.motion?'is-on':''}" data-act="set:motion" aria-label="Анимации"></button></div>
    <div class="sheet__foot"><button class="btn btn--block" data-act="set:reset"><svg><use href="#i-refresh"/></svg> Сбросить</button></div>`);
}
function sheetCalMenu(){
  openSheet(`<div class="sheet__head"><div><h3>Действия</h3><p>${MONTHS[S.cur.getMonth()]} ${S.cur.getFullYear()}</p></div>
    <button class="iconbtn" data-act="sheet:close" aria-label="Закрыть"><svg><use href="#i-x"/></svg></button></div>
    <div class="typelist">
      <button class="preset" data-act="sel:month"><span class="preset__e">🗓️</span><span class="preset__m"><b>Выбрать все дни месяца</b><span>для массового назначения</span></span></button>
      <button class="preset" data-act="cal:clear"><span class="preset__e">🧹</span><span class="preset__m"><b>Очистить месяц</b><span>убрать все отметки</span></span></button>
      <button class="preset" data-act="nav" data-view="pattern"><span class="preset__e">✨</span><span class="preset__m"><b>Построить автографик</b><span>цикл 2/2, 3/3, день-ночь</span></span></button>
    </div>`);
}

/* ============================================================
   MUTATIONS
   ============================================================ */
function snapshot(dates){
  const snap={};
  dates.forEach(k=>{ const d=fromIso(k); const c=S.cache.get(ck(d.getFullYear(),d.getMonth(),'personal'));
    snap[k]=c&&c.entries[k]?c.entries[k][0].type_id:null; });
  return snap;
}
async function reloadMonths(pairs){
  const uniq=[...new Set(pairs.map(([y,m])=>`${y}-${m}`))].map(s=>s.split('-').map(Number));
  uniq.forEach(([y,m])=>invalidate(y,m));
  await Promise.all(uniq.map(([y,m])=>loadMonth(y,m,'personal',null,true).catch(()=>{})));
  if(S.teams.length) await Promise.all(uniq.map(([y,m])=>loadMonth(y,m,'team',S.teamId,true).catch(()=>{})));
}
async function bulk(items,label,{undoable=true}={}){
  if(!items.length||S.busy) return;
  S.busy=true;
  const dates=[...new Set(items.map(keyOf))];
  const snap=snapshot(dates);
  const touched=items.map(i=>[i.year,i.month-1]);
  items.forEach(i=>{
    const t=i.shift_type_id!=null?typeById(i.shift_type_id):null;
    setLocal(keyOf(i),t?[{emoji:t.emoji,name:t.name,color:t.color_hex,type_id:t.id}]:[],i.year,i.month-1);
  });
  render(); buzz('success');
  try{
    await writeMany(items);
    await reloadMonths(touched);
    S.busy=false; render();
    const n=items.length;
    toast(label||`${n} ${plural(n,'день','дня','дней')} обновлено`,{kind:'ok',ttl:7000,action:undoable?{label:'Отменить',fn:async()=>{
      await bulk(Object.keys(snap).map(k=>itemOf(k,snap[k])),'Изменение отменено',{undoable:false});
    }}:null});
  }catch(e){
    await reloadMonths(touched);
    S.busy=false; render();
    toast('Не удалось сохранить: '+e.message,{kind:'err',ttl:6000});
  }
}
async function setDay(dateStr,tid){
  const d=fromIso(dateStr), t=typeById(tid);
  const prev=(peek(d.getFullYear(),d.getMonth(),'personal').entries[dateStr]||[])[0];
  setLocal(dateStr,t?[{emoji:t.emoji,name:t.name,color:t.color_hex,type_id:t.id}]:[],d.getFullYear(),d.getMonth());
  render(); pulse(dateStr); buzz('success');
  try{
    if(tid==null) await raw('/api/delete-shift',{method:'POST',body:JSON.stringify({year:d.getFullYear(),month:d.getMonth()+1,day:d.getDate()})});
    else await raw('/api/set-shift',{method:'POST',body:JSON.stringify({year:d.getFullYear(),month:d.getMonth()+1,day:d.getDate(),shift_type_id:tid})});
    await reloadMonths([[d.getFullYear(),d.getMonth()]]); render();
    if(tid==null&&prev) toast('День очищен',{kind:'ok',action:{label:'Вернуть',fn:()=>setDay(dateStr,prev.type_id)}});
  }catch(e){
    await reloadMonths([[d.getFullYear(),d.getMonth()]]); render();
    toast('Ошибка: '+e.message,{kind:'err'});
  }
}
function pulse(dateStr){
  const c=document.querySelector(`.cell[data-date="${dateStr}"]`);
  if(!c) return; const p=el('span','cell__pulse'); c.appendChild(p); setTimeout(()=>p.remove(),520);
}

/* ============================================================
   DRAG & DROP — window-level pointer tracking
   ============================================================ */
function bindDrag(container,selector,axis,onDone){
  if(!container) return;
  container.querySelectorAll(selector).forEach(node=>{
    const handle=node.querySelector('[data-handle]')||node;
    handle.onpointerdown=e=>{
      if(e.button!=null&&e.button!==0) return;
      if(e.target.closest('button')&&!e.target.closest('[data-handle]')) return;
      e.preventDefault();
      const pid=e.pointerId, start=axis==='x'?e.clientX:e.clientY;
      let moved=false;
      const move=ev=>{
        if(ev.pointerId!==pid) return;
        const pos=axis==='x'?ev.clientX:ev.clientY;
        if(Math.abs(pos-start)>4&&!moved){ moved=true; node.classList.add('dragging'); }
        if(!moved) return;
        ev.preventDefault();
        node.style.transform=axis==='x'?`translateX(${pos-start}px) scale(1.05)`:`translateY(${pos-start}px) scale(1.02)`;
        const siblings=[...container.querySelectorAll(selector)].filter(n=>n!==node);
        for(const s of siblings){
          const r=s.getBoundingClientRect();
          const mid=axis==='x'?r.left+r.width/2:r.top+r.height/2;
          const kids=[...container.children];
          const ni=kids.indexOf(node), si=kids.indexOf(s);
          if(pos<mid&&ni>si){ container.insertBefore(node,s); break; }
          if(pos>=mid&&ni<si){ container.insertBefore(node,s.nextSibling); break; }
        }
      };
      const up=ev=>{
        if(ev.pointerId!==pid) return;
        window.removeEventListener('pointermove',move);
        window.removeEventListener('pointerup',up);
        window.removeEventListener('pointercancel',up);
        node.classList.remove('dragging'); node.style.transform='';
        if(moved){
          buzz('sel');
          onDone([...container.querySelectorAll(selector)].map(n=>n.dataset.slot!=null?n.dataset.slot:n.dataset.row));
        }
      };
      window.addEventListener('pointermove',move,{passive:false});
      window.addEventListener('pointerup',up);
      window.addEventListener('pointercancel',up);
    };
  });
}

/* ============================================================
   ACTIONS
   ============================================================ */
async function ensureVisible(){
  const y=S.cur.getFullYear(), m=S.cur.getMonth();
  const jobs=[loadMonth(y,m,'personal')];
  const p=new Date(y,m-1,1), n=new Date(y,m+1,1);
  jobs.push(loadMonth(p.getFullYear(),p.getMonth(),'personal'));
  jobs.push(loadMonth(n.getFullYear(),n.getMonth(),'personal'));
  if(S.teams.length) jobs.push(loadMonth(y,m,'team',S.teamId));
  for(let i=1;i<S.range;i++){ const d=new Date(y,m-i,1); jobs.push(loadMonth(d.getFullYear(),d.getMonth(),'personal')); }
  try{ await Promise.all(jobs); }catch(e){ toast('Загрузка: '+e.message,{kind:'err'}); }
}
async function go(view){
  closeSheet();
  S.view=view; mount(view); syncNav();
  if(view==='team'&&!S.teams.length) await refreshTeams().catch(()=>{});
  await ensureVisible();
  render();
  $('stage').scrollTop=0;
}
async function shiftMonth(delta){
  S.cur=new Date(S.cur.getFullYear(),S.cur.getMonth()+delta,1);
  S.sel.days.clear();
  await ensureVisible(); render();
}
function fillYearStrip(){
  const y=S.cur.getFullYear(), jobs=[];
  for(let i=0;i<12;i++) if(!S.cache.has(ck(y,i,'personal'))) jobs.push(loadMonth(y,i,'personal').catch(()=>{}));
  if(!jobs.length) return;
  Promise.all(jobs).then(()=>{ if(S.view==='calendar') paintCalendar(); paintOverview(); }).catch(()=>{});
}

const ACT = {
  nav: b=>go(b.dataset.view),
  'sheet:close': ()=>closeSheet(),
  'theme:cycle': ()=>{ const o=['night','dusk','dawn']; S.set.theme=o[(o.indexOf(S.set.theme)+1)%3]; save(K.set,S.set); applySettings(); buzz('sel'); },
  'settings:open': ()=>sheetSettings(),
  'set:theme': b=>{ S.set.theme=b.dataset.v; save(K.set,S.set); applySettings(); sheetSettings(); },
  'set:density': b=>{ S.set.density=b.dataset.v; save(K.set,S.set); applySettings(); sheetSettings(); },
  'set:week': b=>{ S.set.week=+b.dataset.v; save(K.set,S.set); sheetSettings(); render(); },
  'set:emoji': ()=>{ S.set.emoji=!S.set.emoji; save(K.set,S.set); sheetSettings(); render(); },
  'set:haptics': ()=>{ S.set.haptics=!S.set.haptics; save(K.set,S.set); sheetSettings(); buzz('sel'); },
  'set:motion': ()=>{ S.set.motion=!S.set.motion; save(K.set,S.set); applySettings(); sheetSettings(); },
  'set:reset': ()=>{ S.set={theme:'night',density:'cozy',week:1,emoji:true,haptics:true,motion:true}; save(K.set,S.set); applySettings(); sheetSettings(); render(); toast('Настройки сброшены'); },

  'm:prev': ()=>shiftMonth(-1),
  'm:next': ()=>shiftMonth(1),
  'm:today': async()=>{ S.cur=new Date(); await ensureVisible(); render(); buzz('sel'); },
  'm:pick': async b=>{ S.cur=new Date(S.cur.getFullYear(),+b.dataset.m,1); S.sel.days.clear(); await ensureVisible(); render(); },
  'cal:menu': ()=>sheetCalMenu(),
  'cal:clear': async()=>{ closeSheet();
    const y=S.cur.getFullYear(), m=S.cur.getMonth(), e=peek(y,m,'personal').entries;
    const items=Object.keys(e).map(k=>itemOf(k,null));
    if(!items.length) return toast('Месяц уже пуст',{kind:'info'});
    await bulk(items,'Месяц очищен'); },
  'sel:month': ()=>{ closeSheet(); S.sel.on=true;
    const y=S.cur.getFullYear(), m=S.cur.getMonth();
    for(let d=1;d<=daysInMonth(y,m);d++) S.sel.days.add(iso(new Date(y,m,d)));
    render(); },
  day: b=>{ const k=b.dataset.date;
    if(S.sel.on){ S.sel.days.has(k)?S.sel.days.delete(k):S.sel.days.add(k); buzz('sel'); paintCalendar(); return; }
    sheetDay(k); },
  tday: b=>sheetTeamDay(b.dataset.date),
  'day:set': async b=>{ const ctx=S.sheetCtx; if(!ctx||!ctx.date) return; const k=ctx.date; closeSheet(); await setDay(k,+b.dataset.id); },
  'day:clear': async()=>{ const ctx=S.sheetCtx; if(!ctx||!ctx.date) return; const k=ctx.date; closeSheet(); await setDay(k,null); },
  'day:week': async()=>{ const ctx=S.sheetCtx; if(!ctx||!ctx.date) return; const k=ctx.date;
    const cur=(peek(fromIso(k).getFullYear(),fromIso(k).getMonth(),'personal').entries[k]||[])[0];
    if(!cur) return; closeSheet();
    const items=[]; for(let i=1;i<=7;i++){ const d=addDays(fromIso(k),i); items.push({year:d.getFullYear(),month:d.getMonth()+1,day:d.getDate(),shift_type_id:cur.type_id}); }
    await reloadMonths(items.map(i=>[i.year,i.month-1]));
    await bulk(items,'Продлено на 7 дней'); },

  'f:all': ()=>{ S.filter.clear(); paintCalendar(); },
  'f:type': b=>{ const id=+b.dataset.id; S.filter.has(id)?S.filter.delete(id):S.filter.add(id); buzz('sel'); paintCalendar(); },
  'view:save': ()=>{
    if(!S.filter.size) return toast('Сначала выбери фильтр',{kind:'info'});
    const names=[...S.filter].map(id=>typeById(id)).filter(Boolean).map(t=>t.name);
    S.saved.push({id:Date.now(),name:names.join(' + ').slice(0,24),ids:[...S.filter]});
    save(K.views,S.saved); paintCalendar(); toast('Вид сохранён'); },
  'view:apply': b=>{ const v=S.saved.find(x=>x.id===+b.dataset.id); if(!v)return; S.filter=new Set(v.ids); paintCalendar(); },
  'view:del': b=>{ S.saved=S.saved.filter(x=>x.id!==+b.dataset.id); save(K.views,S.saved); paintCalendar(); },

  'sel:toggle': ()=>{ S.sel.on=!S.sel.on; if(!S.sel.on) S.sel.days.clear(); buzz('sel'); paintCalendar(); },
  'sel:invert': ()=>{ const y=S.cur.getFullYear(), m=S.cur.getMonth();
    for(let d=1;d<=daysInMonth(y,m);d++){ const k=iso(new Date(y,m,d)); S.sel.days.has(k)?S.sel.days.delete(k):S.sel.days.add(k); }
    paintCalendar(); },
  'sel:apply': ()=>{
    const days=[...S.sel.days];
    if(!days.length) return toast('Выбери хотя бы один день',{kind:'info'});
    if(!S.types.length) return toast('Сначала создай тип смены',{kind:'info'});
    sheetPicker('Назначить смену',`${days.length} ${plural(days.length,'день','дня','дней')} выбрано`,'bulk:set',{days});
  },
  'bulk:set': async b=>{
    const ctx=S.sheetCtx;
    const days=ctx&&Array.isArray(ctx.days)?ctx.days.slice():[];
    const tid=+b.dataset.id;
    closeSheet();
    if(!days.length) return toast('Выбор потерялся — попробуй снова',{kind:'err'});
    S.sel.days.clear(); S.sel.on=false;
    await bulk(days.map(k=>itemOf(k,tid)));
  },
  'sel:clear': async()=>{ const days=[...S.sel.days]; if(!days.length) return;
    S.sel.days.clear(); S.sel.on=false; await bulk(days.map(k=>itemOf(k,null)),'Дни очищены'); },

  'p:add': ()=>sheetPicker('Добавить в цикл','шаг повторяющегося графика','p:pick'),
  'p:pick': b=>{ S.pattern.cycle.push(+b.dataset.id); closeSheet(); paintPattern(); buzz('sel'); },
  'p:rm': b=>{ S.pattern.cycle.splice(+b.dataset.i,1); paintPattern(); },
  'p:over': ()=>{ S.pattern.overwrite=!S.pattern.overwrite; paintPattern(); },
  'p:apply': async()=>{
    if(S.busy) return;
    await Promise.all(patternMonths().map(([y,m])=>loadMonth(y,m,'personal').catch(()=>{})));
    const items=patternItems();
    if(!items.length) return toast('Нечего заполнять — проверь цикл и даты',{kind:'info'});
    const d=fromIso(S.pattern.start);
    S.cur=new Date(d.getFullYear(),d.getMonth(),1);
    await bulk(items,'Автографик построен');
    await go('calendar');
  },
  'p:preset': async b=>{
    const p=PRESETS.find(x=>x.id===b.dataset.id); if(!p) return;
    closeSheet();
    const created=[];
    for(const [name,emoji,color,rest] of p.types){
      let t=S.types.find(x=>x.name.toLowerCase()===name.toLowerCase());
      if(!t){ t=await raw('/api/shift-types',{method:'POST',body:JSON.stringify({name,emoji,color_hex:color})}); S.types.push(t); syncOrder(); }
      S.rest[t.id]=rest; created.push(t.id);
    }
    save(K.rest,S.rest);
    S.pattern.cycle=p.cycle.map(i=>created[i]);
    await refreshTypes();
    await go('pattern');
    toast('Шаблон «'+p.title+'» готов — проверь и примени',{kind:'info',ttl:5200});
  },

  'tm:filter': b=>{ const id=+b.dataset.id; S.memberFilter.has(id)?S.memberFilter.delete(id):S.memberFilter.add(id); buzz('sel'); paintTeam(); },

  't:new': ()=>{ closeSheet(); sheetEditor(null); },
  't:edit': b=>{ closeSheet(); sheetEditor(+b.dataset.id); },
  'ed:emoji': b=>{ const c=S.sheetCtx; if(!c||!c.draft)return; c.draft.emoji=b.dataset.e; c.repaint(); },
  'ed:color': b=>{ const c=S.sheetCtx; if(!c||!c.draft)return; c.draft.color_hex=b.dataset.c; c.repaint(); },
  'ed:rest': ()=>{ const c=S.sheetCtx; if(!c)return; c.rest=!c.rest; c.repaint(); },
  'ed:save': async()=>{
    const c=S.sheetCtx; if(!c||!c.draft) return;
    const name=(c.draft.name||'').trim();
    if(!name) return toast('Введи название',{kind:'err'});
    const body={name,emoji:c.draft.emoji,color_hex:c.draft.color_hex};
    try{
      let id=c.id;
      if(id) await raw('/api/shift-types/'+id,{method:'PATCH',body:JSON.stringify(body)});
      else { const t=await raw('/api/shift-types',{method:'POST',body:JSON.stringify(body)}); id=t.id; }
      S.rest[id]=c.rest; save(K.rest,S.rest);
      await refreshTypes(); invalidateAll(); await ensureVisible();
      closeSheet(); render(); buzz('success'); toast('Смена сохранена');
    }catch(e){ toast('Ошибка: '+e.message,{kind:'err'}); }
  },
  't:del': async b=>{
    const id=+b.dataset.id, t=typeById(id); if(!t) return;
    const affected=[];
    S.cache.forEach((v,k)=>{ if(!k.includes('-personal-'))return;
      Object.keys(v.entries).forEach(dk=>{ if(v.entries[dk][0].type_id===id) affected.push(dk); }); });
    const snap=snapshot(affected), wasRest=isRest(t);
    closeSheet();
    try{
      await raw('/api/shift-types/'+id,{method:'DELETE'});
      S.types=S.types.filter(x=>x.id!==id); syncOrder();
      S.pattern.cycle=S.pattern.cycle.filter(x=>x!==id);
      S.filter.delete(id);
      invalidateAll(); await ensureVisible(); render(); buzz('warning');
      toast(`«${t.name}» удалена`,{kind:'ok',ttl:8000,action:{label:'Вернуть',fn:async()=>{
        const nt=await raw('/api/shift-types',{method:'POST',body:JSON.stringify({name:t.name,emoji:t.emoji,color_hex:t.color_hex})});
        S.rest[nt.id]=wasRest; save(K.rest,S.rest);
        await refreshTypes();
        const items=Object.keys(snap).filter(k=>snap[k]===id).map(k=>itemOf(k,nt.id));
        if(items.length) await bulk(items,'Смена восстановлена',{undoable:false});
        else { invalidateAll(); await ensureVisible(); render(); toast('Смена восстановлена'); }
      }}});
    }catch(e){ toast('Ошибка: '+e.message,{kind:'err'}); }
  },
  'ov:range': async b=>{ S.range=+b.dataset.n; await ensureVisible(); paintOverview(); },
};

const FIELD = {
  'p:start': i=>{ S.pattern.start=i.value||iso(new Date()); paintPattern(); },
  'p:len': i=>{ S.pattern.length=i.value; paintPattern(); },
  't:search': i=>{ S.search=i.value; paintTypes(); },
  't:sort': i=>{ S.sort=i.value; paintTypes(); },
  team: async i=>{ S.teamId=+i.value; S.memberFilter.clear(); await ensureVisible(); paintTeam(); },
  'ed:name': i=>{ const c=S.sheetCtx; if(!c||!c.draft)return; c.draft.name=i.value;
    const p=$('edPreview'); if(p){ p.querySelector('b').textContent=i.value||'Без названия'; } },
  'ed:custom': i=>{ const c=S.sheetCtx; if(!c||!c.draft)return; c.draft.color_hex=i.value;
    const p=$('edPreview'); if(p){ p.style.background=rgba(i.value,.26); p.style.borderColor=rgba(i.value,.8); }
    document.querySelectorAll('.swatches .sw').forEach(s=>{ if(!s.classList.contains('sw--custom')) s.classList.remove('is-on'); }); },
};

document.addEventListener('click',e=>{
  const b=e.target.closest('[data-act]'); if(!b) return;
  const fn=ACT[b.dataset.act]; if(!fn) return;
  e.preventDefault(); e.stopPropagation();
  Promise.resolve(fn(b)).catch(err=>toast('Ошибка: '+err.message,{kind:'err'}));
});
document.addEventListener('input',e=>{ const i=e.target.closest('[data-field]'); if(!i)return; const f=FIELD[i.dataset.field]; if(f) Promise.resolve(f(i)).catch(()=>{}); });
document.addEventListener('change',e=>{ const i=e.target.closest('[data-field]'); if(!i)return;
  if(i.dataset.field==='ed:custom'){ const c=S.sheetCtx; if(c&&c.repaint){ c.draft.color_hex=i.value; c.repaint(); } return; }
  const f=FIELD[i.dataset.field]; if(f) Promise.resolve(f(i)).catch(()=>{}); });
document.addEventListener('keydown',e=>{ if(e.key==='Escape') closeSheet(); });

/* ---------- desktop layout ---------- */
const mq=window.matchMedia('(min-width:1100px)');
function placeOverview(){
  const node=$('v-overview');
  if(mq.matches){ $('aside').appendChild(node); node.classList.add('is-active'); }
  else { $('stage').appendChild(node); node.classList.toggle('is-active',S.view==='overview'); }
}
const onMq=()=>{ placeOverview(); syncNav(); render(); };
mq.addEventListener?mq.addEventListener('change',onMq):mq.addListener(onMq);

/* ---------- boot ---------- */
async function boot(){
  S.set=Object.assign(S.set,load(K.set,{}));
  S.order=load(K.order,[]); S.saved=load(K.views,[]); S.rest=load(K.rest,{});
  applySettings(); buildNav(); mount('calendar'); placeOverview(); syncNav();
  $('calGrid').innerHTML=Array.from({length:35},()=>'<div class="cell skel"></div>').join('');

  if(tg){ try{ tg.ready(); tg.expand(); tg.disableVerticalSwipes&&tg.disableVerticalSwipes(); }catch(e){}
    if(tg.BackButton){ try{ tg.BackButton.onClick(()=>closeSheet()); }catch(e){} } }

  if(!INIT&&!DEV_ID) enterDemo();
  try{
    const me=await raw('/api/me'); S.uid=me.id; S.user=me;
    await refreshTypes(); await refreshTeams();
  }catch(e){ enterDemo(); try{ await refreshTypes(); await refreshTeams(); }catch(_){} }

  if(S.types.length&&!S.pattern.cycle.length){
    const rest=S.types.find(t=>isRest(t)), work=S.types.find(t=>!isRest(t));
    S.pattern.cycle = work&&rest ? [work.id,work.id,rest.id,rest.id] : [S.types[0].id];
  }
  S.cur=new Date();
  await ensureVisible();
  mount('overview'); render();
  setTimeout(fillYearStrip,600);
  if(!S.types.length) setTimeout(()=>toast('Начни с шаблона — «Смены» → 2 через 2',{kind:'info',ttl:6000}),900);
}
boot().catch(e=>toast('Запуск: '+e.message,{kind:'err',ttl:8000}));

})();