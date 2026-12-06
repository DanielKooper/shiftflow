const tg = window.Telegram.WebApp;
tg.ready(); tg.expand();

const INIT = tg.initData || '';
const API = location.origin;
const DEV_ID = new URLSearchParams(location.search).get('user_id');

let cur = new Date();
let mode = 'personal';
let teamId = null;
let typesCache = null;
let selected = null;

const MONTHS = ['Январь','Февраль','Март','Апрель','Май','Июнь','Июль','Август','Сентябрь','Октябрь','Ноябрь','Декабрь'];

const $ = id => document.getElementById(id);
const err = m => { const e = $('errorBanner'); e.textContent = m; e.style.display = 'block'; };
const ok = () => $('errorBanner').style.display = 'none';

async function get(path, params = {}) {
  if (DEV_ID && !INIT) params.user_id = DEV_ID;
  const qs = new URLSearchParams(params).toString();
  const r = await fetch(`${API}${path}${qs ? '?' + qs : ''}`, { headers: { 'X-Telegram-Init-Data': INIT } });
  if (!r.ok) throw new Error((await r.json().catch(() => ({}))).detail || r.status);
  return r.json();
}

async function post(path, body) {
  const r = await fetch(`${API}${path}`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json', 'X-Telegram-Init-Data': INIT },
    body: JSON.stringify(body)
  });
  if (!r.ok) throw new Error((await r.json().catch(() => ({}))).detail || r.status);
  return r.json();
}

document.addEventListener('DOMContentLoaded', () => {
  const u = tg.initDataUnsafe?.user;
  $('userInfo').textContent = u ? `Привет, ${u.first_name}!` : 'Режим отладки';
  if (!INIT && !DEV_ID) err('Открой приложение кнопкой в Telegram.');

  $('prevMonth').onclick = () => { cur.setMonth(cur.getMonth() - 1); render(); };
  $('nextMonth').onclick = () => { cur.setMonth(cur.getMonth() + 1); render(); };
  $('closeModal').onclick = () => $('shiftModal').classList.remove('active');
  $('deleteShift').onclick = removeShift;
  $('teamSelect').onchange = e => { teamId = +e.target.value; render(); };

  document.querySelectorAll('.mode-btn').forEach(b => b.onclick = async () => {
    document.querySelectorAll('.mode-btn').forEach(x => x.classList.remove('active'));
    b.classList.add('active');
    mode = b.dataset.mode;
    if (mode === 'team') await loadTeams(); else $('teamSelect').style.display = 'none';
    render();
  });

  render();
});

async function loadTeams() {
  try {
    const list = await get('/api/teams');
    const sel = $('teamSelect');
    if (!list.length) { sel.style.display = 'none'; err('Нет команд. Создай в боте: «👥 Мои команды».'); return; }
    sel.innerHTML = list.map(t => `<option value="${t.id}">${t.name}</option>`).join('');
    sel.style.display = 'block';
    if (!teamId) teamId = list[0].id;
    sel.value = teamId;
  } catch (e) { err('Команды: ' + e.message); }
}

async function render() {
  const y = cur.getFullYear(), m = cur.getMonth();
  $('monthTitle').textContent = `${MONTHS[m]} ${y}`;
  $('loader').style.display = 'block';

  let data = { shifts: {}, legend: [] };
  try {
    const p = { year: y, month: m + 1, mode };
    if (mode === 'team' && teamId) p.team_id = teamId;
    data = await get('/api/calendar', p);
    ok();
  } catch (e) { err('Загрузка: ' + e.message); }

  grid(y, m, data.shifts || {});
  $('loader').style.display = 'none';

  if (mode === 'team') { $('legendContainer').style.display = 'block'; legend(data.legend || []); }
  else $('legendContainer').style.display = 'none';
}

function rgba(hex, a) {
  if (!hex) return `rgba(255,255,255,${a})`;
  const n = parseInt(hex.replace('#', ''), 16);
  return `rgba(${(n >> 16) & 255},${(n >> 8) & 255},${n & 255},${a})`;
}

function grid(y, m, shifts) {
  const g = $('calendarGrid'); g.innerHTML = '';
  const days = new Date(y, m + 1, 0).getDate();
  let off = new Date(y, m, 1).getDay() - 1; if (off < 0) off = 6;
  for (let i = 0; i < off; i++) { const d = document.createElement('div'); d.className = 'calendar-day empty'; g.appendChild(d); }

  const t = new Date();
  for (let d = 1; d <= days; d++) {
    const el = document.createElement('div');
    el.className = 'calendar-day';
    if (y === t.getFullYear() && m === t.getMonth() && d === t.getDate()) el.classList.add('today');

    const key = `${y}-${String(m + 1).padStart(2, '0')}-${String(d).padStart(2, '0')}`;
    const v = shifts[key];

    const num = document.createElement('div'); num.className = 'day-number'; num.textContent = d; el.appendChild(num);

    if (v) {
      const box = document.createElement('div'); box.className = 'shift-emoji';
      if (Array.isArray(v)) {
        const list = v.map(x => x.emoji);
        box.textContent = list.length <= 3 ? list.join('') : list.slice(0, 3).join('') + '+';
        box.classList.add('multiple');
        el.style.background = 'rgba(255,255,255,.2)';
      } else {
        box.textContent = v.emoji;
        el.style.background = rgba(v.color, .5);
        el.style.borderColor = rgba(v.color, .95);
      }
      el.appendChild(box);
    }

    el.onclick = () => mode === 'personal' ? openModal(y, m, d, v) : teamDay(key, v);
    g.appendChild(el);
  }
}

function legend(list) {
  const box = $('legendList');
  if (!list.length) { box.innerHTML = '<div style="opacity:.7;text-align:center">Пока никто не отметил смены</div>'; return; }
  box.innerHTML = list.map(m => `<div class="legend-item"><div class="legend-avatar">${m.username[0].toUpperCase()}</div><div><div class="legend-name">@${m.username}</div><div class="legend-shifts">${m.shifts.join(', ')}</div></div></div>`).join('');
}

function teamDay(key, v) {
  if (!v || !v.length) return;
  const msg = v.map(x => `${x.emoji} ${x.name}`).join('\n');
  tg.showPopup ? tg.showPopup({ title: key, message: msg }) : alert(msg);
}

async function openModal(y, m, d, existing) {
  selected = { year: y, month: m + 1, day: d };
  $('modalDate').textContent = `📅 ${String(d).padStart(2, '0')}.${String(m + 1).padStart(2, '0')}.${y}`;
  $('deleteShift').style.display = existing ? 'block' : 'none';
  $('shiftTypes').innerHTML = '<div class="loader">Загрузка...</div>';
  $('shiftModal').classList.add('active');

  try { if (!typesCache) typesCache = await get('/api/shift-types'); }
  catch (e) { err('Типы смен: ' + e.message); return; }

  const box = $('shiftTypes');
  if (!typesCache.length) { box.innerHTML = '<div class="loader">Создай тип смены в боте</div>'; return; }
  box.innerHTML = '';
  typesCache.forEach(t => {
    const b = document.createElement('button');
    b.className = 'shift-type-btn';
    b.style.background = rgba(t.color_hex, .45);
    b.innerHTML = `<span class="shift-type-emoji">${t.emoji}</span><span>${t.name}</span>`;
    b.onclick = () => save(t.id);
    box.appendChild(b);
  });
}

async function save(id) {
  try {
    await post('/api/set-shift', { ...selected, shift_type_id: id });
    tg.HapticFeedback?.notificationOccurred('success');
    $('shiftModal').classList.remove('active');
    render();
  } catch (e) { err('Сохранение: ' + e.message); }
}

async function removeShift() {
  try {
    await post('/api/delete-shift', selected);
    tg.HapticFeedback?.notificationOccurred('warning');
    $('shiftModal').classList.remove('active');
    render();
  } catch (e) { err('Удаление: ' + e.message); }
}