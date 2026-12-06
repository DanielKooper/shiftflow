const tg = window.Telegram.WebApp;
tg.ready();
tg.expand();

const INIT_DATA = tg.initData || '';
const API = window.location.origin;
// только для локальной отладки в браузере (DEV_MODE=true на сервере)
const DEV_USER_ID = new URLSearchParams(location.search).get('user_id');

let currentDate = new Date();
let currentMode = 'personal';
let currentTeamId = null;
let shiftsCache = {};
let shiftTypesCache = null;
let selectedDate = null;

const MONTHS = ['Январь','Февраль','Март','Апрель','Май','Июнь','Июль','Август','Сентябрь','Октябрь','Ноябрь','Декабрь'];

function showError(msg) {
    const el = document.getElementById('errorBanner');
    el.textContent = msg;
    el.style.display = 'block';
}
function hideError() { document.getElementById('errorBanner').style.display = 'none'; }

async function apiGet(path, params = {}) {
    if (DEV_USER_ID && !INIT_DATA) params.user_id = DEV_USER_ID;
    const qs = new URLSearchParams(params).toString();
    const res = await fetch(`${API}${path}${qs ? '?' + qs : ''}`, {
        headers: { 'X-Telegram-Init-Data': INIT_DATA }
    });
    if (!res.ok) throw new Error((await res.json().catch(() => ({}))).detail || res.statusText);
    return res.json();
}

async function apiPost(path, body) {
    const res = await fetch(`${API}${path}`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json', 'X-Telegram-Init-Data': INIT_DATA },
        body: JSON.stringify(body)
    });
    if (!res.ok) throw new Error((await res.json().catch(() => ({}))).detail || res.statusText);
    return res.json();
}

document.addEventListener('DOMContentLoaded', async () => {
    const u = tg.initDataUnsafe?.user;
    document.getElementById('userInfo').textContent = u ? `Привет, ${u.first_name}!` : 'Режим отладки';

    if (!INIT_DATA && !DEV_USER_ID) {
        showError('Открой приложение через кнопку в Telegram-боте.');
    }

    document.getElementById('prevMonth').onclick = () => { currentDate.setMonth(currentDate.getMonth() - 1); render(); };
    document.getElementById('nextMonth').onclick = () => { currentDate.setMonth(currentDate.getMonth() + 1); render(); };

    document.querySelectorAll('.mode-btn').forEach(btn => {
        btn.onclick = async () => {
            document.querySelectorAll('.mode-btn').forEach(b => b.classList.remove('active'));
            btn.classList.add('active');
            currentMode = btn.dataset.mode;
            if (currentMode === 'team') await loadTeams();
            else document.getElementById('teamSelect').style.display = 'none';
            render();
        };
    });

    document.getElementById('teamSelect').onchange = (e) => {
        currentTeamId = Number(e.target.value);
        render();
    };

    document.getElementById('closeModal').onclick = closeModal;
    document.getElementById('deleteShift').onclick = deleteShift;

    await render();
});

async function loadTeams() {
    const select = document.getElementById('teamSelect');
    try {
        const teams = await apiGet('/api/teams');
        if (!teams.length) {
            select.style.display = 'none';
            showError('У тебя пока нет команд. Создай её в боте: «👥 Мои команды».');
            return;
        }
        select.innerHTML = teams.map(t => `<option value="${t.id}">${t.name}</option>`).join('');
        select.style.display = 'block';
        if (!currentTeamId) currentTeamId = teams[0].id;
        select.value = currentTeamId;
    } catch (e) { showError('Не удалось загрузить команды: ' + e.message); }
}

async function render() {
    const year = currentDate.getFullYear();
    const month = currentDate.getMonth();
    document.getElementById('monthTitle').textContent = `${MONTHS[month]} ${year}`;
    document.getElementById('loader').style.display = 'block';

    let data = { shifts: {}, legend: [] };
    try {
        const params = { year, month: month + 1, mode: currentMode };
        if (currentMode === 'team' && currentTeamId) params.team_id = currentTeamId;
        data = await apiGet('/api/calendar', params);
        hideError();
    } catch (e) {
        showError('Ошибка загрузки: ' + e.message);
    }

    shiftsCache = data.shifts || {};
    renderGrid(year, month, shiftsCache);
    document.getElementById('loader').style.display = 'none';

    const legendBox = document.getElementById('legendContainer');
    if (currentMode === 'team') {
        legendBox.style.display = 'block';
        renderLegend(data.legend || []);
    } else {
        legendBox.style.display = 'none';
    }
}

function renderGrid(year, month, shifts) {
    const grid = document.getElementById('calendarGrid');
    grid.innerHTML = '';

    const daysInMonth = new Date(year, month + 1, 0).getDate();
    let offset = new Date(year, month, 1).getDay() - 1;
    if (offset < 0) offset = 6;

    for (let i = 0; i < offset; i++) {
        const empty = document.createElement('div');
        empty.className = 'calendar-day empty';
        grid.appendChild(empty);
    }

    const today = new Date();
    for (let day = 1; day <= daysInMonth; day++) {
        const el = document.createElement('div');
        el.className = 'calendar-day';
        if (year === today.getFullYear() && month === today.getMonth() && day === today.getDate()) {
            el.classList.add('today');
        }

        const key = `${year}-${String(month + 1).padStart(2, '0')}-${String(day).padStart(2, '0')}`;
        const value = shifts[key];

        const num = document.createElement('div');
        num.className = 'day-number';
        num.textContent = day;
        el.appendChild(num);

        if (value) {
            const box = document.createElement('div');
            box.className = 'shift-emoji';
            if (Array.isArray(value)) {
                const list = value.map(v => v.emoji);
                box.textContent = list.length <= 3 ? list.join('') : list.slice(0, 3).join('') + '+';
                box.classList.add('multiple');
                el.style.background = 'rgba(255,255,255,.18)';
            } else {
                box.textContent = value.emoji;
                el.style.background = hexToRgba(value.color, .45);
                el.style.border = `1px solid ${hexToRgba(value.color, .9)}`;
            }
            el.appendChild(box);
        }

        el.onclick = () => {
            if (currentMode === 'personal') openModal(year, month, day, value);
            else showTeamDay(key, value);
        };
        grid.appendChild(el);
    }
}

function hexToRgba(hex, a) {
    if (!hex) return `rgba(255,255,255,${a})`;
    const n = parseInt(hex.replace('#', ''), 16);
    return `rgba(${(n >> 16) & 255},${(n >> 8) & 255},${n & 255},${a})`;
}

function renderLegend(legend) {
    const box = document.getElementById('legendList');
    if (!legend.length) {
        box.innerHTML = '<div style="opacity:.7;text-align:center;">Пока никто не отметил смены</div>';
        return;
    }
    box.innerHTML = legend.map(m => `
        <div class="legend-item">
            <div class="legend-avatar">${m.username.charAt(0).toUpperCase()}</div>
            <div class="legend-info">
                <div class="legend-name">@${m.username}</div>
                <div class="legend-shifts">${m.shifts.join(', ')}</div>
            </div>
        </div>`).join('');
}

function showTeamDay(key, value) {
    if (!value || !value.length) { tg.HapticFeedback?.selectionChanged(); return; }
    const text = value.map(v => `${v.emoji} ${v.user}: ${v.name}`).join('\n');
    tg.showPopup ? tg.showPopup({ title: key, message: text }) : alert(text);
}

async function openModal(year, month, day, existing) {
    selectedDate = { year, month: month + 1, day };
    document.getElementById('modalDate').textContent =
        `📅 ${String(day).padStart(2, '0')}.${String(month + 1).padStart(2, '0')}.${year}`;
    document.getElementById('deleteShift').style.display = existing ? 'block' : 'none';

    const box = document.getElementById('shiftTypes');
    box.innerHTML = '<div class="loader">Загрузка...</div>';
    document.getElementById('shiftModal').classList.add('active');

    try {
        if (!shiftTypesCache) shiftTypesCache = await apiGet('/api/shift-types');
    } catch (e) { showError('Не удалось загрузить типы смен: ' + e.message); return; }

    if (!shiftTypesCache.length) {
        box.innerHTML = '<div class="loader">Сначала создай тип смены в боте</div>';
        return;
    }

    box.innerHTML = '';
    shiftTypesCache.forEach(type => {
        const btn = document.createElement('button');
        btn.className = 'shift-type-btn';
        btn.style.background = hexToRgba(type.color_hex, .35);
        btn.innerHTML = `<span class="shift-type-emoji">${type.emoji}</span><span>${type.name}</span>`;
        btn.onclick = () => setShift(type.id);
        box.appendChild(btn);
    });
}

function closeModal() { document.getElementById('shiftModal').classList.remove('active'); }

async function setShift(typeId) {
    try {
        await apiPost('/api/set-shift', { ...selectedDate, shift_type_id: typeId });
        tg.HapticFeedback?.notificationOccurred('success');
        closeModal();
        render();
    } catch (e) { showError('Ошибка сохранения: ' + e.message); }
}

async function deleteShift() {
    try {
        await apiPost('/api/delete-shift', selectedDate);
        tg.HapticFeedback?.notificationOccurred('warning');
        closeModal();
        render();
    } catch (e) { showError('Ошибка удаления: ' + e.message); }
}