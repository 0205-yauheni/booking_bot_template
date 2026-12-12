from aiogram.types import (
    ReplyKeyboardMarkup, KeyboardButton,       # Нижняя клавиатура и её кнопки
    InlineKeyboardMarkup, InlineKeyboardButton # Инлайн-кнопки прямо под сообщением
)
from storage import load_data, get_available_slots  # Функции работы с базой и слотами

# ================= ГЛАВНОЕ МЕНЮ ВНИЗУ ЭКРАНА =================
def get_main_kb(user_id: int, barber_id: int, demo_mode: bool = True) -> ReplyKeyboardMarkup:
    buttons = [
        [KeyboardButton(text='📅 Записаться'), KeyboardButton(text='❌ Моя запись')],
        [KeyboardButton(text='✂️ Услуги и прайс'), KeyboardButton(text='📸 Портфолио')],
        [KeyboardButton(text='📍 Контакты и адрес')]
    ]
    # В демо-режиме (demo_mode=True) админку видят все заказчики, в боевом — только владелец
    if demo_mode or user_id == barber_id:
        buttons.append([
            KeyboardButton(text='📋 Расписание записей'),
            KeyboardButton(text='🛠 Админ-панель')
        ])
    return ReplyKeyboardMarkup(keyboard=buttons, resize_keyboard=True)

# ================= МЕНЮ ВЫБОРА ОСНОВНОЙ УСЛУГИ =================
def get_services_kb() -> ReplyKeyboardMarkup:
    data = load_data()
    # Показываем только основные услуги (у которых длительность > 0 мин)
    buttons = [
        [KeyboardButton(text=f"{name} ({info['price']} BYN • {info['duration']} мин)")]
        for name, info in data["prices"].items()
        if info["duration"] > 0
    ]
    buttons.append([KeyboardButton(text="❌ Отмена")])  # Кнопка отмены в самом низу
    return ReplyKeyboardMarkup(keyboard=buttons, resize_keyboard=True)

# ================= ИНЛАЙН-КНОПКИ СО СВОБОДНЫМИ ДНЯМИ =================
def get_days_kb(duration: int) -> InlineKeyboardMarkup:
    data = load_data()
    # Показываем только те дни, где есть окна нужной длительности
    raw_btns = [
        InlineKeyboardButton(text=f"📆 {day}", callback_data=f"day:{day}")
        for day, slots in data["schedule"].items()
        if get_available_slots(slots, duration)
    ]
    # Раскладываем кнопки сеткой по 2 штуки в ряд
    buttons = [raw_btns[i:i + 2] for i in range(0, len(raw_btns), 2)]
    return InlineKeyboardMarkup(inline_keyboard=buttons)

# ================= ИНЛАЙН-КНОПКИ СО СВОБОДНЫМИ ЧАСАМИ =================
def get_slots_kb(day: str, duration: int) -> InlineKeyboardMarkup:
    data = load_data()
    raw_slots = data["schedule"].get(day, [])
    valid_slots = get_available_slots(raw_slots, duration)  # Отсеиваем окна, куда услуга не влезет

    raw_btns = [
        InlineKeyboardButton(text=f"🕒 {t}", callback_data=f"slot:{day}:{t}")
        for t in valid_slots
    ]
    # Раскладываем время по 3 кнопки в ряд
    buttons = [raw_btns[i:i + 3] for i in range(0, len(raw_btns), 3)]
    # Добавляем внизу кнопку возврата к выбору дня
    buttons.append([InlineKeyboardButton(text="⬅️ Назад к выбору дня", callback_data="back_to_days")])
    return InlineKeyboardMarkup(inline_keyboard=buttons)