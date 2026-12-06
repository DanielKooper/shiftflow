// Инициализация Telegram Web App
const tg = window.Telegram.WebApp;
tg.ready();
tg.expand();

// Глобальные переменные
let currentDate = new Date();
let currentMode = 'personal';
let userId = tg.initDataUnsafe?.user?.id;
let userName = tg.initDataUnsafe?.user?.first_name || 'Пользователь';

// API базовый URL (будет заменен на Railway URL)
const API_BASE_URL = window.location.origin;

// Инициализация приложения
document.addEventListener('DOMContentLoaded', () => {
    // Показываем имя пользователя
    document.getElementById('userInfo').textContent = `Привет, ${userName}!`;
    
    // Рендерим календарь
    renderCalendar();
    
    // Обработчики навигации
    document.getElementById('prevMonth').addEventListener('click', () => {
        currentDate.setMonth(currentDate.getMonth() - 1);
        renderCalendar();
    });
    
    document.getElementById('nextMonth').addEventListener('click', () => {
        currentDate.setMonth(currentDate.getMonth() + 1);
        renderCalendar();
    });
    
    // Переключатель режимов
    document.querySelectorAll('.mode-btn').forEach(btn => {
        btn.addEventListener('click', (e) => {
            document.querySelectorAll('.mode-btn').forEach(b => b.classList.remove('active'));
            e.target.classList.add('active');
            currentMode = e.target.dataset.mode;
            renderCalendar();
            
            // Показываем/скрываем легенду
            document.getElementById('legendContainer').style.display = 
                currentMode === 'team' ? 'block' : 'none';
        });
    });
    
    // Закрытие модального окна
    document.getElementById('closeModal').addEventListener('click', () => {
        document.getElementById('shiftModal').classList.remove('active');
    });
});

// Рендер календаря
async function renderCalendar() {
    const year = currentDate.getFullYear();
    const month = currentDate.getMonth();
    
    // Обновляем заголовок
    const monthNames = ['Январь', 'Февраль', 'Март', 'Апрель', 'Май', 'Июнь',
                        'Июль', 'Август', 'Сентябрь', 'Октябрь', 'Ноябрь', 'Декабрь'];
    document.getElementById('monthTitle').textContent = `${monthNames[month]} ${year}`;
    
    // Получаем данные с сервера
    const data = await fetchCalendarData(year, month, currentMode);
    
    // Рендерим сетку календаря
    renderCalendarGrid(year, month, data.shifts);
    
    // Рендерим легенду (для режима команды)
    if (currentMode === 'team' && data.legend) {
        renderLegend(data.legend);
    }
}

// Получение данных календаря с сервера
async function fetchCalendarData(year, month, mode) {
    try {
        const response = await fetch(`${API_BASE_URL}/api/calendar?year=${year}&month=${month}&mode=${mode}&user_id=${userId}`);
        if (!response.ok) throw new Error('Ошибка загрузки данных');
        return await response.json();
    } catch (error) {
        console.error('Error fetching calendar data:', error);
        // Возвращаем пустые данные для демонстрации
        return { shifts: {}, legend: [] };
    }
}

// Рендер сетки календаря
function renderCalendarGrid(year, month, shifts) {
    const grid = document.getElementById('calendarGrid');
    grid.innerHTML = '';
    
    const firstDay = new Date(year, month, 1);
    const lastDay = new Date(year, month + 1, 0);
    const daysInMonth = lastDay.getDate();
    
    // Смещение первого дня (0 = воскресенье, нужно начать с понедельника)
    let startingDay = firstDay.getDay() - 1;
    if (startingDay < 0) startingDay = 6;
    
    // Пустые ячейки до первого дня
    for (let i = 0; i < startingDay; i++) {
        const emptyDay = document.createElement('div');
        emptyDay.className = 'calendar-day empty';
        grid.appendChild(emptyDay);
    }
    
    // Дни месяца
    const today = new Date();
    for (let day = 1; day <= daysInMonth; day++) {
        const dayElement = document.createElement('div');
        dayElement.className = 'calendar-day';
        
        // Проверяем, сегодня ли это
        if (year === today.getFullYear() && month === today.getMonth() && day === today.getDate()) {
            dayElement.classList.add('today');
        }
        
        const dateKey = `${year}-${String(month + 1).padStart(2, '0')}-${String(day).padStart(2, '0')}`;
        const dayShifts = shifts[dateKey];
        
        // Номер дня
        const dayNumber = document.createElement('div');
        dayNumber.className = 'day-number';
        dayNumber.textContent = day;
        dayElement.appendChild(dayNumber);
        
        // Эмодзи смены
        if (dayShifts) {
            const emojiContainer = document.createElement('div');
            emojiContainer.className = 'shift-emoji';
            
            if (Array.isArray(dayShifts)) {
                if (dayShifts.length <= 3) {
                    emojiContainer.textContent = dayShifts.join('');
                } else {
                    emojiContainer.textContent = dayShifts.slice(0, 3).join('') + '+';
                }
                emojiContainer.classList.add('multiple');
            } else {
                emojiContainer.textContent = dayShifts;
            }
            
            dayElement.appendChild(emojiContainer);
        }
        
        // Обработчик клика
        dayElement.addEventListener('click', () => {
            if (currentMode === 'personal') {
                openShiftModal(year, month, day);
            }
        });
        
        grid.appendChild(dayElement);
    }
}

// Рендер легенды
function renderLegend(legend) {
    const legendList = document.getElementById('legendList');
    legendList.innerHTML = '';
    
    if (!legend || legend.length === 0) {
        legendList.innerHTML = '<div style="opacity: 0.7; text-align: center;">Пока никто не отметил смены</div>';
        return;
    }
    
    legend.forEach(member => {
        const item = document.createElement('div');
        item.className = 'legend-item';
        
        const avatar = document.createElement('div');
        avatar.className = 'legend-avatar';
        avatar.textContent = member.username.charAt(0).toUpperCase();
        
        const info = document.createElement('div');
        info.className = 'legend-info';
        
        const name = document.createElement('div');
        name.className = 'legend-name';
        name.textContent = `@${member.username}`;
        
        const shifts = document.createElement('div');
        shifts.className = 'legend-shifts';
        shifts.textContent = member.shifts.join(', ');
        
        info.appendChild(name);
        info.appendChild(shifts);
        
        item.appendChild(avatar);
        item.appendChild(info);
        
        legendList.appendChild(item);
    });
}

// Открытие модального окна выбора смены
async function openShiftModal(year, month, day) {
    const modal = document.getElementById('shiftModal');
    const modalDate = document.getElementById('modalDate');
    const shiftTypes = document.getElementById('shiftTypes');
    
    const dateStr = `${String(day).padStart(2, '0')}.${String(month + 1).padStart(2, '0')}.${year}`;
    modalDate.textContent = `📅 ${dateStr}`;
    
    // Получаем типы смен пользователя
    const types = await fetchShiftTypes();
    
    shiftTypes.innerHTML = '';
    types.forEach(type => {
        const btn = document.createElement('button');
        btn.className = 'shift-type-btn';
        
        const emoji = document.createElement('span');
        emoji.className = 'shift-type-emoji';
        emoji.textContent = type.emoji;
        
        const name = document.createElement('span');
        name.textContent = type.name;
        
        btn.appendChild(emoji);
        btn.appendChild(name);
        
        btn.addEventListener('click', () => {
            setShift(year, month, day, type.id);
        });
        
        shiftTypes.appendChild(btn);
    });
    
    modal.classList.add('active');
}

// Получение типов смен
async function fetchShiftTypes() {
    try {
        const response = await fetch(`${API_BASE_URL}/api/shift-types?user_id=${userId}`);
        if (!response.ok) throw new Error('Ошибка загрузки типов смен');
        return await response.json();
    } catch (error) {
        console.error('Error fetching shift types:', error);
        return [];
    }
}

// Установка смены
async function setShift(year, month, day, shiftTypeId) {
    try {
        const response = await fetch(`${API_BASE_URL}/api/set-shift`, {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({
                user_id: userId,
                year,
                month,
                day,
                shift_type_id: shiftTypeId
            })
        });
        
        if (!response.ok) throw new Error('Ошибка сохранения смены');
        
        document.getElementById('shiftModal').classList.remove('active');
        renderCalendar();
        
        // Вибрация (если поддерживается)
        if (tg.HapticFeedback) {
            tg.HapticFeedback.notificationOccurred('success');
        }
    } catch (error) {
        console.error('Error setting shift:', error);
        alert('Ошибка сохранения смены');
    }
}