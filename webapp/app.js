/* ============================================================
   ShiftFlow Mini App — рабочие часы без обеда и выходных.
   ============================================================ */
(() => {
'use strict';

const tg = window.Telegram && window.Telegram.WebApp ? window.Telegram.WebApp : null;
const INIT = tg ? (tg.initData || '') : '';
const DEV_ID = new URLSearchParams(location.search).get('user_id');
const API = location.origin;

const K = { set:'sf.settings', order:'sf.order', views:'sf.views', demo:'sf.demo.v3' };
const MONTHS = ['январь','февраль','март','апрель','май','июнь','июль','август','сентябрь','октябрь','ноябрь','декабрь'];
const MONTHS_SHORT = ['янв','фев','мар','апр','май','июн','июл','авг','сен','окт','ноя','дек'];
const WD = ['пн','вт','ср','чт','пт','сб','вс'];
const WD_FULL = ['понедельник','вторник','среда','четверг','пятница','суббота','воскресенье'];
const PALETTE = ['#FFB020','#22D3EE','#34D399','#F0468C','#A78BFA','#60A5FA','#FB7185','#A3E635'];
const EMOJI = ['☀️','🌙','🛌','🌴','⚡','🏥','🚑','🍽️','🚗','📦','🎓','🏋️','✈️','💻','🔧','🛡️','💤','🎉'];
const HOURS_STEPS = [0,4,6,8,10,12,14,16,24];
const BREAK_STEPS = [0,15,30,45,60,90,120];
const REM_TIMES = ['08:00','12:00','18:00','20:00','21:00','22:00'];
const REST_WORDS = ['выход','отдых','отсып','отгул','свобод','rest','off','dayoff'];

const VIEWS = [
  { id:'calendar', icon:'i-cal',    label:'Календарь' },
  { id:'pattern',  icon:'i-wand',   label:'График' },
  { id:'team',     icon:'i-users',  label:'Команда' },
  { id:'types',    icon:'i-tag',    label:'Смены' },
  { id:'overview', icon:'i-chart',  label:'Обзор' },
];

const PRESETS = [
  { id:'2x2', emoji:'☀️', title:'2 через 2', desc:'12 ч − 1 ч обед · два выходных',
    types:[['День','☀️','#FFB020',12,60,'08:00'],['Выходной','🌴','#34D399',0,0,null]], cycle:[0,0,1,1] },
  { id:'dnov', emoji:'🌙', title:'День / Ночь / Отсыпной / Выходной', desc:'12 ч − 1 ч · отдых · отдых',
    types:[['День','☀️','#FFB020',12,60,'08:00'],['Ночь','🌙','#22D3EE',12,60,'20:00'],
           ['Отсыпной','🛌','#A78BFA',0,0,null],['Выходной','🌴','#34D399',0,0,null]], cycle:[0,1,2,3] },
  { id:'5x2', emoji:'⚡', title:'Пятидневка', desc:'8 ч − 1 ч обед · два выходных',
    types:[['Работа','⚡','#F0468C',8,60,'09:00'],['Выходной','🌴','#34D399',0,0,null]], cycle:[0,0,0,0,0,1,1] },
  { id:'3x3', emoji:'🔧', title:'3 через 3', desc:'12 ч − 45 мин · три свободных',
    types:[['Смена','🔧','#60A5FA',12,45,'08:00'],['Выходной','🌴','#34D399',0,0,null]], cycle:[0,0,0,1,1,1] },
];

const S = {
  mode:'live', view:'calendar', cur:new Date(),
  teams:[], teamId:null, memberFilter:new Set(),
  types:[], order:[], cache:new Map(),
  filter:new Set(), search:'', sort:'manual',
  sel:{ on:false, days:new Set() }, saved:[],
  pattern:{ cycle:[], start:iso(new Date()), length:'month', overwrite:true },
  patterns:[], range:1, srv:null, zones:[],
  set:{ theme:'night', density:'cozy', week:1, emoji:true, haptics:true, motion:true },
  sheetCtx:null, busy:false,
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
function readableOn(hex){
  const h=(hex||'#888888').replace('#','');
  const n=parseInt(h.length===3?h.split('').map(c=>c+c).join(''):h,16);
  const r=((n>>16)&255)/255, g=((n>>8)&255)/255, b=(n&255)/255;
  const lin=v=>v<=0.03928?v/12.92:Math.pow((v+0.055)/1.055,2.4);
  const L=0.2126*lin(r)+0.7152*lin(g)+0.0722*lin(b);
  return L>0.45?'#141018':'#FFFFFF';
}
function load(k,f){ try{ const v=localStorage.getItem(k); return v?JSON.parse(v):f; }catch(e){ return f; } }
function save(k,v){ try{ localStorage.setItem(k,JSON.stringify(v)); }catch(e){} }
function buzz(kind){ if(!S.set.haptics||!tg||!tg.HapticFeedback) return; try{ kind==='sel'?tg.HapticFeedback.selectionChanged():tg.HapticFeedback.notificationOccurred(kind); }catch(e){} }
function typeById(id){ return S.types.find(t=>t.id===id); }

/* --- рабочее время: единые правила --- */
function grossOf(t){ return t?Math.max(0,Number(t.hours||0)):0; }
function breakH(t){ if(!t) return 0; return Math.min(grossOf(t),Math.max(0,Number(t.break_minutes||0))/60); }
function isRest(t){
  if(!t) return false;
  if(t.is_rest) return true;
  if(grossOf(t)<=0) return true;
  const n=String(t.name||'').toLowerCase();
  return REST_WORDS.some(w=>n.includes(w));
}
function netOf(t){ return isRest(t)?0:Math.max(0,grossOf(t)-breakH(t)); }
function fmtH(h){ const n=Number(h||0); return `${(Math.round(n*10)/10).toLocaleString('ru-RU',{maximumFractionDigits:1})} ч`; }
function fmtMin(m){ m=Math.max(0,Math.round(Number(m||0))); if(!m) return 'без обеда';
  if(m%60===0) return `${m/60} ч обед`; if(m>60) return `${Math.floor(m/60)} ч ${m%60} мин обед`; return `${m} мин обед`; }
function breakLabel(m){ m=Math.max(0,Math.round(Number(m||0))); if(!m) return 'без обеда';
  if(m<60) return `${m} мин`; return m%60===0?`${m/60} ч`:`${Math.floor(m/60)} ч ${m%60} м`; }
function endTime(t){
  if(!t||!t.start_time||grossOf(t)<=0) return null;
  const [h,m]=String(t.start_time).split(':').map(Number);
  if(Number.isNaN(h)) return null;
  const total=h*60+(m||0)+Math.round(grossOf(t)*60);
  return `${String(Math.floor(total/60)%24).padStart(2,'0')}:${String(total%60).padStart(2,'0')}${total>=1440?' +1д':''}`;
}
function summary(t){
  if(isRest(t)) return 'выходной';
  const g=grossOf(t), b=breakH(t);
  return b>0?`${fmtH(g)} − ${fmtH(b)} = ${fmtH(netOf(t))}`:fmtH(netOf(t));
}
function cellLabel(entry){
  const t=typeById(entry.type_id)||entry;
  if(isRest(t)) return 'вых';
  const n=entry.net_hours!=null?Number(entry.net_hours):netOf(t);
  return fmtH(n);
}
function orderedTypes(){
  const map=new Map(S.types.map(t=>[t.id,t])); const out=[];
  S.order.forEach(id=>{ if(map.has(id)){ out.push(map.get(id)); map.delete(id); } });
  map.forEach(t=>out.push(t)); return out;
}
function syncOrder(){ const ids=S.types.map(t=>t.id); S.order=S.order.filter(i=>ids.includes(i)); ids.forEach(i=>{ if(!S.order.includes(i)) S.order.push(i); }); save(K.order,S.order); }
function fmtDate(d){ return `${d.getDate()} ${MONTHS[d.getMonth()]}`; }
function weekdayIdx(d){ return (d.getDay()+6)%7; }
function startIdx(){ return S.set.week===1?0:6; }
function itemOf(dateStr,tid){ const d=fromIso(dateStr); return {year:d.getFullYear(),month:d.getMonth()+1,day:d.getDate(),shift_type_id:tid}; }
function keyOf(i){ return `${i.year}-${String(i.month).padStart(2,'0')}-${String(i.day).padStart(2,'0')}`; }
function entryDTO(t){ return {emoji:t.emoji,name:t.name,color:t.color_hex,type_id:t.id,hours:grossOf(t),
  break_minutes:Number(t.break_minutes||0),net_hours:netOf(t),is_rest:isRest(t),start_time:t.start_time||null}; }

/* ---------- toast ---------- */
function toast(text,{kind='ok',action=null,ttl=4200}={}){
  const box=$('toasts');
  const t=el('div',`toast toast--${kind}`);
  const ic=kind==='err'?'i-x':kind==='info'?'i-spark':'i-check';
  t.innerHTML=`<div class="toast__i"><svg><use href="#${ic}"/></svg></div><div class="toast__t">${esc(text)}</div>`;
  let done=false;
  const kill=()=>{ if(done)return; done=true; t.classList.add('out'); setTimeout(()=>t.remove(),240); };
  if(action){ const b=el('button','toast__a',esc(action.label)); b.onclick=()=>{ kill(); Promise.resolve(action.fn()).catch(e=>toast('Ошибка: '+e.message,{kind:'err'})); }; t.appendChild(b); }
  const bar=el('div','toast__bar'); bar.style.animationDuration=ttl+'ms'; t.appendChild(bar);
  box.appendChild(t);
  const timer=setTimeout(kill,ttl);
  t.addEventListener('click',e=>{ if(e.target.closest('.toast__a'))return; clearTimeout(timer); kill(); });
  while(box.children.length>3) box.firstChild.remove();
}

/* ============================================================
   DEMO BACKEND
   ============================================================ */
const Demo = {
  data:null,
  init(){
    this.data=load(K.demo,null);
    if(this.data&&this.data.v===3) return;
    const types=[
      {id:1,name:'День',emoji:'☀️',color_hex:'#FFB020',hours:12,break_minutes:60,is_rest:false,start_time:'08:00'},
      {id:2,name:'Ночь',emoji:'🌙',color_hex:'#22D3EE',hours:12,break_minutes:60,is_rest:false,start_time:'20:00'},
      {id:3,name:'Отсыпной',emoji:'🛌',color_hex:'#A78BFA',hours:0,break_minutes:0,is_rest:true,start_time:null},
      {id:4,name:'Выходной',emoji:'🌴',color_hex:'#34D399',hours:0,break_minutes:0,is_rest:true,start_time:null},
      {id:5,name:'Подмена',emoji:'⚡',color_hex:'#F0468C',hours:8,break_minutes:30,is_rest:false,start_time:'09:00'},
    ];
    const entries={}, now=new Date(), cycle=[1,2,3,4];
    for(let off=-3;off<=3;off++){
      const base=new Date(now.getFullYear(),now.getMonth()+off,1);
      for(let d=1;d<=daysInMonth(base.getFullYear(),base.getMonth());d++){
        const dt=new Date(base.getFullYear(),base.getMonth(),d);
        const idx=Math.floor((dt-new Date(2024,0,1))/86400000);
        entries[iso(dt)]=cycle[((idx%4)+4)%4];
      }
    }
    entries[iso(addDays(now,2))]=5;
    const others={101:[2,1,4,4],102:[4,4,1,2],103:[1,1,4,4]}, team={};
    Object.keys(others).forEach(uid=>{
      team[uid]={}; const c=others[uid];
      for(let off=-1;off<=2;off++){
        const base=new Date(now.getFullYear(),now.getMonth()+off,1);
        for(let d=1;d<=daysInMonth(base.getFullYear(),base.getMonth());d++){
          const dt=new Date(base.getFullYear(),base.getMonth(),d);
          const idx=Math.floor((dt-new Date(2024,0,3))/86400000);
          team[uid][iso(dt)]=c[((idx%4)+4)%4];
        }
      }
    });
    this.data={ v:3, seq:100, pseq:10, types, entries, team, patterns:[],
      settings:{timezone:'Europe/Moscow',week_start:1,reminder_enabled:false,reminder_time:'20:00'},
      teams:[{id:1,name:'Бригада №4'}],
      people:[{id:101,name:'Аня Ковалёва',username:'anya_k'},{id:102,name:'Максим Орлов',username:'max_orlov'},{id:103,name:'Лера Ким',username:'lera_kim'}] };
    save(K.demo,this.data);
  },
  persist(){ save(K.demo,this.data); },
  t(id){ return this.data.types.find(x=>x.id===id); },
  dto(t){ return t?{emoji:t.emoji,name:t.name,color:t.color_hex,type_id:t.id,hours:grossOf(t),
    break_minutes:Number(t.break_minutes||0),net_hours:netOf(t),is_rest:isRest(t),start_time:t.start_time}:null; },
  rows(y,m){ const out=[]; Object.keys(this.data.entries).forEach(k=>{ const dt=fromIso(k);
    if(dt.getFullYear()===y&&dt.getMonth()===m){ const t=this.t(this.data.entries[k]); if(t) out.push([dt,t]); } }); return out; },
  stats(y,m){
    const rows=this.rows(y,m), prev=new Date(y,m-1,1), prevRows=this.rows(prev.getFullYear(),prev.getMonth());
    const by={}, weeks=[0,0,0,0,0];
    let net=0,gross=0,brk=0,work=0,rest=0;
    rows.forEach(([dt,t])=>{
      const n=netOf(t);
      if(isRest(t)) rest++; else { work++; net+=n; gross+=grossOf(t); brk+=breakH(t); }
      const it=by[t.id]||(by[t.id]={id:t.id,name:t.name,emoji:t.emoji,color:t.color_hex,is_rest:isRest(t),
        hours_each:grossOf(t),break_minutes:Number(t.break_minutes||0),net_each:n,count:0,hours:0});
      it.count++; it.hours+=n; weeks[Math.min(4,Math.floor((dt.getDate()-1)/7))]+=n;
    });
    const prevHours=prevRows.reduce((a,[,t])=>a+netOf(t),0);
    return {year:y,month:m+1,total_hours:net,gross_hours:gross,break_hours:brk,prev_hours:prevHours,
      delta_hours:net-prevHours,shifts:work,entries:rows.length,work_days:work,rest_days:rest,
      avg_hours:work?net/work:0,by_type:Object.values(by).sort((a,b)=>b.hours-a.hours||b.count-a.count),weeks};
  },
  handle(path,opts){
    const d=this.data, body=opts&&opts.body?JSON.parse(opts.body):null;
    const u=new URL(path,API), p=u.pathname, q=u.searchParams;
    if(p==='/api/me') return {id:0,username:'demo',first_name:'Гость'};
    if(p==='/api/settings'){
      if(opts&&opts.method==='PATCH'){ Object.assign(d.settings,body); this.persist(); }
      const s=d.settings;
      return {...s,timezone_label:s.timezone.split('/').pop().replace('_',' '),utc_offset:'UTC+3',local_time:new Date().toTimeString().slice(0,5)};
    }
    if(p==='/api/timezones') return [
      {id:'Europe/Kaliningrad',label:'Калининград',offset:'UTC+2'},{id:'Europe/Moscow',label:'Москва',offset:'UTC+3'},
      {id:'Europe/Samara',label:'Самара',offset:'UTC+4'},{id:'Asia/Yekaterinburg',label:'Екатеринбург',offset:'UTC+5'},
      {id:'Asia/Novosibirsk',label:'Новосибирск',offset:'UTC+7'},{id:'Asia/Krasnoyarsk',label:'Красноярск',offset:'UTC+7'},
      {id:'Asia/Irkutsk',label:'Иркутск',offset:'UTC+8'},{id:'Asia/Vladivostok',label:'Владивосток',offset:'UTC+10'},
      {id:'Europe/Kyiv',label:'Киев',offset:'UTC+2'},{id:'Europe/Minsk',label:'Минск',offset:'UTC+3'},
      {id:'Asia/Almaty',label:'Алматы',offset:'UTC+5'},{id:'Asia/Dubai',label:'Дубай',offset:'UTC+4'},
      {id:'Europe/Berlin',label:'Берлин',offset:'UTC+1'},{id:'UTC',label:'UTC',offset:'UTC+0'}];
    if(p==='/api/stats') return this.stats(+q.get('year'),+q.get('month')-1);
    if(p==='/api/teams') return d.teams.map(t=>({id:t.id,name:t.name}));
    if(p==='/api/patterns'){
      if(opts&&opts.method==='POST'){ const o={id:++d.pseq,name:body.name,cycle:body.cycle,months:body.months||1}; d.patterns.push(o); this.persist(); return o; }
      return d.patterns.map(x=>({...x}));
    }
    if(/^\/api\/patterns\/\d+\/apply$/.test(p)){
      const id=+p.split('/')[3], pat=d.patterns.find(x=>x.id===id);
      const start=fromIso(body.start), months=body.months||1;
      const end=new Date(start.getFullYear(),start.getMonth()+months,1);
      let n=0,hours=0;
      for(let dt=new Date(start),i=0; dt<end&&n<400; dt=addDays(dt,1),i++){
        const k=iso(dt);
        if(d.entries[k]&&!body.overwrite) continue;
        const tid=pat.cycle[i%pat.cycle.length];
        d.entries[k]=tid; n++; hours+=netOf(this.t(tid));
      }
      this.persist(); return {success:true,count:n,hours};
    }
    if(/^\/api\/patterns\/\d+$/.test(p)&&opts.method==='DELETE'){
      const id=+p.split('/').pop(); d.patterns=d.patterns.filter(x=>x.id!==id); this.persist(); return {success:true};
    }
    if(p==='/api/shift-types'){
      if(opts&&opts.method==='POST'){
        const t={id:++d.seq,hours:0,break_minutes:0,is_rest:false,start_time:null,...body};
        t.break_minutes=Math.min(Number(t.break_minutes||0),Math.round(Number(t.hours||0)*60));
        t.is_rest=!!body.is_rest||Number(t.hours||0)===0;
        d.types.push(t); this.persist(); return this.dto(t);
      }
      return d.types.map(t=>this.dto(t));
    }
    if(/^\/api\/shift-types\/\d+$/.test(p)){
      const id=+p.split('/').pop();
      if(opts.method==='PATCH'){
        const t=this.t(id); Object.assign(t,body);
        if(Number(t.hours||0)<=0) t.is_rest=true;
        t.break_minutes=Math.max(0,Math.min(Number(t.break_minutes||0),Math.round(Number(t.hours||0)*60)));
        this.persist(); return this.dto(t);
      }
      if(opts.method==='DELETE'){
        d.types=d.types.filter(x=>x.id!==id);
        Object.keys(d.entries).forEach(k=>{ if(d.entries[k]===id) delete d.entries[k]; });
        this.persist(); return {success:true};
      }
    }
    if(p==='/api/calendar'){
      const y=+q.get('year'), m=+q.get('month')-1, mode=q.get('mode')||'personal', shifts={};
      const inMonth=s=>{ const dt=fromIso(s); return dt.getFullYear()===y&&dt.getMonth()===m; };
      if(mode==='personal'){
        let total=0;
        Object.keys(d.entries).filter(inMonth).forEach(k=>{ const o=this.dto(this.t(d.entries[k])); if(o){ shifts[k]=o; total+=o.net_hours; } });
        return {mode,shifts,legend:[],members:[],total_net:total};
      }
      const legend=[], members=[{id:0,name:'Ты',username:'you'}].concat(d.people);
      let total=0; const mine=new Set();
      Object.keys(d.entries).filter(inMonth).forEach(k=>{ const o=this.dto(this.t(d.entries[k]));
        if(o){ (shifts[k]=shifts[k]||[]).push({...o,user:'Ты',user_id:0}); total+=o.net_hours; mine.add(`${o.emoji} ${o.name}`); } });
      legend.push({username:'Ты',shifts:[...mine].sort()});
      d.people.forEach(pr=>{
        const set=new Set();
        Object.keys(d.team[pr.id]||{}).filter(inMonth).forEach(k=>{
          const o=this.dto(this.t(d.team[pr.id][k])); if(!o)return;
          (shifts[k]=shifts[k]||[]).push({...o,user:pr.name,user_id:pr.id}); total+=o.net_hours; set.add(`${o.emoji} ${o.name}`);
        });
        legend.push({username:pr.name,shifts:[...set].sort()});
      });
      return {mode,shifts,legend,team:d.teams[0],members,total_net:total};
    }
    if(p==='/api/set-shift'){ d.entries[keyOf(body)]=body.shift_type_id; this.persist(); return {success:true,net_hours:netOf(this.t(body.shift_type_id))}; }
    if(p==='/api/delete-shift'){ delete d.entries[keyOf(body)]; this.persist(); return {success:true}; }
    if(p==='/api/bulk-shifts'){
      let hours=0;
      body.items.forEach(it=>{ const k=keyOf(it);
        if(it.shift_type_id==null) delete d.entries[k];
        else { d.entries[k]=it.shift_type_id; hours+=netOf(this.t(it.shift_type_id)); } });
      this.persist(); return {success:true,count:body.items.length,hours};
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
  if(!INIT&&DEV_ID) url+=(url.includes('?')?'&':'?')+'user_id='+DEV_ID;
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
async function writeMany(items){
  try{ return await raw('/api/bulk-shifts',{method:'POST',body:JSON.stringify({items})}); }
  catch(e){
    if(!/404|405|Not Found|Method Not Allowed/i.test(String(e.message))) throw e;
    for(const it of items){
      const payload={year:it.year,month:it.month,day:it.day};
      if(it.shift_type_id==null) await raw('/api/delete-shift',{method:'POST',body:JSON.stringify(payload)});
      else await raw('/api/set-shift',{method:'POST',body:JSON.stringify({...payload,shift_type_id:it.shift_type_id})});
    }
    return {success:true,count:items.length};
  }
}

/* ---------- data ---------- */
function normalize(payload){
  const out={}, src=payload.shifts||{};
  Object.keys(src).forEach(k=>{ const v=src[k]; out[k]=Array.isArray(v)?v:[v]; });
  return { entries:out, legend:payload.legend||[], members:payload.members||[], team:payload.team||null };
}
async function loadMonth(y,m,scope='personal',tid=S.teamId,force=false){
  const key=ck(y,m,scope,tid);
  if(!force&&S.cache.has(key)) return S.cache.get(key);
  const q=`/api/calendar?year=${y}&month=${m+1}&mode=${scope}${scope==='team'&&tid?`&team_id=${tid}`:''}`;
  const data=normalize(await raw(q));
  S.cache.set(key,data); return data;
}
function peek(y,m,scope='personal',tid=S.teamId){ return S.cache.get(ck(y,m,scope,tid))||{entries:{},legend:[],members:[]}; }
function setLocal(dateStr,arr,y,m){
  const key=ck(y,m,'personal'); const cur=S.cache.get(key)||{entries:{},legend:[],members:[]};
  const e={...cur.entries};
  if(!arr||!arr.length) delete e[dateStr]; else e[dateStr]=arr;
  S.cache.set(key,{...cur,entries:e});
}
async function refreshTypes(){ S.types=await raw('/api/shift-types'); syncOrder(); }
async function refreshTeams(){ S.teams=await raw('/api/teams'); if(!S.teamId&&S.teams.length) S.teamId=S.teams[0].id; }
async function refreshSettings(){ S.srv=await raw('/api/settings'); if(S.srv&&S.srv.week_start!=null){ S.set.week=S.srv.week_start; save(K.set,S.set); } }
async function refreshPatterns(){ try{ S.patterns=await raw('/api/patterns'); }catch(e){ S.patterns=[]; } }
async function patchSettings(patch){
  S.srv=await raw('/api/settings',{method:'PATCH',body:JSON.stringify(patch)});
  if(S.srv.week_start!=null){ S.set.week=S.srv.week_start; save(K.set,S.set); }
  render();
}
function invalidate(y,m){ [...S.cache.keys()].forEach(k=>{ if(k.startsWith(`${y}-${m}-`)) S.cache.delete(k); }); }
function invalidateAll(){ S.cache.clear(); }
function monthTotals(y,m){
  const e=peek(y,m,'personal').entries; let net=0,work=0,rest=0,brk=0;
  Object.values(e).forEach(a=>{ const t=typeById(a[0].type_id)||a[0];
    if(isRest(t)) rest++; else { work++; net+=netOf(t); brk+=breakH(t); } });
  return {net,work,rest,brk};
}

/* ============================================================
   RENDER
   ============================================================ */
function applySettings(){
  const r=document.documentElement;
  r.dataset.theme=S.set.theme; r.dataset.density=S.set.density; r.dataset.motion=S.set.motion?'on':'off';
  const ic=S.set.theme==='night'?'i-moon':S.set.theme==='dusk'?'i-dusk':'i-sun';
  $('themeBtn').innerHTML=`<svg><use href="#${ic}"/></svg>`;
  if(tg){ try{
    const c=S.set.theme==='dawn'?'#FFF7EE':S.set.theme==='dusk'?'#150A1E':'#08071A';
    tg.setHeaderColor&&tg.setHeaderColor(c); tg.setBackgroundColor&&tg.setBackgroundColor(c); tg.setBottomBarColor&&tg.setBottomBarColor(c);
  }catch(e){} }
}
function buildNav(){
  const html=VIEWS.map(v=>`<button class="tab" data-act="nav" data-view="${v.id}" aria-label="${v.label}"><svg><use href="#${v.icon}"/></svg><span>${v.label}</span></button>`).join('');
  $('rail').innerHTML=html; $('tabbar').innerHTML=html;
}
function syncNav(){
  document.querySelectorAll('.tab').forEach(b=>b.classList.toggle('is-active',b.dataset.view===S.view));
  document.querySelectorAll('.view').forEach(v=>v.classList.toggle('is-active',v.dataset.view===S.view));
  const subs={calendar:'ритм твоих смен',pattern:'автографик за секунды',team:'общий календарь',types:'смены, часы, обед',overview:'рабочие часы'};
  $('brandSub').textContent=subs[S.view]||'';
}
function mount(view){
  const host=$('v-'+view);
  if(!host||host.dataset.mounted==='1') return;
  host.dataset.mounted='1';
  if(view==='calendar') host.innerHTML=tplCalendar();
  if(view==='pattern') host.innerHTML=tplPattern();
  if(view==='team') host.innerHTML=tplTeam();
  if(view==='types') host.innerHTML=tplTypes();
  if(view==='overview') host.innerHTML=tplOverview();
}
function render(){
  syncNav();
  if(S.view==='calendar') paintCalendar();
  if(S.view==='pattern') paintPattern();
  if(S.view==='team') paintTeam();
  if(S.view==='types') paintTypes();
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
    <button class="chip" data-act="hours:open"><svg style="width:15px;height:15px"><use href="#i-clock"/></svg> Часы за месяц</button>
    <button class="chip" data-act="sel:toggle" id="selBtn"><svg style="width:15px;height:15px"><use href="#i-select"/></svg> Выбрать дни</button>
    <button class="chip" data-act="cal:menu"><svg style="width:15px;height:15px"><use href="#i-dots"/></svg> Ещё</button>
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
  const data=peek(y,m,'personal'), tot=monthTotals(y,m);
  $('calTitle').textContent=MONTHS[m];
  $('calSub').textContent=`${y} · ${fmtH(tot.net)} рабочих · ${tot.work} смен · ${tot.rest} вых`;

  $('yearStrip').innerHTML=MONTHS_SHORT.map((n,i)=>{
    const c=S.cache.get(ck(y,i,'personal'));
    const cnt=c?Object.keys(c.entries).length:0;
    const lvl=cnt===0?0:cnt<10?1:cnt<20?2:3;
    const dots=[0,1,2].map(k=>`<i class="${k<lvl?(lvl===3?'hi':'on'):''}"></i>`).join('');
    return `<button class="mpill ${i===m?'is-on':''}" data-act="m:pick" data-m="${i}"><b>${n}</b><span class="mpill__heat">${dots}</span></button>`;
  }).join('');

  const fkey=[...S.filter].sort().join();
  $('savedRow').innerHTML=S.saved.map(v=>`<span class="chip ${[...v.ids].sort().join()===fkey&&fkey?'is-on':''}" data-act="view:apply" data-id="${v.id}">${esc(v.name)}<span class="chip__x" data-act="view:del" data-id="${v.id}"><svg><use href="#i-x"/></svg></span></span>`).join('')
    +`<button class="chip" data-act="view:save"><svg style="width:14px;height:14px"><use href="#i-bookmark"/></svg> Сохранить вид</button>`;

  const types=orderedTypes();
  $('filterRow').style.display=types.length?'flex':'none';
  $('filterRow').innerHTML=types.length?`<button class="chip ${S.filter.size===0?'is-on':''}" data-act="f:all"><svg style="width:14px;height:14px"><use href="#i-filter"/></svg> Все</button>`+
    types.map(t=>`<button class="chip ${S.filter.has(t.id)?'is-on':''}" data-act="f:type" data-id="${t.id}"><i class="dot" style="background:${t.color_hex}"></i>${esc(t.name)} · ${isRest(t)?'вых':fmtH(netOf(t))}</button>`).join(''):'';

  $('calWd').innerHTML=weekdayRow();
  $('calGrid').innerHTML=gridHTML(y,m,data.entries,'personal');
  $('calLegend').innerHTML=types.map(t=>`<span class="lg"><i style="background:${t.color_hex}"></i>${t.emoji} ${esc(t.name)} · ${isRest(t)?'вых':fmtH(netOf(t))}</span>`).join('');
  $('selBtn').classList.toggle('is-on',S.sel.on);
  paintBulk();
}
function gridHTML(y,m,entries,scope){
  const off=(weekdayIdx(new Date(y,m,1))-startIdx()+7)%7;
  const n=daysInMonth(y,m), today=iso(new Date()), cells=[];
  for(let i=0;i<off;i++) cells.push('<div class="cell cell--empty"></div>');
  for(let d=1;d<=n;d++){
    const dt=new Date(y,m,d), key=iso(dt), arr=entries[key]||[];
    let cls='cell', style='', inner=`<span class="cell__n">${d}</span>`;
    if(weekdayIdx(dt)>=5) cls+=' we';
    if(key===today) cls+=' today';
    if(S.sel.on&&scope==='personal'&&S.sel.days.has(key)) cls+=' sel';

    if(arr.length&&scope==='personal'){
      const e=arr[0], t=typeById(e.type_id)||e;
      const color=t.color_hex||e.color;
      cls+=' has';
      style=`--c:${color};--ci:${readableOn(color)}`;
      inner+=`<span class="cell__chip">${S.set.emoji?`<span class="cell__e">${e.emoji}</span>`:''}<span class="cell__nm">${cellLabel(e)}</span></span>`;
      if(S.filter.size&&!S.filter.has(e.type_id)) cls+=' dim';
    }else if(arr.length){
      cls+=' multi';
      const bars=arr.slice(0,3).map(x=>`<i style="background:${x.color}"></i>`).join('');
      inner+=`<span class="cell__stack">${bars}</span>${arr.length>3?`<span class="cell__more">+${arr.length-3}</span>`:''}`;
      if(S.memberFilter.size&&!arr.some(x=>S.memberFilter.has(x.user_id))) cls+=' dim';
    }else{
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
    <button class="btn btn--sm btn--danger" data-act="sel:clear" ${n?'':'disabled'} aria-label="Очистить"><svg><use href="#i-trash"/></svg></button>
    <button class="iconbtn" data-act="sel:toggle" aria-label="Выйти"><svg><use href="#i-x"/></svg></button>
  </div>`;
}

/* ---------- pattern ---------- */
function tplPattern(){
  return `
  <div class="monthhead"><div class="monthhead__title"><h2>Автографик</h2><p>Цикл смен и рабочие часы</p></div></div>
  <div class="card pad">
    <div class="sec-title" style="margin-top:0"><h3>Цикл смен</h3><span class="tiny muted" id="cycleLen"></span></div>
    <div class="cycle" id="cycle"></div>
    <div class="scrollx" id="presetRow"></div>
    <div class="row" style="margin-top:6px">
      <button class="btn btn--sm" data-act="p:save"><svg><use href="#i-bookmark"/></svg> Сохранить цикл</button>
      <button class="btn btn--sm btn--ghost" data-act="p:clear">Очистить</button>
    </div>
  </div>
  <div class="card pad" style="margin-top:12px">
    <div class="sec-title" style="margin-top:0"><h3>Сохранённые паттерны</h3></div>
    <div id="patList"></div>
  </div>
  <div class="card pad" style="margin-top:12px">
    <div class="formgrid">
      <div class="field"><label>Старт</label><input type="date" class="input" id="pStart" data-field="p:start"></div>
      <div class="field"><label>Длина</label>
        <select class="select" id="pLen" data-field="p:len">
          <option value="month">До конца месяца</option><option value="3">3 месяца</option>
          <option value="6">6 месяцев</option><option value="12">12 месяцев</option>
        </select></div>
    </div>
    <div class="switch" style="margin-top:6px">
      <span class="switch__label"><b>Перезаписывать занятое</b><i>Иначе пропускаем дни со сменой</i></span>
      <button class="toggle" id="pOver" data-act="p:over" aria-label="Перезаписывать"></button>
    </div>
  </div>
  <div class="card pad" style="margin-top:12px">
    <div class="sec-title" style="margin-top:0"><h3>Предпросмотр</h3><span class="tiny muted" id="pSummary"></span></div>
    <div class="preview" id="pPreview"></div>
    <button class="btn btn--primary btn--block" data-act="p:apply" id="pApply"><svg><use href="#i-spark"/></svg> <span>Заполнить</span></button>
  </div>`;
}
function patternRange(){
  const start=fromIso(S.pattern.start);
  const end=S.pattern.length==='month'?new Date(start.getFullYear(),start.getMonth()+1,0)
    :new Date(start.getFullYear(),start.getMonth()+(+S.pattern.length),0);
  return {start,end};
}
function patternMonths(){
  const {start,end}=patternRange(), out=[];
  for(let d=new Date(start.getFullYear(),start.getMonth(),1); d<=end; d=new Date(d.getFullYear(),d.getMonth()+1,1)) out.push([d.getFullYear(),d.getMonth()]);
  return out;
}
function patternItems(){
  const c=S.pattern.cycle; if(!c.length) return [];
  const {start,end}=patternRange(); const items=[]; let i=0;
  for(let d=new Date(start); d<=end; d=addDays(d,1),i++){
    if(items.length>=400) break;
    const key=iso(d), tid=c[i%c.length];
    const cached=S.cache.get(ck(d.getFullYear(),d.getMonth(),'personal'));
    if(!S.pattern.overwrite&&cached&&cached.entries[key]) continue;
    items.push({year:d.getFullYear(),month:d.getMonth()+1,day:d.getDate(),shift_type_id:tid});
  }
  return items;
}
function paintPattern(){
  const c=S.pattern.cycle;
  const cycHours=c.reduce((a,id)=>a+netOf(typeById(id)),0);
  $('cycleLen').textContent=c.length?`${c.length} ${plural(c.length,'шаг','шага','шагов')} · ${fmtH(cycHours)}`:'пусто';
  $('cycle').innerHTML=c.map((tid,i)=>{
    const t=typeById(tid); if(!t) return '';
    return `<div class="slot" data-slot="${i}" style="--c:${t.color_hex};--ci:${readableOn(t.color_hex)}">
      <span class="slot__i">${i+1}</span><span class="slot__e">${t.emoji}</span>
      <span class="slot__n">${esc(t.name)}</span><span class="slot__h">${isRest(t)?'вых':fmtH(netOf(t))}</span>
      <button class="slot__x" data-act="p:rm" data-i="${i}" aria-label="Убрать шаг"><svg><use href="#i-x"/></svg></button></div>`;
  }).join('')+`<button class="slot slot--add" data-act="p:add" aria-label="Добавить шаг"><svg style="width:22px;height:22px"><use href="#i-plus"/></svg></button>`;
  $('presetRow').innerHTML=PRESETS.map(p=>`<button class="chip" data-act="p:preset" data-id="${p.id}">${p.emoji} ${esc(p.title)}</button>`).join('');

  $('patList').innerHTML=S.patterns.length?`<div class="typelist" style="margin-top:0">${S.patterns.map(p=>{
    const signs=p.cycle.map(id=>{const t=typeById(id);return t?t.emoji:'⚠️';}).join(' ');
    const h=p.cycle.reduce((a,id)=>a+netOf(typeById(id)),0);
    return `<div class="trow"><span class="trow__sw" style="background:var(--surface-2);border:1px solid var(--line)">🔁</span>
      <span class="trow__meta"><b>${esc(p.name)}</b><span>${signs} · ${fmtH(h)} за цикл</span></span>
      <span class="trow__acts">
        <button class="iconbtn" data-act="p:run" data-id="${p.id}" aria-label="Применить"><svg><use href="#i-spark"/></svg></button>
        <button class="iconbtn" data-act="p:load" data-id="${p.id}" aria-label="Загрузить"><svg><use href="#i-edit"/></svg></button>
        <button class="iconbtn" data-act="p:del" data-id="${p.id}" aria-label="Удалить"><svg><use href="#i-trash"/></svg></button>
      </span></div>`;
  }).join('')}</div>`:'<p class="tiny muted">Собери цикл выше и сохрани — потом применишь в один тап.</p>';

  $('pStart').value=S.pattern.start; $('pLen').value=S.pattern.length;
  $('pOver').classList.toggle('is-on',S.pattern.overwrite);
  const {start}=patternRange();
  $('pPreview').innerHTML=Array.from({length:21},(_,i)=>{
    const d=addDays(start,i), t=c.length?typeById(c[i%c.length]):null;
    return `<div class="pv ${weekdayIdx(d)>=5?'we':''}" style="${t?`background:${rgba(t.color_hex,.3)};border-color:${t.color_hex}`:''}"><b>${d.getDate()}</b><span>${t?t.emoji:'·'}</span></div>`;
  }).join('');
  const items=patternItems();
  const totalH=items.reduce((a,i)=>a+netOf(typeById(i.shift_type_id)),0);
  const workN=items.filter(i=>!isRest(typeById(i.shift_type_id))).length;
  $('pSummary').textContent=items.length?`${workN} рабочих · ${fmtH(totalH)}`:'первые 21 день';
  const btn=$('pApply');
  btn.disabled=!items.length||S.busy;
  btn.querySelector('span').textContent=items.length?`Заполнить ${items.length} ${plural(items.length,'день','дня','дней')} · ${fmtH(totalH)}`:'Добавь смены в цикл';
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
  const y=S.cur.getFullYear(), m=S.cur.getMonth(), host=$('teamBody');
  if(!S.teams.length){
    $('teamTitle').textContent='Команда'; $('teamSub').textContent='нет команд';
    host.innerHTML=`<div class="card empty">
      <div class="empty__art">👥</div><h3>Команды пока нет</h3>
      <p>Общий календарь создаётся в чате с ботом — там же появится ссылка-приглашение.</p>
      <div class="note" style="text-align:left"><svg><use href="#i-spark"/></svg><div><p><b>Как пригласить</b></p>
      <ol><li>Открой бота и нажми «👥 Мои команды»</li><li>Создай команду и нажми «📤 Поделиться»</li><li>Друг перейдёт по ссылке — и вы увидите смены друг друга</li></ol></div></div>
    </div>`;
    return;
  }
  const data=peek(y,m,'team',S.teamId);
  const team=S.teams.find(t=>t.id===S.teamId)||S.teams[0];
  $('teamTitle').textContent=team.name;
  const perMember={}; let teamNet=0;
  Object.values(data.entries).forEach(a=>a.forEach(x=>{
    const t=typeById(x.type_id)||x; const n=netOf(t);
    perMember[x.user_id]=(perMember[x.user_id]||0)+n; teamNet+=n;
  }));
  $('teamSub').textContent=`${MONTHS[m]} ${y} · ${fmtH(teamNet)} рабочих у всех`;
  const members=data.members||[];
  host.innerHTML=`
    <div class="field" style="margin-bottom:12px"><label>Команда</label>
      <select class="select" data-field="team">${S.teams.map(t=>`<option value="${t.id}" ${t.id===S.teamId?'selected':''}>${esc(t.name)}</option>`).join('')}</select>
    </div>
    ${members.length?`<div class="scrollx">${members.map(p=>`<button class="chip ${S.memberFilter.has(p.id)?'is-on':''}" data-act="tm:filter" data-id="${p.id}">${esc(p.name||p.username||('id'+p.id))} · ${fmtH(perMember[p.id]||0)}</button>`).join('')}</div>`:''}
    <div class="card gridwrap">
      <div class="weekdays">${weekdayRow()}</div>
      <div class="grid">${gridHTML(y,m,data.entries,'team')}</div>
    </div>
    <div class="sec-title"><h3>Рабочие часы участников</h3></div>
    <div class="typelist">${members.map((p,i)=>`<div class="member">
      <div class="avatar" style="background:linear-gradient(140deg,${PALETTE[i%PALETTE.length]},${PALETTE[(i+3)%PALETTE.length]})">${esc((p.name||p.username||'?')[0].toUpperCase())}</div>
      <div class="member__meta"><b>${esc(p.name||p.username)}</b><span>${fmtH(perMember[p.id]||0)} в этом месяце</span></div>
    </div>`).join('')||'<p class="tiny muted">Пока никто не отметил смены.</p>'}</div>`;
}

/* ---------- types ---------- */
function tplTypes(){
  return `
  <div class="monthhead"><div class="monthhead__title"><h2>Смены</h2><p>Длительность и обед</p></div>
    <button class="btn btn--primary btn--sm" data-act="t:new"><svg><use href="#i-plus"/></svg> Новая</button>
  </div>
  <div class="row" style="gap:8px">
    <div class="search"><svg><use href="#i-search"/></svg><input class="input" id="tSearch" placeholder="Поиск смены" data-field="t:search"></div>
    <select class="select select--sort" data-field="t:sort" id="tSort" aria-label="Сортировка">
      <option value="manual">Вручную</option><option value="name">По имени</option>
      <option value="hours">По часам</option><option value="usage">По частоте</option>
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
      <p>Начни с шаблона — смены с часами и обедом создадутся сами.</p>
      <div class="presets">${PRESETS.map(p=>`<button class="preset" data-act="p:preset" data-id="${p.id}"><span class="preset__e">${p.emoji}</span><span class="preset__m"><b>${esc(p.title)}</b><span>${esc(p.desc)}</span></span><svg><use href="#i-right"/></svg></button>`).join('')}</div>
      <button class="btn btn--block" style="margin-top:12px" data-act="t:new"><svg><use href="#i-plus"/></svg> Создать вручную</button>
    </div>`;
    return;
  }
  const use=usageMap();
  let list=orderedTypes();
  if(S.sort==='name') list=[...list].sort((a,b)=>a.name.localeCompare(b.name,'ru'));
  if(S.sort==='hours') list=[...list].sort((a,b)=>netOf(b)-netOf(a));
  if(S.sort==='usage') list=[...list].sort((a,b)=>(use[b.id]||0)-(use[a.id]||0));
  const q=S.search.trim().toLowerCase();
  if(q) list=list.filter(t=>t.name.toLowerCase().includes(q));
  const draggable=S.sort==='manual'&&!q;
  host.innerHTML=`<div class="typelist" id="typeList">${list.map(t=>`
    <div class="trow" data-row="${t.id}">
      ${draggable?`<span class="trow__handle" data-handle aria-hidden="true"><svg><use href="#i-drag"/></svg></span>`:''}
      <span class="trow__sw" style="background:${t.color_hex};color:${readableOn(t.color_hex)}">${t.emoji}</span>
      <span class="trow__meta"><b>${esc(t.name)} ${isRest(t)?'<span class="badge-rest">выходной</span>':`<span class="badge-hours">${fmtH(netOf(t))}</span>`}</b>
        <span>${isRest(t)?'в зачёт не идёт':`${fmtH(grossOf(t))} − ${fmtMin(Number(t.break_minutes||0))}`}${t.start_time?` · ${t.start_time}${endTime(t)?'–'+endTime(t):''}`:''}</span></span>
      <span class="trow__acts">
        <button class="iconbtn" data-act="t:edit" data-id="${t.id}" aria-label="Изменить"><svg><use href="#i-edit"/></svg></button>
        <button class="iconbtn" data-act="t:del" data-id="${t.id}" aria-label="Удалить"><svg><use href="#i-trash"/></svg></button>
      </span>
    </div>`).join('')||'<p class="tiny muted" style="padding:14px 2px">Ничего не найдено.</p>'}</div>
    <p class="tiny muted" style="margin:12px 2px">Обед вычитается из часов, выходные не считаются. ${draggable?'Перетаскивай за ⠿.':''}</p>`;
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
  const counts={}; let work=0,rest=0,hours=0,brk=0;
  Object.values(entries).forEach(a=>{ const t=typeById(a[0].type_id)||a[0]; if(!t)return;
    counts[t.id]=(counts[t.id]||0)+1;
    if(isRest(t)) rest++; else { work++; hours+=netOf(t); brk+=breakH(t); } });
  const keys=Object.keys(entries).sort();
  let best=0,run=0,prev=null;
  keys.forEach(k=>{ const t=typeById(entries[k][0].type_id); if(!t)return;
    if(!isRest(t)){ run=(prev&&(fromIso(k)-fromIso(prev))===86400000)?run+1:1; best=Math.max(best,run); } else run=0;
    prev=k; });
  const today=new Date(); today.setHours(0,0,0,0);
  let next=null;
  for(let i=0;i<120;i++){ const d=addDays(today,i), c=S.cache.get(ck(d.getFullYear(),d.getMonth(),'personal'));
    if(!c) continue; const a=c.entries[iso(d)]; if(a){ const t=typeById(a[0].type_id); if(t&&!isRest(t)){ next={d,t,i}; break; } } }
  const list=Object.keys(counts).map(id=>({t:typeById(+id),n:counts[id]})).filter(x=>x.t);
  const workList=list.filter(x=>!isRest(x.t)).sort((a,b)=>b.n*netOf(b.t)-a.n*netOf(a.t));
  const R=52,C=2*Math.PI*R; let acc=0;
  const totalDays=work+rest;
  const rings=list.sort((a,b)=>b.n-a.n).map(x=>{ const frac=x.n/(totalDays||1);
    const seg=`<circle cx="66" cy="66" r="${R}" stroke="${x.t.color_hex}" stroke-dasharray="${(frac*C).toFixed(2)} ${C.toFixed(2)}" stroke-dashoffset="${(-acc*C).toFixed(2)}" fill="none"/>`;
    acc+=frac; return seg; }).join('');
  const mh=monthTotals(S.cur.getFullYear(),S.cur.getMonth());
  const maxH=Math.max(...workList.map(x=>x.n*netOf(x.t)),1);
  host.innerHTML=`
    <div class="sec-title" style="margin-top:0"><h3>Обзор</h3>
      <div class="segment" style="padding:3px">
        ${[1,3,6].map(n=>`<button class="${S.range===n?'is-on':''}" data-act="ov:range" data-n="${n}" style="padding:6px 9px;font-size:12px">${n} мес</button>`).join('')}
      </div>
    </div>
    <button class="hourscard" data-act="hours:open">
      <span class="hourscard__l"><span class="tiny muted">Рабочие часы за ${MONTHS[S.cur.getMonth()]}</span>
        <b>${fmtH(mh.net)}</b>
        <i>${mh.work} смен · ${mh.rest} вых${mh.brk?` · обед ${fmtH(mh.brk)}`:''}</i></span>
      <span class="hourscard__r"><svg><use href="#i-right"/></svg></span>
    </button>
    <div class="kpis" style="margin-top:10px">
      <div class="kpi kpi--a"><span>Рабочих смен</span><b>${work}</b><i>за ${S.range} ${plural(S.range,'месяц','месяца','месяцев')}</i></div>
      <div class="kpi kpi--b"><span>Часы</span><b>${Math.round(hours)}</b><i>${fmtH(hours)} без обеда</i></div>
      <div class="kpi kpi--c"><span>Выходных</span><b>${rest}</b><i>в зачёт не идут</i></div>
      <div class="kpi kpi--d"><span>Серия</span><b>${best}</b><i>${plural(best,'день','дня','дней')} подряд</i></div>
    </div>
    ${next?`<div class="nextcard" style="margin-top:12px"><span class="nextcard__e">${next.t.emoji}</span><div><b>${esc(next.t.name)} · ${fmtDate(next.d)}</b><span>${next.i===0?'сегодня':next.i===1?'завтра':`через ${next.i} ${plural(next.i,'день','дня','дней')}`}${next.t.start_time?` · с ${next.t.start_time}`:''} · ${fmtH(netOf(next.t))}</span></div></div>`:''}
    <div class="sec-title"><h3>Дни по типам</h3></div>
    <div class="card pad">
      ${totalDays?`<div class="donutwrap">
        <div class="donut"><svg viewBox="0 0 132 132"><circle cx="66" cy="66" r="${R}" stroke="var(--surface-2)" fill="none"/>${rings}</svg>
          <div class="donut__c"><b>${totalDays}</b><span>дней</span></div></div>
        <div class="dlegend">${list.map(x=>`<div class="dl"><i style="background:${x.t.color_hex}"></i><b>${esc(x.t.name)}</b><span>${x.n}</span></div>`).join('')}</div>
      </div>`:'<p class="tiny muted">Отметь смены — здесь появится аналитика.</p>'}
    </div>
    <div class="sec-title"><h3>Рабочие часы по типам</h3></div>
    <div class="card pad"><div class="bars">
      ${workList.map(x=>{ const h=x.n*netOf(x.t);
        return `<div><div class="bar__top"><b>${x.t.emoji} ${esc(x.t.name)}</b><span>${x.n} × ${fmtH(netOf(x.t))} = ${fmtH(h)}</span></div>
        <div class="bar__track"><div class="bar__fill" style="width:${Math.max(4,h/maxH*100)}%;background:${x.t.color_hex}"></div></div></div>`;
      }).join('')||'<p class="tiny muted">Рабочих смен пока нет.</p>'}
    </div>${brk?`<p class="tiny muted" style="margin-top:12px">🍽 Обеды за период: ${fmtH(brk)} — в часы не входят.</p>`:''}</div>`;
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
function repaintSheet(html){ const sh=$('sheetRoot').querySelector('.sheet'); if(sh) sh.innerHTML='<div class="sheet__grab"></div>'+html; }
function typeButtons(current,act){
  const list=orderedTypes();
  if(!list.length) return `<p class="tiny muted">Сначала создай смену.</p>`;
  return `<div class="typegrid">${list.map(t=>`<button class="tbtn ${current===t.id?'is-current':''}" data-act="${act}" data-id="${t.id}" style="--c:${t.color_hex};--ci:${readableOn(t.color_hex)}"><span>${t.emoji}</span><b>${esc(t.name)}<i class="tbtn__h">${isRest(t)?'выходной':fmtH(netOf(t))}</i></b></button>`).join('')}</div>`;
}
function sheetDay(dateStr){
  const d=fromIso(dateStr);
  const cur=(peek(d.getFullYear(),d.getMonth(),'personal').entries[dateStr]||[])[0];
  const t=cur?(typeById(cur.type_id)||cur):null;
  openSheet(`
    <div class="sheet__head"><div><h3>${d.getDate()} ${MONTHS[d.getMonth()]}</h3><p>${WD_FULL[weekdayIdx(d)]} · ${d.getFullYear()}</p></div>
      <button class="iconbtn" data-act="sheet:close" aria-label="Закрыть"><svg><use href="#i-x"/></svg></button></div>
    ${t?`<div class="previewchip" style="--c:${t.color_hex};--ci:${readableOn(t.color_hex)};margin-bottom:12px">
      <span>${t.emoji}</span><b>${esc(t.name)}</b><div style="flex:1"></div>
      <span class="tiny">${isRest(t)?'выходной':summary(t)}</span></div>
      ${!isRest(t)&&t.start_time?`<p class="tiny muted" style="margin:-6px 0 12px 2px">🕒 ${t.start_time}${endTime(t)?' → '+endTime(t):''} · ${fmtMin(Number(t.break_minutes||0))}</p>`:''}`:''}
    ${typeButtons(cur?cur.type_id:null,'day:set')}
    <div class="sheet__foot">
      ${cur?`<button class="btn btn--danger" data-act="day:clear"><svg><use href="#i-trash"/></svg> Очистить</button>
      <button class="btn" data-act="day:week"><svg><use href="#i-wand"/></svg> +7 дней</button>`
      :`<button class="btn btn--block" data-act="sheet:close">Закрыть</button>`}
    </div>`,{date:dateStr});
}
function sheetTeamDay(dateStr){
  const d=fromIso(dateStr), arr=peek(d.getFullYear(),d.getMonth(),'team',S.teamId).entries[dateStr]||[];
  const total=arr.reduce((a,x)=>a+netOf(typeById(x.type_id)||x),0);
  openSheet(`<div class="sheet__head"><div><h3>${d.getDate()} ${MONTHS[d.getMonth()]}</h3><p>${fmtH(total)} рабочих у команды</p></div>
    <button class="iconbtn" data-act="sheet:close" aria-label="Закрыть"><svg><use href="#i-x"/></svg></button></div>
    <div class="daylist">${arr.map(x=>{ const t=typeById(x.type_id)||x;
      return `<div class="member"><span class="trow__sw" style="background:${x.color};color:${readableOn(x.color)}">${x.emoji}</span>
      <span class="member__meta"><b>${esc(x.user||'—')}</b><span>${esc(x.name)} · ${isRest(t)?'выходной':fmtH(netOf(t))}</span></span></div>`;
    }).join('')||'<p class="tiny muted">В этот день смен нет.</p>'}</div>`,{date:dateStr});
}
function sheetPicker(title,subtitle,act,ctx){
  openSheet(`<div class="sheet__head"><div><h3>${esc(title)}</h3><p>${esc(subtitle)}</p></div>
    <button class="iconbtn" data-act="sheet:close" aria-label="Закрыть"><svg><use href="#i-x"/></svg></button></div>${typeButtons(null,act)}`,ctx);
}

/* ---------- окно часов ---------- */
async function sheetHours(y,m){
  openSheet(`<div class="sheet__head"><div><h3>Часы за месяц</h3><p>${MONTHS[m]} ${y}</p></div>
    <button class="iconbtn" data-act="sheet:close" aria-label="Закрыть"><svg><use href="#i-x"/></svg></button></div>
    <div class="loader">Считаю рабочие часы…</div>`,{y,m,kind:'hours'});
  let st;
  try{ st=await raw(`/api/stats?year=${y}&month=${m+1}`); }
  catch(e){ repaintSheet(`<div class="sheet__head"><div><h3>Часы за месяц</h3><p>ошибка</p></div>
    <button class="iconbtn" data-act="sheet:close"><svg><use href="#i-x"/></svg></button></div><p class="tiny muted">${esc(e.message)}</p>`); return; }
  const work=st.by_type.filter(x=>!x.is_rest);
  const rests=st.by_type.filter(x=>x.is_rest);
  const max=Math.max(...work.map(x=>x.hours),1);
  const wmax=Math.max(...st.weeks,1);
  const delta=st.delta_hours;
  const deltaTxt=st.prev_hours?`${delta>=0?'+':'−'}${fmtH(Math.abs(delta))} к ${MONTHS[m===0?11:m-1]}`:'первый месяц с данными';
  repaintSheet(`
    <div class="sheet__head"><div><h3>Часы за месяц</h3><p>${MONTHS[m]} ${y} · без обеда и выходных</p></div>
      <button class="iconbtn" data-act="sheet:close" aria-label="Закрыть"><svg><use href="#i-x"/></svg></button></div>
    <div class="hoursnav">
      <button class="iconbtn" data-act="hours:prev" aria-label="Предыдущий"><svg><use href="#i-left"/></svg></button>
      <div class="hoursnav__big"><b>${fmtH(st.total_hours)}</b><span>${deltaTxt}</span></div>
      <button class="iconbtn" data-act="hours:next" aria-label="Следующий"><svg><use href="#i-right"/></svg></button>
    </div>
    <div class="kpis" style="margin-top:14px">
      <div class="kpi kpi--a"><span>Рабочих смен</span><b>${st.work_days}</b><i>средняя ${fmtH(st.avg_hours)}</i></div>
      <div class="kpi kpi--b"><span>На работе</span><b>${Math.round(st.gross_hours)}</b><i>часов всего</i></div>
      <div class="kpi kpi--c"><span>Обеды</span><b>${Math.round(st.break_hours*10)/10}</b><i>не считаются</i></div>
      <div class="kpi kpi--d"><span>Выходных</span><b>${st.rest_days}</b><i>дней отдыха</i></div>
    </div>
    <div class="formula">
      <span>${fmtH(st.gross_hours)} на работе</span><b>−</b><span>${fmtH(st.break_hours)} обед</span>
      <b>=</b><span class="formula__res">${fmtH(st.total_hours)} в зачёт</span>
    </div>
    <div class="sec-title"><h3>Рабочие смены</h3></div>
    ${work.length?`<div class="hourstable">${work.map(x=>`
      <div class="hoursrow">
        <span class="hoursrow__e" style="background:${x.color};color:${readableOn(x.color)}">${x.emoji}</span>
        <span class="hoursrow__m"><b>${esc(x.name)}</b>
          <span>${x.count} × ${fmtH(x.net_each)}${x.break_minutes?` (${fmtH(x.hours_each)} − ${breakLabel(x.break_minutes)})`:''}</span>
          <span class="bar__track" style="margin-top:5px"><span class="bar__fill" style="display:block;width:${Math.max(3,x.hours/max*100)}%;background:${x.color}"></span></span></span>
        <span class="hoursrow__h">${fmtH(x.hours)}</span>
      </div>`).join('')}</div>`:'<p class="tiny muted">Рабочих смен в этом месяце нет.</p>'}
    ${rests.length?`<div class="sec-title"><h3>Выходные и отдых</h3></div>
    <div class="restlist">${rests.map(x=>`<span class="lg"><i style="background:${x.color}"></i>${x.emoji} ${esc(x.name)} · ${x.count} ${plural(x.count,'день','дня','дней')} · 0 ч</span>`).join('')}</div>`:''}
    <div class="sec-title"><h3>Рабочие часы по неделям</h3></div>
    <div class="weekbars">${st.weeks.map((w,i)=>`
      <div class="weekbar"><span class="weekbar__v">${w?Math.round(w):'—'}</span>
        <span class="weekbar__t"><span style="height:${Math.max(4,w/wmax*100)}%"></span></span>
        <span class="weekbar__l">${i+1} нед</span></div>`).join('')}</div>
    <div class="sheet__foot">
      <button class="btn" data-act="hours:today">Текущий месяц</button>
      <button class="btn btn--primary" data-act="nav" data-view="pattern"><svg><use href="#i-wand"/></svg> Автографик</button>
    </div>`);
  S.sheetCtx={y,m,kind:'hours'};
}

/* ---------- редактор смены ---------- */
function sheetEditor(id){
  const t=id?typeById(id):null;
  const ctx={ id:id||null, draft:t?{...t}:{name:'',emoji:'☀️',color_hex:PALETTE[0],hours:12,break_minutes:60,is_rest:false,start_time:'08:00'} };
  if(ctx.draft.start_time==null) ctx.draft.start_time='';
  ctx.draft.break_minutes=Number(ctx.draft.break_minutes||0);
  const html=()=>{
    const d=ctx.draft, h=Number(d.hours||0), b=Math.min(Number(d.break_minutes||0),Math.round(h*60));
    const net=isRest(d)?0:Math.max(0,h-b/60);
    return `
    <div class="sheet__head"><div><h3>${ctx.id?'Изменить смену':'Новая смена'}</h3><p>часы, обед и цвет</p></div>
      <button class="iconbtn" data-act="sheet:close" aria-label="Закрыть"><svg><use href="#i-x"/></svg></button></div>
    <div class="previewchip" id="edPreview" style="--c:${d.color_hex};--ci:${readableOn(d.color_hex)};margin-bottom:12px">
      <span>${d.emoji}</span><b>${esc(d.name||'Без названия')}</b><div style="flex:1"></div>
      <span class="tiny">${d.is_rest?'выходной':fmtH(net)}</span></div>
    <div class="field" style="margin-bottom:14px"><label>Название</label>
      <input class="input" id="edName" maxlength="30" value="${esc(d.name)}" placeholder="Например, Ночная" data-field="ed:name"></div>

    <div class="field" style="margin-bottom:10px"><label>Часов на работе</label>
      <div class="hourstep">
        <button class="iconbtn" data-act="ed:h-" aria-label="Меньше"><svg><use href="#i-left"/></svg></button>
        <div class="hourstep__v"><b>${(Math.round(h*10)/10).toLocaleString('ru-RU')}</b><span>часов</span></div>
        <button class="iconbtn" data-act="ed:h+" aria-label="Больше"><svg><use href="#i-right"/></svg></button>
        <input class="input hourstep__i" type="number" min="0" max="24" step="0.5" value="${h}" data-field="ed:hours" aria-label="Часы">
      </div>
      <div class="scrollx" style="padding-bottom:2px">${HOURS_STEPS.map(v=>`<button class="chip ${h===v?'is-on':''}" data-act="ed:hset" data-v="${v}">${v===0?'🌴 0':v+' ч'}</button>`).join('')}</div>
    </div>

    <div class="field" style="margin-bottom:10px"><label>🍽 Обед и перерывы — не идут в рабочее время</label>
      <div class="hourstep">
        <button class="iconbtn" data-act="ed:b-" aria-label="Меньше обеда"><svg><use href="#i-left"/></svg></button>
        <div class="hourstep__v"><b>${b}</b><span>минут</span></div>
        <button class="iconbtn" data-act="ed:b+" aria-label="Больше обеда"><svg><use href="#i-right"/></svg></button>
        <input class="input hourstep__i" type="number" min="0" max="720" step="5" value="${b}" data-field="ed:break" aria-label="Обед в минутах">
      </div>
      <div class="scrollx" style="padding-bottom:2px">${BREAK_STEPS.filter(v=>v<=h*60).map(v=>`<button class="chip ${b===v?'is-on':''}" data-act="ed:bset" data-v="${v}">${breakLabel(v)}</button>`).join('')}</div>
    </div>

    <div class="formula" style="margin-bottom:12px">
      <span>${fmtH(h)}</span><b>−</b><span>${fmtH(b/60)}</span><b>=</b>
      <span class="formula__res">${d.is_rest?'выходной':fmtH(net)+' в зачёт'}</span>
    </div>

    <div class="formgrid" style="margin-bottom:12px">
      <div class="field"><label>Начало</label><input class="input" type="time" value="${esc(d.start_time||'')}" data-field="ed:start"></div>
      <div class="field"><label>Окончание</label><input class="input" value="${endTime(d)||'—'}" readonly></div>
    </div>
    <div class="field" style="margin-bottom:14px"><label>Знак</label><div class="emogrid">${EMOJI.map(e=>`<button class="${e===d.emoji?'is-on':''}" data-act="ed:emoji" data-e="${e}" aria-label="${e}">${e}</button>`).join('')}</div></div>
    <div class="field" style="margin-bottom:8px"><label>Цвет</label><div class="swatches">
      ${PALETTE.map(c=>`<button class="sw ${c.toLowerCase()===String(d.color_hex).toLowerCase()?'is-on':''}" style="background:${c}" data-act="ed:color" data-c="${c}" aria-label="${c}"></button>`).join('')}
      <span class="sw sw--custom" title="Свой цвет"><input type="color" value="${d.color_hex}" data-field="ed:custom" aria-label="Свой цвет"></span>
    </div></div>
    <div class="switch"><span class="switch__label"><b>Это выходной</b><i>Часы = 0, в зачёт не идёт</i></span>
      <button class="toggle ${d.is_rest?'is-on':''}" data-act="ed:rest" aria-label="Выходной"></button></div>
    <div class="sheet__foot">
      ${ctx.id?`<button class="btn btn--danger" data-act="t:del" data-id="${ctx.id}" aria-label="Удалить"><svg><use href="#i-trash"/></svg></button>`:''}
      <button class="btn btn--primary" style="flex:1" data-act="ed:save"><svg><use href="#i-check"/></svg> Сохранить</button>
    </div>`;
  };
  openSheet(html(),ctx);
  ctx.repaint=()=>repaintSheet(html());
  setTimeout(()=>{ const n=$('edName'); if(n&&!id) n.focus(); },280);
}

/* ---------- настройки ---------- */
async function sheetSettings(){
  if(!S.srv){ try{ await refreshSettings(); }catch(e){} }
  if(!S.zones.length){ try{ S.zones=await raw('/api/timezones'); }catch(e){ S.zones=[]; } }
  const srv=S.srv||{timezone:'UTC',timezone_label:'UTC',utc_offset:'UTC+0',local_time:'—',reminder_enabled:false,reminder_time:'20:00'};
  openSheet(`
    <div class="sheet__head"><div><h3>Настройки</h3><p>время, напоминания, вид</p></div>
      <button class="iconbtn" data-act="sheet:close" aria-label="Закрыть"><svg><use href="#i-x"/></svg></button></div>
    <div class="note" style="margin-bottom:14px"><svg><use href="#i-clock"/></svg>
      <div><p><b>${esc(srv.timezone_label)}</b> · ${esc(srv.utc_offset)} · у тебя сейчас <b>${esc(srv.local_time)}</b></p></div></div>
    <div class="field" style="margin-bottom:14px"><label>Часовой пояс</label>
      <select class="select" data-field="srv:tz">
        ${S.zones.map(z=>`<option value="${z.id}" ${z.id===srv.timezone?'selected':''}>${esc(z.label)} · ${esc(z.offset)}</option>`).join('')}
        ${S.zones.some(z=>z.id===srv.timezone)?'':`<option value="${esc(srv.timezone)}" selected>${esc(srv.timezone_label)}</option>`}
      </select></div>
    <div class="switch"><span class="switch__label"><b>Напоминания о смене</b><i>Вечером пришлю смену и рабочие часы</i></span>
      <button class="toggle ${srv.reminder_enabled?'is-on':''}" data-act="srv:rem" aria-label="Напоминания"></button></div>
    <div class="field" style="margin:12px 0 14px"><label>Время напоминания</label>
      <div class="scrollx" style="padding-bottom:2px">
        ${REM_TIMES.map(t=>`<button class="chip ${srv.reminder_time===t?'is-on':''}" data-act="srv:remt" data-v="${t}">${t}</button>`).join('')}
        <input class="input" style="width:110px;flex:0 0 auto" type="time" value="${esc(srv.reminder_time||'20:00')}" data-field="srv:remtime" aria-label="Своё время">
      </div></div>
    <div class="field" style="margin-bottom:14px"><label>Первый день недели</label><div class="segment">
      ${[[1,'Понедельник'],[0,'Воскресенье']].map(([k,n])=>`<button class="${S.set.week===k?'is-on':''}" data-act="srv:week" data-v="${k}">${n}</button>`).join('')}
    </div></div>
    <div class="sec-title"><h3>Оформление</h3></div>
    <div class="field" style="margin-bottom:12px"><label>Тема</label><div class="segment">
      ${[['night','Ночь'],['dusk','Сумерки'],['dawn','Рассвет']].map(([k,n])=>`<button class="${S.set.theme===k?'is-on':''}" data-act="set:theme" data-v="${k}">${n}</button>`).join('')}
    </div></div>
    <div class="field" style="margin-bottom:8px"><label>Плотность</label><div class="segment">
      ${[['cozy','Просторно'],['compact','Плотно']].map(([k,n])=>`<button class="${S.set.density===k?'is-on':''}" data-act="set:density" data-v="${k}">${n}</button>`).join('')}
    </div></div>
    <div class="switch"><span class="switch__label"><b>Эмодзи в клетках</b><i>Крупные знаки смен</i></span><button class="toggle ${S.set.emoji?'is-on':''}" data-act="set:emoji" aria-label="Эмодзи"></button></div>
    <div class="switch"><span class="switch__label"><b>Отклик Telegram</b><i>Вибрация при действиях</i></span><button class="toggle ${S.set.haptics?'is-on':''}" data-act="set:haptics" aria-label="Вибрация"></button></div>
    <div class="switch"><span class="switch__label"><b>Анимации</b><i>Плавные переходы и фон</i></span><button class="toggle ${S.set.motion?'is-on':''}" data-act="set:motion" aria-label="Анимации"></button></div>
    <div class="sheet__foot">
      <button class="btn" data-act="set:reset"><svg><use href="#i-refresh"/></svg> Сбросить вид</button>
      <button class="btn btn--primary" data-act="sheet:close">Готово</button>
    </div>`,{kind:'settings'});
}
function sheetCalMenu(){
  openSheet(`<div class="sheet__head"><div><h3>Действия</h3><p>${MONTHS[S.cur.getMonth()]} ${S.cur.getFullYear()}</p></div>
    <button class="iconbtn" data-act="sheet:close" aria-label="Закрыть"><svg><use href="#i-x"/></svg></button></div>
    <div class="typelist">
      <button class="preset" data-act="hours:open"><span class="preset__e">⏱</span><span class="preset__m"><b>Часы за месяц</b><span>без обеда и выходных</span></span></button>
      <button class="preset" data-act="sel:month"><span class="preset__e">🗓️</span><span class="preset__m"><b>Выбрать все дни месяца</b><span>для массового назначения</span></span></button>
      <button class="preset" data-act="cal:clear"><span class="preset__e">🧹</span><span class="preset__m"><b>Очистить месяц</b><span>убрать все отметки</span></span></button>
      <button class="preset" data-act="nav" data-view="pattern"><span class="preset__e">✨</span><span class="preset__m"><b>Построить автографик</b><span>цикл 2/2, 3/3, день-ночь</span></span></button>
    </div>`);
}
function sheetPatternSave(){
  const c=S.pattern.cycle;
  if(!c.length) return toast('Сначала собери цикл',{kind:'info'});
  const signs=c.map(id=>{const t=typeById(id);return t?t.emoji:'⚠️';}).join(' ');
  const h=c.reduce((a,id)=>a+netOf(typeById(id)),0);
  openSheet(`<div class="sheet__head"><div><h3>Сохранить цикл</h3><p>${signs} · ${fmtH(h)}</p></div>
    <button class="iconbtn" data-act="sheet:close"><svg><use href="#i-x"/></svg></button></div>
    <div class="field" style="margin-bottom:14px"><label>Название</label>
      <input class="input" id="patName" maxlength="40" placeholder="Например, 2 через 2" data-field="pat:name"></div>
    <div class="sheet__foot"><button class="btn btn--primary btn--block" data-act="p:savego"><svg><use href="#i-bookmark"/></svg> Сохранить</button></div>`,
    {kind:'patsave',name:''});
  setTimeout(()=>{ const n=$('patName'); if(n) n.focus(); },260);
}
function sheetPatternRun(id){
  const p=S.patterns.find(x=>x.id===id); if(!p) return;
  const signs=p.cycle.map(cid=>{const t=typeById(cid);return t?t.emoji:'⚠️';}).join(' ');
  const h=p.cycle.reduce((a,cid)=>a+netOf(typeById(cid)),0);
  openSheet(`<div class="sheet__head"><div><h3>${esc(p.name)}</h3><p>${signs} · ${fmtH(h)} за цикл</p></div>
    <button class="iconbtn" data-act="sheet:close"><svg><use href="#i-x"/></svg></button></div>
    <div class="formgrid">
      <div class="field"><label>Старт</label><input class="input" type="date" id="runStart" value="${iso(new Date())}" data-field="run:start"></div>
      <div class="field"><label>Месяцев</label><select class="select" id="runMonths" data-field="run:months">
        ${[1,3,6,12].map(n=>`<option value="${n}" ${n===(p.months||1)?'selected':''}>${n}</option>`).join('')}</select></div>
    </div>
    <div class="switch" style="margin-top:8px"><span class="switch__label"><b>Перезаписывать занятое</b><i>Иначе пропускаем дни со сменой</i></span>
      <button class="toggle is-on" id="runOver" data-act="run:over" aria-label="Перезаписывать"></button></div>
    <div class="sheet__foot"><button class="btn btn--primary btn--block" data-act="p:rungo" data-id="${p.id}"><svg><use href="#i-spark"/></svg> Применить</button></div>`,
    {kind:'patrun',id,start:iso(new Date()),months:p.months||1,overwrite:true});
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
  const dates=[...new Set(items.map(keyOf))], snap=snapshot(dates);
  const touched=items.map(i=>[i.year,i.month-1]);
  items.forEach(i=>{ const t=i.shift_type_id!=null?typeById(i.shift_type_id):null;
    setLocal(keyOf(i),t?[entryDTO(t)]:[],i.year,i.month-1); });
  render(); buzz('success');
  try{
    await writeMany(items);
    await reloadMonths(touched);
    S.busy=false; render();
    const work=items.filter(i=>i.shift_type_id!=null&&!isRest(typeById(i.shift_type_id)));
    const h=work.reduce((a,i)=>a+netOf(typeById(i.shift_type_id)),0);
    toast(label||`${work.length} рабочих · ${fmtH(h)}`,{kind:'ok',ttl:7000,action:undoable?{label:'Отменить',fn:async()=>{
      await bulk(Object.keys(snap).map(k=>itemOf(k,snap[k])),'Изменение отменено',{undoable:false});
    }}:null});
  }catch(e){
    await reloadMonths(touched); S.busy=false; render();
    toast('Не удалось сохранить: '+e.message,{kind:'err',ttl:6000});
  }
}
async function setDay(dateStr,tid){
  const d=fromIso(dateStr), t=typeById(tid);
  const prev=(peek(d.getFullYear(),d.getMonth(),'personal').entries[dateStr]||[])[0];
  setLocal(dateStr,t?[entryDTO(t)]:[],d.getFullYear(),d.getMonth());
  render(); pulse(dateStr); buzz('success');
  try{
    if(tid==null) await raw('/api/delete-shift',{method:'POST',body:JSON.stringify({year:d.getFullYear(),month:d.getMonth()+1,day:d.getDate()})});
    else await raw('/api/set-shift',{method:'POST',body:JSON.stringify({year:d.getFullYear(),month:d.getMonth()+1,day:d.getDate(),shift_type_id:tid})});
    await reloadMonths([[d.getFullYear(),d.getMonth()]]); render();
    if(tid==null&&prev) toast('День очищен',{kind:'ok',action:{label:'Вернуть',fn:()=>setDay(dateStr,prev.type_id)}});
  }catch(e){ await reloadMonths([[d.getFullYear(),d.getMonth()]]); render(); toast('Ошибка: '+e.message,{kind:'err'}); }
}
function pulse(dateStr){
  const c=document.querySelector(`.cell[data-date="${dateStr}"]`);
  if(!c) return; const p=el('span','cell__pulse'); c.appendChild(p); setTimeout(()=>p.remove(),520);
}

/* ============================================================
   DRAG & DROP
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
          const kids=[...container.children], ni=kids.indexOf(node), si=kids.indexOf(s);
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
        if(moved){ buzz('sel'); onDone([...container.querySelectorAll(selector)].map(n=>n.dataset.slot!=null?n.dataset.slot:n.dataset.row)); }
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
  if(view==='pattern') await refreshPatterns();
  await ensureVisible(); render();
  $('stage').scrollTop=0;
}
async function shiftMonth(delta){
  S.cur=new Date(S.cur.getFullYear(),S.cur.getMonth()+delta,1);
  S.sel.days.clear(); await ensureVisible(); render();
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
  'set:emoji': ()=>{ S.set.emoji=!S.set.emoji; save(K.set,S.set); sheetSettings(); render(); },
  'set:haptics': ()=>{ S.set.haptics=!S.set.haptics; save(K.set,S.set); sheetSettings(); buzz('sel'); },
  'set:motion': ()=>{ S.set.motion=!S.set.motion; save(K.set,S.set); applySettings(); sheetSettings(); },
  'set:reset': ()=>{ const week=S.set.week; S.set={theme:'night',density:'cozy',week,emoji:true,haptics:true,motion:true}; save(K.set,S.set); applySettings(); sheetSettings(); render(); toast('Оформление сброшено'); },
  'srv:rem': async()=>{ await patchSettings({reminder_enabled:!(S.srv&&S.srv.reminder_enabled)}); await sheetSettings();
    toast(S.srv.reminder_enabled?`Напоминания включены в ${S.srv.reminder_time}`:'Напоминания выключены'); },
  'srv:remt': async b=>{ await patchSettings({reminder_time:b.dataset.v}); await sheetSettings(); toast('Время: '+b.dataset.v); },
  'srv:week': async b=>{ await patchSettings({week_start:+b.dataset.v}); await sheetSettings(); },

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

  'hours:open': ()=>sheetHours(S.cur.getFullYear(),S.cur.getMonth()),
  'hours:prev': ()=>{ const c=S.sheetCtx||{y:S.cur.getFullYear(),m:S.cur.getMonth()}; const d=new Date(c.y,c.m-1,1); sheetHours(d.getFullYear(),d.getMonth()); },
  'hours:next': ()=>{ const c=S.sheetCtx||{y:S.cur.getFullYear(),m:S.cur.getMonth()}; const d=new Date(c.y,c.m+1,1); sheetHours(d.getFullYear(),d.getMonth()); },
  'hours:today': ()=>{ const t=new Date(); sheetHours(t.getFullYear(),t.getMonth()); },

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
    if(!S.types.length) return toast('Сначала создай смену',{kind:'info'});
    sheetPicker('Назначить смену',`${days.length} ${plural(days.length,'день','дня','дней')} выбрано`,'bulk:set',{days});
  },
  'bulk:set': async b=>{
    const ctx=S.sheetCtx, days=ctx&&Array.isArray(ctx.days)?ctx.days.slice():[], tid=+b.dataset.id;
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
  'p:clear': ()=>{ S.pattern.cycle=[]; paintPattern(); },
  'p:over': ()=>{ S.pattern.overwrite=!S.pattern.overwrite; paintPattern(); },
  'p:save': ()=>sheetPatternSave(),
  'p:savego': async()=>{
    const ctx=S.sheetCtx, name=((ctx&&ctx.name)||'').trim();
    if(!name) return toast('Введи название цикла',{kind:'err'});
    try{
      await raw('/api/patterns',{method:'POST',body:JSON.stringify({name,cycle:S.pattern.cycle,months:S.pattern.length==='month'?1:+S.pattern.length})});
      await refreshPatterns(); closeSheet(); paintPattern(); buzz('success'); toast('Цикл сохранён');
    }catch(e){ toast('Ошибка: '+e.message,{kind:'err'}); }
  },
  'p:load': b=>{ const p=S.patterns.find(x=>x.id===+b.dataset.id); if(!p)return;
    S.pattern.cycle=p.cycle.filter(id=>typeById(id)); paintPattern(); toast('Цикл загружен',{kind:'info'}); },
  'p:del': async b=>{ const id=+b.dataset.id, p=S.patterns.find(x=>x.id===id);
    try{ await raw('/api/patterns/'+id,{method:'DELETE'}); await refreshPatterns(); paintPattern();
      toast('Паттерн удалён',{kind:'ok',action:p?{label:'Вернуть',fn:async()=>{
        await raw('/api/patterns',{method:'POST',body:JSON.stringify({name:p.name,cycle:p.cycle,months:p.months})});
        await refreshPatterns(); paintPattern(); }}:null});
    }catch(e){ toast('Ошибка: '+e.message,{kind:'err'}); } },
  'p:run': b=>sheetPatternRun(+b.dataset.id),
  'run:over': ()=>{ const c=S.sheetCtx; if(!c)return; c.overwrite=!c.overwrite; $('runOver').classList.toggle('is-on',c.overwrite); },
  'p:rungo': async b=>{
    const ctx=S.sheetCtx; if(!ctx) return;
    try{
      const res=await raw(`/api/patterns/${+b.dataset.id}/apply`,{method:'POST',body:JSON.stringify({start:ctx.start,months:ctx.months,overwrite:ctx.overwrite})});
      const d=fromIso(ctx.start);
      S.cur=new Date(d.getFullYear(),d.getMonth(),1);
      invalidateAll(); await ensureVisible(); closeSheet(); buzz('success');
      toast(`${res.count} ${plural(res.count,'день','дня','дней')} · ${fmtH(res.hours)} рабочих`,{kind:'ok',ttl:6000});
      await go('calendar');
    }catch(e){ toast('Ошибка: '+e.message,{kind:'err'}); }
  },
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
    for(const [name,emoji,color,hours,brk,start] of p.types){
      let t=S.types.find(x=>x.name.toLowerCase()===name.toLowerCase());
      if(!t){
        t=await raw('/api/shift-types',{method:'POST',body:JSON.stringify({name,emoji,color_hex:color,hours,break_minutes:brk,is_rest:hours===0,start_time:start})});
        S.types.push(t); syncOrder();
      }
      created.push(t.id);
    }
    S.pattern.cycle=p.cycle.map(i=>created[i]);
    await refreshTypes(); await go('pattern');
    toast('Шаблон «'+p.title+'» готов — проверь и примени',{kind:'info',ttl:5200});
  },

  'tm:filter': b=>{ const id=+b.dataset.id; S.memberFilter.has(id)?S.memberFilter.delete(id):S.memberFilter.add(id); buzz('sel'); paintTeam(); },

  't:new': ()=>{ closeSheet(); sheetEditor(null); },
  't:edit': b=>{ closeSheet(); sheetEditor(+b.dataset.id); },
  'ed:emoji': b=>{ const c=S.sheetCtx; if(!c)return; c.draft.emoji=b.dataset.e; c.repaint(); },
  'ed:color': b=>{ const c=S.sheetCtx; if(!c)return; c.draft.color_hex=b.dataset.c; c.repaint(); },
  'ed:rest': ()=>{ const c=S.sheetCtx; if(!c)return;
    c.draft.is_rest=!c.draft.is_rest;
    if(c.draft.is_rest){ c.draft._h=Number(c.draft.hours||12); c.draft.hours=0; c.draft.break_minutes=0; }
    else { c.draft.hours=c.draft._h||12; c.draft.break_minutes=Math.min(60,Math.round(c.draft.hours*60)); }
    c.repaint(); },
  'ed:h-': ()=>{ const c=S.sheetCtx; if(!c)return;
    c.draft.hours=Math.max(0,Number(c.draft.hours||0)-0.5);
    c.draft.is_rest=c.draft.hours===0;
    c.draft.break_minutes=Math.min(Number(c.draft.break_minutes||0),Math.round(c.draft.hours*60));
    c.repaint(); },
  'ed:h+': ()=>{ const c=S.sheetCtx; if(!c)return;
    c.draft.hours=Math.min(24,Number(c.draft.hours||0)+0.5); c.draft.is_rest=false; c.repaint(); },
  'ed:hset': b=>{ const c=S.sheetCtx; if(!c)return;
    c.draft.hours=Number(b.dataset.v); c.draft.is_rest=c.draft.hours===0;
    c.draft.break_minutes=Math.min(Number(c.draft.break_minutes||0),Math.round(c.draft.hours*60));
    c.repaint(); },
  'ed:b-': ()=>{ const c=S.sheetCtx; if(!c)return;
    c.draft.break_minutes=Math.max(0,Number(c.draft.break_minutes||0)-15); c.repaint(); },
  'ed:b+': ()=>{ const c=S.sheetCtx; if(!c)return;
    const lim=Math.round(Number(c.draft.hours||0)*60);
    c.draft.break_minutes=Math.min(lim,Number(c.draft.break_minutes||0)+15); c.repaint(); },
  'ed:bset': b=>{ const c=S.sheetCtx; if(!c)return;
    c.draft.break_minutes=Math.min(Number(b.dataset.v),Math.round(Number(c.draft.hours||0)*60)); c.repaint(); },
  'ed:save': async()=>{
    const c=S.sheetCtx; if(!c) return;
    const d=c.draft, name=(d.name||'').trim();
    if(!name) return toast('Введи название',{kind:'err'});
    const hours=Math.max(0,Math.min(24,Number(d.hours||0)));
    const brk=Math.max(0,Math.min(Number(d.break_minutes||0),Math.round(hours*60)));
    const body={name,emoji:d.emoji,color_hex:d.color_hex,hours,break_minutes:brk,
      is_rest:!!d.is_rest||hours===0,start_time:d.start_time||null};
    try{
      if(c.id) await raw('/api/shift-types/'+c.id,{method:'PATCH',body:JSON.stringify(body)});
      else await raw('/api/shift-types',{method:'POST',body:JSON.stringify(body)});
      await refreshTypes(); invalidateAll(); await ensureVisible();
      closeSheet(); render(); buzz('success');
      toast(body.is_rest?'Выходной сохранён':`Смена сохранена · ${fmtH(hours-brk/60)} рабочих`);
    }catch(e){ toast('Ошибка: '+e.message,{kind:'err'}); }
  },
  't:del': async b=>{
    const id=+b.dataset.id, t=typeById(id); if(!t) return;
    const affected=[];
    S.cache.forEach((v,k)=>{ if(!k.includes('-personal-'))return;
      Object.keys(v.entries).forEach(dk=>{ if(v.entries[dk][0].type_id===id) affected.push(dk); }); });
    const snap=snapshot(affected);
    closeSheet();
    try{
      await raw('/api/shift-types/'+id,{method:'DELETE'});
      S.types=S.types.filter(x=>x.id!==id); syncOrder();
      S.pattern.cycle=S.pattern.cycle.filter(x=>x!==id);
      S.filter.delete(id);
      invalidateAll(); await ensureVisible(); render(); buzz('warning');
      toast(`«${t.name}» удалена`,{kind:'ok',ttl:8000,action:{label:'Вернуть',fn:async()=>{
        const nt=await raw('/api/shift-types',{method:'POST',body:JSON.stringify({name:t.name,emoji:t.emoji,
          color_hex:t.color_hex,hours:grossOf(t),break_minutes:Number(t.break_minutes||0),is_rest:isRest(t),start_time:t.start_time||null})});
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
  'pat:name': i=>{ if(S.sheetCtx) S.sheetCtx.name=i.value; },
  'run:start': i=>{ if(S.sheetCtx) S.sheetCtx.start=i.value||iso(new Date()); },
  'run:months': i=>{ if(S.sheetCtx) S.sheetCtx.months=+i.value; },
  'srv:tz': async i=>{ await patchSettings({timezone:i.value}); await sheetSettings(); toast('Часовой пояс обновлён'); },
  'srv:remtime': async i=>{ if(!i.value) return; await patchSettings({reminder_time:i.value}); await sheetSettings(); toast('Время: '+i.value); },
  'ed:name': i=>{ const c=S.sheetCtx; if(!c)return; c.draft.name=i.value;
    const p=$('edPreview'); if(p) p.querySelector('b').textContent=i.value||'Без названия'; },
  'ed:hours': i=>{ const c=S.sheetCtx; if(!c)return;
    const h=Math.max(0,Math.min(24,Number(i.value||0)));
    c.draft.hours=h; c.draft.is_rest=h===0;
    c.draft.break_minutes=Math.min(Number(c.draft.break_minutes||0),Math.round(h*60));
    const v=document.querySelector('.hourstep__v b'); if(v) v.textContent=String(Math.round(h*10)/10).replace('.',',');
    const p=$('edPreview'); if(p) p.querySelector('.tiny').textContent=c.draft.is_rest?'выходной':fmtH(h-c.draft.break_minutes/60);
    const f=document.querySelector('.formula__res'); if(f) f.textContent=c.draft.is_rest?'выходной':fmtH(h-c.draft.break_minutes/60)+' в зачёт'; },
  'ed:break': i=>{ const c=S.sheetCtx; if(!c)return;
    const lim=Math.round(Number(c.draft.hours||0)*60);
    c.draft.break_minutes=Math.max(0,Math.min(lim,Number(i.value||0)));
    const vs=document.querySelectorAll('.hourstep__v b'); if(vs[1]) vs[1].textContent=String(c.draft.break_minutes);
    const net=Number(c.draft.hours||0)-c.draft.break_minutes/60;
    const p=$('edPreview'); if(p) p.querySelector('.tiny').textContent=c.draft.is_rest?'выходной':fmtH(net);
    const f=document.querySelector('.formula__res'); if(f) f.textContent=c.draft.is_rest?'выходной':fmtH(net)+' в зачёт'; },
  'ed:start': i=>{ const c=S.sheetCtx; if(!c)return; c.draft.start_time=i.value||''; c.repaint(); },
  'ed:custom': i=>{ const c=S.sheetCtx; if(!c)return; c.draft.color_hex=i.value;
    const p=$('edPreview'); if(p){ p.style.setProperty('--c',i.value); p.style.setProperty('--ci',readableOn(i.value)); }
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
  if(i.dataset.field==='ed:hours'||i.dataset.field==='ed:break'){ const c=S.sheetCtx; if(c&&c.repaint){ c.repaint(); } return; }
  const f=FIELD[i.dataset.field]; if(f) Promise.resolve(f(i)).catch(err=>toast('Ошибка: '+err.message,{kind:'err'})); });
document.addEventListener('keydown',e=>{ if(e.key==='Escape') closeSheet(); });

/* ---------- desktop ---------- */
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
  S.order=load(K.order,[]); S.saved=load(K.views,[]);
  applySettings(); buildNav(); mount('calendar'); placeOverview(); syncNav();
  $('calGrid').innerHTML=Array.from({length:35},()=>'<div class="cell skel"></div>').join('');

  if(tg){ try{ tg.ready(); tg.expand(); tg.disableVerticalSwipes&&tg.disableVerticalSwipes(); }catch(e){}
    if(tg.BackButton){ try{ tg.BackButton.onClick(()=>closeSheet()); }catch(e){} } }

  if(!INIT&&!DEV_ID) enterDemo();
  try{
    await raw('/api/me');
    await refreshTypes(); await refreshTeams(); await refreshSettings(); await refreshPatterns();
  }catch(e){
    enterDemo();
    try{ await refreshTypes(); await refreshTeams(); await refreshSettings(); await refreshPatterns(); }catch(_){}
  }

  if(S.types.length&&!S.pattern.cycle.length){
    const rest=S.types.find(t=>isRest(t)), work=S.types.find(t=>!isRest(t));
    S.pattern.cycle=work&&rest?[work.id,work.id,rest.id,rest.id]:[S.types[0].id];
  }
  S.cur=new Date();
  await ensureVisible();
  mount('overview'); render();
  setTimeout(fillYearStrip,600);
  if(!S.types.length) setTimeout(()=>toast('Начни с шаблона — «Смены» → 2 через 2',{kind:'info',ttl:6000}),900);
}
boot().catch(e=>toast('Запуск: '+e.message,{kind:'err',ttl:8000}));

})();