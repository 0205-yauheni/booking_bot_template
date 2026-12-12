import os  # Для чтения переменных окружения на сервере
from aiogram import Router, F, Bot  # Router — мини-диспетчер для админки, F — фильтр текста
from aiogram.types import (
    Message, CallbackQuery,               # Сообщения и нажатия на инлайн-кнопки
    ReplyKeyboardMarkup, KeyboardButton,  # Нижняя клавиатура
    InlineKeyboardMarkup, InlineKeyboardButton  # Инлайн-кнопки под сообщением
)
from aiogram.fsm.context import FSMContext  # «Блокнот» шагов FSM

# Подключаем наши соседние модули
from storage import load_data, save_data, time_to_min, min_to_time, generate_half_hour_slots
from states import AdminState
from keyboards import get_main_kb
from texts import BOOKING_CONFIRMED_CLIENT

router = Router()  # Роутер для всех кнопок и команд администратора

# Настройки владельца и демо-режима (берутся с сервера или по умолчанию)
BARBER_ID = int(os.getenv("BARBER_ID", "682264805"))
DEMO_MODE = os.getenv("DEMO_MODE", "1") == "1"  # В демо-режиме админка открыта всем заказчикам

# Вспомогательная проверка: пускать ли пользователя в админку
def is_admin(user_id: int) -> bool:
    return DEMO_MODE or user_id == BARBER_ID

# Умный перевод любого формата времени ("80", "1:20", "1.5", "0") в минуты
def parse_duration_to_minutes(text: str) -> int | None:
    text = text.strip().replace(",", ".")
    if text.isdigit():
        val = int(text)
        return val if 0 <= val <= 300 else None
    if ":" in text:
        parts = text.split(":")
        if len(parts) == 2 and parts[0].isdigit() and parts[1].isdigit():
            val = int(parts[0]) * 60 + int(parts[1])
            return val if 0 <= val <= 300 else None
    try:
        val = round(float(text) * 60)
        return val if 0 <= val <= 300 else None
    except ValueError:
        return None

# ================= МОДЕРАЦИЯ ЗАЯВОК (ПРИНЯТЬ / ОТКЛОНИТЬ) =================
@router.callback_query(F.data.startswith("ans|"))
async def process_barber_decision(callback: CallbackQuery, bot: Bot):
    if not is_admin(callback.from_user.id):
        await callback.answer("Эта кнопка только для мастера!", show_alert=True)
        return

    # Разбираем данные из кнопки: решение, ID клиента, индекс дня, время, длительность
    _, decision, client_id_str, day_idx_str, time_slot, duration_str = callback.data.split("|")
    client_id = int(client_id_str)
    day_idx = int(day_idx_str)
    duration = int(duration_str)

    data = load_data()
    days_list = list(data.get("bookings", {}).keys())
    if day_idx >= len(days_list):
        await callback.answer("Этот день уже удалён из базы.", show_alert=True)
        return
    day = days_list[day_idx]

    if decision == "ok":
        # Меняем статус заявки на «Подтверждено»
        for b in data["bookings"].get(day, []):
            if b["time"] == time_slot and b["client_id"] == client_id:
                b["status"] = "✅ Подтверждено"
                break
        save_data(data)

        await callback.message.edit_text(
            callback.message.text + "\n\n<b>Статус: ✅ Запись подтверждена</b>",
            parse_mode="HTML"
        )
        await bot.send_message(
            client_id,
            BOOKING_CONFIRMED_CLIENT.format(day=day, time=time_slot),
            parse_mode="HTML"
        )
    else:
        # Возвращаем все 30-минутные слоты обратно в свободное расписание при отказе
        start_m = time_to_min(time_slot)
        restored_slots = [min_to_time(start_m + i * 30) for i in range((duration + 29) // 30)]

        current_slots = set(data["schedule"].setdefault(day, []))
        current_slots.update(restored_slots)
        data["schedule"][day] = sorted(current_slots, key=time_to_min)

        # Удаляем заявку из списка записей
        data["bookings"][day] = [
            b for b in data["bookings"].get(day, [])
            if not (b["time"] == time_slot and b["client_id"] == client_id)
        ]
        save_data(data)

        await callback.message.edit_text(
            callback.message.text + "\n\n<b>Статус: ❌ Отклонено (слоты возвращены)</b>",
            parse_mode="HTML"
        )
        await bot.send_message(
            client_id,
            f"😔 К сожалению, запись на <b>{day} в {time_slot}</b> отклонена мастером. Попробуйте выбрать другое время.",
            parse_mode="HTML"
        )
    await callback.answer()

# ================= ЖУРНАЛ ЗАПИСЕЙ И ГЛАВНОЕ МЕНЮ АДМИНКИ =================
@router.message(F.text == "📋 Расписание записей")
async def show_barber_bookings(message: Message):
    if not is_admin(message.from_user.id):
        return
    data = load_data()
    active_days = {day: items for day, items in data.get("bookings", {}).items() if items}
    if not active_days:
        await message.answer("📭 Пока активных записей нет.")
        return

    lines = ["📋 <b>Журнал записей клиентов:</b>\n"]
    for day, items in active_days.items():
        lines.append(f"📆 <b>{day}</b>")
        for b in items:
            lines.append(f"  🕒 {b['time']}–{b['end_time']} | {b['service']}\n      👤 {b['client']} ({b['status']})")
        lines.append("")

    await message.answer("\n".join(lines), parse_mode="HTML")

@router.message(F.text == "🛠 Админ-панель")
async def open_admin_panel(message: Message):
    if not is_admin(message.from_user.id):
        return
    admin_kb = InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text="➕ Добавить рабочий день", callback_data="adm:add_day")],
        [InlineKeyboardButton(text="⏰ Закрыть слот (обед / перерыв)", callback_data="adm:toggle_slot_menu")],
        [InlineKeyboardButton(text="🗑 Удалить день из расписания", callback_data="adm:del_day_menu")],
        [InlineKeyboardButton(text="✂️ Добавить / изменить услугу", callback_data="adm:edit_srv")],
        [InlineKeyboardButton(text="❌ Удалить услугу из прайса", callback_data="adm:del_srv_menu")]
    ])
    await message.answer(
        "🛠 <b>Панель управления:</b>\nВыберите действие 👇",
        reply_markup=admin_kb,
        parse_mode="HTML"
    )

# --- 1. ДОБАВЛЕНИЕ РАБОЧЕГО ДНЯ ---
@router.callback_query(F.data == "adm:add_day")
async def admin_add_day_start(callback: CallbackQuery, state: FSMContext):
    if not is_admin(callback.from_user.id):
        return
    await state.set_state(AdminState.add_day)
    await callback.message.answer(
        "Введите день/дату, на который нужно открыть запись (например: <b>Сб 12.12</b>):",
        parse_mode="HTML",
        reply_markup=ReplyKeyboardMarkup(keyboard=[[KeyboardButton(text="❌ Отмена")]], resize_keyboard=True)
    )
    await callback.answer()

@router.message(AdminState.add_day)
async def admin_add_day_process(message: Message, state: FSMContext):
    if not is_admin(message.from_user.id):
        return
    await state.update_data(new_day=message.text.strip())
    await state.set_state(AdminState.add_slots)
    await message.answer("Теперь введите рабочие часы через дефис (например: <b>10-19</b>):", parse_mode="HTML")

@router.message(AdminState.add_slots)
async def admin_add_slots_process(message: Message, state: FSMContext):
    if not is_admin(message.from_user.id):
        return
    try:
        clean_text = message.text.strip().replace(":00", "")
        start_h, end_h = map(int, clean_text.split("-"))
        if not (0 <= start_h < end_h <= 24):
            raise ValueError
    except ValueError:
        await message.answer("❌ Неверный формат. Введите часы работы через дефис, например: <b>10-19</b>", parse_mode="HTML")
        return

    user_data = await state.get_data()
    new_day = user_data["new_day"]
    slots = generate_half_hour_slots(start_h, end_h)  # Нарезаем день по 30 минут

    data = load_data()
    data["schedule"][new_day] = slots
    save_data(data)

    await state.clear()
    await message.answer(
        f"✅ Окна на <b>{new_day}</b> с {start_h:02d}:00 до {end_h:02d}:00 добавлены ({len(slots)} слотов по 30 мин).",
        parse_mode="HTML",
        reply_markup=get_main_kb(message.from_user.id, BARBER_ID, DEMO_MODE)
    )

# --- 2. ЗАКРЫТИЕ ОТДЕЛЬНОГО СЛОТА (ОБЕД / ПЕРЕРЫВ) ---
@router.callback_query(F.data == "adm:toggle_slot_menu")
async def admin_toggle_slot_days(callback: CallbackQuery):
    if not is_admin(callback.from_user.id):
        return
    data = load_data()
    days = list(data.get("schedule", {}).keys())
    if not days:
        await callback.answer("Сначала добавьте хотя бы один рабочий день.", show_alert=True)
        return

    buttons = [[InlineKeyboardButton(text=f"📆 {day}", callback_data=f"ts_day|{idx}")] for idx, day in enumerate(days)]
    await callback.message.edit_text(
        "Выберите день, в котором нужно закрыть конкретный слот:",
        reply_markup=InlineKeyboardMarkup(inline_keyboard=buttons)
    )
    await callback.answer()

@router.callback_query(F.data.startswith("ts_day|"))
async def admin_toggle_slot_list(callback: CallbackQuery):
    if not is_admin(callback.from_user.id):
        return
    day_idx = int(callback.data.split("|")[1])
    data = load_data()
    days = list(data.get("schedule", {}).keys())
    if day_idx >= len(days):
        await callback.answer("День не найден.", show_alert=True)
        return

    day = days[day_idx]
    free_slots = data["schedule"].get(day, [])
    if not free_slots:
        await callback.message.edit_text(f"На <b>{day}</b> свободных слотов больше нет.", parse_mode="HTML")
        await callback.answer()
        return

    raw_btns = [InlineKeyboardButton(text=f"❌ {t}", callback_data=f"ts_off|{day_idx}|{t}") for t in free_slots]
    buttons = [raw_btns[i:i + 3] for i in range(0, len(raw_btns), 3)]
    await callback.message.edit_text(
        f"📆 <b>{day}</b> — нажмите на свободное время, чтобы закрыть его (например, на обед):",
        reply_markup=InlineKeyboardMarkup(inline_keyboard=buttons),
        parse_mode="HTML"
    )
    await callback.answer()

# Обработка нажатия на конкретный слот для его закрытия (обед / перерыв)
@router.callback_query(F.data.startswith("ts_off|"))
async def admin_toggle_slot_confirm(callback: CallbackQuery):
    # Проверяем права доступа (в демо-режиме пускает всех)
    if not is_admin(callback.from_user.id):
        return

    # Разбираем данные из кнопки: индекс дня и выбранное время
    _, day_idx_str, slot_time = callback.data.split("|")
    day_idx = int(day_idx_str)

    # Загружаем базу и проверяем, существует ли ещё этот день
    data = load_data()
    days = list(data.get("schedule", {}).keys())
    if day_idx >= len(days):
        await callback.answer("День не найден.", show_alert=True)
        return

    day = days[day_idx]
    # Если слот есть в расписании — удаляем его и сохраняем базу
    if slot_time in data["schedule"].get(day, []):
        data["schedule"][day].remove(slot_time)
        save_data(data)
        await callback.message.edit_text(
            f"✅ Слот <b>{slot_time}</b> на <b>{day}</b> успешно закрыт.",
            parse_mode="HTML"
        )
    else:
        await callback.answer("Это окно уже занято или закрыто.", show_alert=True)
    await callback.answer()

# --- 3. УДАЛЕНИЕ ДНЯ ИЗ РАСПИСАНИЯ ---
@router.callback_query(F.data == "adm:del_day_menu")
async def admin_del_day_menu(callback: CallbackQuery):
    if not is_admin(callback.from_user.id):
        return
    data = load_data()
    days = list(data.get("schedule", {}).keys())
    if not days:
        await callback.answer("В расписании нет дней для удаления.", show_alert=True)
        return

    buttons = [[InlineKeyboardButton(text=f"🗑 {day}", callback_data=f"del_day|{idx}")] for idx, day in enumerate(days)]
    await callback.message.edit_text(
        "Выберите день, который нужно удалить:",
        reply_markup=InlineKeyboardMarkup(inline_keyboard=buttons)
    )
    await callback.answer()

@router.callback_query(F.data.startswith("del_day|"))
async def admin_del_day_confirm(callback: CallbackQuery):
    if not is_admin(callback.from_user.id):
        return
    idx = int(callback.data.split("|")[1])
    data = load_data()
    days = list(data.get("schedule", {}).keys())

    if idx < len(days):
        day_to_remove = days[idx]
        data["schedule"].pop(day_to_remove, None)
        data["bookings"].pop(day_to_remove, None)
        save_data(data)
        await callback.message.edit_text(f"✅ День <b>{day_to_remove}</b> полностью удалён.", parse_mode="HTML")
    await callback.answer()

# --- 4. ДОБАВЛЕНИЕ / ИЗМЕНЕНИЕ УСЛУГИ ---
@router.callback_query(F.data == "adm:edit_srv")
async def admin_edit_service_start(callback: CallbackQuery):
    if not is_admin(callback.from_user.id):
        return
    data = load_data()
    services = list(data.get("prices", {}).keys())

    buttons = [[InlineKeyboardButton(text=f"✏️ {srv}", callback_data=f"ed_srv|{idx}")] for idx, srv in enumerate(services)]
    buttons.append([InlineKeyboardButton(text="➕ Добавить новую услугу", callback_data="ed_srv|new")])

    await callback.message.edit_text(
        "Выберите услугу для изменения или добавьте новую 👇",
        reply_markup=InlineKeyboardMarkup(inline_keyboard=buttons)
    )
    await callback.answer()

@router.callback_query(F.data.startswith("ed_srv|"))
async def admin_edit_service_choice(callback: CallbackQuery, state: FSMContext):
    if not is_admin(callback.from_user.id):
        return
    choice = callback.data.split("|")[1]

    if choice == "new":
        await state.set_state(AdminState.service_name)
        await callback.message.answer(
            "Введите <b>название новой услуги</b>:",
            parse_mode="HTML",
            reply_markup=ReplyKeyboardMarkup(keyboard=[[KeyboardButton(text="❌ Отмена")]], resize_keyboard=True)
        )
    else:
        idx = int(choice)
        data = load_data()
        services = list(data.get("prices", {}).keys())
        if idx >= len(services):
            await callback.answer("Услуга не найдена.", show_alert=True)
            return

        srv_name = services[idx]
        await state.update_data(srv_name=srv_name)
        await state.set_state(AdminState.service_price)
        await callback.message.answer(
            f"Выбрана услуга: <b>{srv_name}</b>\nВведите новую <b>стоимость в BYN</b> (просто число, например: 45):",
            parse_mode="HTML",
            reply_markup=ReplyKeyboardMarkup(keyboard=[[KeyboardButton(text="❌ Отмена")]], resize_keyboard=True)
        )
    await callback.answer()

@router.message(AdminState.service_name)
async def admin_service_name_process(message: Message, state: FSMContext):
    if not is_admin(message.from_user.id):
        return
    await state.update_data(srv_name=message.text.strip())
    await state.set_state(AdminState.service_price)
    await message.answer("Введите <b>стоимость услуги в BYN</b> (просто число, например: 45):", parse_mode="HTML")

@router.message(AdminState.service_price)
async def admin_service_price_process(message: Message, state: FSMContext):
    if not is_admin(message.from_user.id):
        return
    if not message.text.strip().isdigit():
        await message.answer("❌ Введите цену целым числом, например: 45", parse_mode="HTML")
        return
    await state.update_data(srv_price=int(message.text.strip()))
    await state.set_state(AdminState.service_duration)
    await message.answer(
        "Теперь введите <b>длительность услуги</b>:\n\n"
        "• В минутах: например <b>60</b> или <b>80</b>\n"
        "• В часах: например <b>1:20</b> или <b>1:30</b>\n"
        "• Введите <b>0</b> — если услуга без отдельного времени (например, <i>воск</i> или <i>укладка</i>)",
        parse_mode="HTML"
    )

@router.message(AdminState.service_duration)
async def admin_service_duration_process(message: Message, state: FSMContext):
    if not is_admin(message.from_user.id):
        return
    duration = parse_duration_to_minutes(message.text)
    if duration is None:
        await message.answer("❌ Не понял время. Введите в минутах (<b>60</b>), часах (<b>1:20</b>) или <b>0</b>:", parse_mode="HTML")
        return

    user_data = await state.get_data()
    name = user_data["srv_name"]
    price = user_data["srv_price"]

    data = load_data()
    data["prices"][name] = {"price": price, "duration": duration}
    save_data(data)

    await state.clear()
    time_info = f" ({duration} мин)" if duration > 0 else " (доп. услуга без времени)"
    await message.answer(
        f"✅ Услуга сохранена в прайс:\n✂️ <b>{name}</b> — {price} BYN{time_info}",
        parse_mode="HTML",
        reply_markup=get_main_kb(message.from_user.id, BARBER_ID, DEMO_MODE)
    )

# --- 5. УДАЛЕНИЕ УСЛУГИ ИЗ ПРАЙСА ---
@router.callback_query(F.data == "adm:del_srv_menu")
async def admin_del_srv_menu(callback: CallbackQuery):
    if not is_admin(callback.from_user.id):
        return
    data = load_data()
    services = list(data.get("prices", {}).keys())
    if not services:
        await callback.answer("Прайс-лист пуст.", show_alert=True)
        return

    buttons = [[InlineKeyboardButton(text=f"🗑 {srv}", callback_data=f"del_srv|{idx}")] for idx, srv in enumerate(services)]
    await callback.message.edit_text(
        "Выберите услугу, которую нужно удалить из прайса:",
        reply_markup=InlineKeyboardMarkup(inline_keyboard=buttons)
    )
    await callback.answer()

@router.callback_query(F.data.startswith("del_srv|"))
async def admin_del_srv_confirm(callback: CallbackQuery):
    if not is_admin(callback.from_user.id):
        return
    idx = int(callback.data.split("|")[1])
    data = load_data()
    services = list(data.get("prices", {}).keys())

    if idx < len(services):
        srv_to_remove = services[idx]
        data["prices"].pop(srv_to_remove, None)
        save_data(data)
        await callback.message.edit_text(f"✅ Услуга <b>{srv_to_remove}</b> удалена из прайс-листа.", parse_mode="HTML")
    await callback.answer()