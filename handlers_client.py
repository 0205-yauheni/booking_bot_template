import os  # Для чтения переменных окружения на сервере
from aiogram import Router, F, Bot  # Router — мини-диспетчер для этого файла, F — фильтр текста
from aiogram.filters import CommandStart  # Фильтр команды /start
from aiogram.types import (
    Message, CallbackQuery,               # Сообщения и нажатия на инлайн-кнопки
    ReplyKeyboardMarkup, KeyboardButton,  # Нижняя клавиатура
    InlineKeyboardMarkup, InlineKeyboardButton  # Инлайн-кнопки в чате
)
from aiogram.fsm.context import FSMContext  # «Блокнот» для запоминания ответов по шагам

# Подключаем наши соседние файлы
from storage import load_data, save_data, time_to_min, min_to_time
from states import Booking
from keyboards import get_main_kb, get_services_kb, get_days_kb, get_slots_kb
from texts import WELCOME_TEXT, PORTFOLIO_URL, PORTFOLIO_BTN_TEXT, PORTFOLIO_TEXT, CONTACTS_TEXT

router = Router()  # Создаём роутер для клиентских команд (потом подключим его в bot.py)

# Настройки владельца и демо-режима (берутся с сервера или по умолчанию)
BARBER_ID = int(os.getenv("BARBER_ID", "682264805"))
DEMO_MODE = os.getenv("DEMO_MODE", "1") == "1"  # "1" — демо-режим включён (админку видят все)

# ================= БАЗОВЫЕ КОМАНДЫ И КНОПКИ ГЛАВНОГО МЕНЮ =================

# Реакция на команду /start
@router.message(CommandStart())
async def cmd_start(message: Message, state: FSMContext):
    await state.clear()  # Сбрасываем любые незавершённые шаги записи
    await message.answer(
        WELCOME_TEXT.format(name=message.from_user.first_name),
        reply_markup=get_main_kb(message.from_user.id, BARBER_ID, DEMO_MODE),
        parse_mode="HTML"
    )

# Реакция на кнопку "❌ Отмена" на любом шаге
@router.message(F.text == "❌ Отмена")
async def cancel_action(message: Message, state: FSMContext):
    await state.clear()
    await message.answer(
        "Действие отменено. Возвращаемся в меню 👇",
        reply_markup=get_main_kb(message.from_user.id, BARBER_ID, DEMO_MODE)
    )

# Кнопка "✂️ Услуги и прайс" — выводит список всех услуг из базы
@router.message(F.text == '✂️ Услуги и прайс')
async def show_price(message: Message):
    data = load_data()
    lines = ["✂️ <b>Актуальный прайс-лист:</b>\n"] + [
        f"• {name} — <b>{info['price']} BYN</b> ({info['duration']} мин)"
        if info['duration'] > 0 else f"• {name} — <b>{info['price']} BYN</b> (доп. услуга)"
        for name, info in data["prices"].items()
    ]
    await message.answer("\n".join(lines), parse_mode="HTML")

# Кнопка "📸 Портфолио" — отправляет текст и кнопку-ссылку
@router.message(F.text == '📸 Портфолио')
async def show_portfolio(message: Message):
    kb = InlineKeyboardMarkup(inline_keyboard=[[
        InlineKeyboardButton(text=PORTFOLIO_BTN_TEXT, url=PORTFOLIO_URL)
    ]])
    await message.answer(PORTFOLIO_TEXT, reply_markup=kb, parse_mode="HTML")

# Кнопка "📍 Контакты и адрес"
@router.message(F.text == '📍 Контакты и адрес')
async def show_contacts(message: Message):
    await message.answer(CONTACTS_TEXT, parse_mode="HTML")

# ================= ПРОСМОТР И ОТМЕНА ЗАПИСИ САМИМ КЛИЕНТОМ =================

# Кнопка "❌ Моя запись" — ищет активные записи этого пользователя
@router.message(F.text == "❌ Моя запись")
async def my_bookings_menu(message: Message):
    data = load_data()
    user_id = message.from_user.id
    found_bookings = [
        (day, b) for day, items in data.get("bookings", {}).items()
        for b in items if b["client_id"] == user_id
    ]

    if not found_bookings:
        await message.answer("У вас пока нет активных записей. Нажмите «📅 Записаться», чтобы выбрать время!")
        return

    days_list = list(data["bookings"].keys())
    for day, b in found_bookings:
        day_idx = days_list.index(day)
        cancel_kb = InlineKeyboardMarkup(inline_keyboard=[[
            InlineKeyboardButton(text="🗑 Отменить эту запись", callback_data=f"cl_cancel|{day_idx}|{b['time']}")
        ]])
        await message.answer(
            f"📌 <b>Ваша запись:</b>\n"
            f"📆 <b>День:</b> {day}\n"
            f"🕒 <b>Время:</b> {b['time']}–{b['end_time']}\n"
            f"✂️ <b>Услуга:</b> {b['service']}\n"
            f"📊 <b>Статус:</b> {b['status']}",
            reply_markup=cancel_kb,
            parse_mode="HTML"
        )

# Обработка нажатия на кнопку "🗑 Отменить эту запись"
@router.callback_query(F.data.startswith("cl_cancel|"))
async def process_client_cancel(callback: CallbackQuery, bot: Bot):
    _, day_idx_str, time_slot = callback.data.split("|")
    day_idx = int(day_idx_str)
    data = load_data()

    days_list = list(data.get("bookings", {}).keys())
    if day_idx >= len(days_list):
        await callback.answer("Запись уже неактуальна.", show_alert=True)
        return

    day = days_list[day_idx]
    user_id = callback.from_user.id
    target_booking = next(
        (b for b in data["bookings"].get(day, []) if b["time"] == time_slot and b["client_id"] == user_id),
        None
    )

    if not target_booking:
        await callback.answer("Запись не найдена.", show_alert=True)
        return

    # Возвращаем все 30-минутные слоты отменённой услуги обратно в свободное расписание
    duration = time_to_min(target_booking["end_time"]) - time_to_min(target_booking["time"])
    start_m = time_to_min(time_slot)
    restored_slots = [min_to_time(start_m + i * 30) for i in range((duration + 29) // 30)]

    current_slots = set(data["schedule"].setdefault(day, []))
    current_slots.update(restored_slots)
    data["schedule"][day] = sorted(current_slots, key=time_to_min)

    # Удаляем запись из списка бронирований
    data["bookings"][day] = [
        b for b in data["bookings"][day]
        if not (b["time"] == time_slot and b["client_id"] == user_id)
    ]
    save_data(data)

    await callback.message.edit_text(
        f"❌ Ваша запись на <b>{day} в {time_slot}</b> отменена. Окно снова свободно.",
        parse_mode="HTML"
    )
    # Если это не демо-режим — уведомляем владельца об отмене
    if not DEMO_MODE:
        await bot.send_message(
            BARBER_ID,
            f"⚠️ <b>Клиент отменил запись!</b>\n📆 {day} в {time_slot}\n👤 {target_booking['client']}\nОкно вернулось в график.",
            parse_mode="HTML"
        )
    await callback.answer()
# ================= ПОШАГОВАЯ ЗАПИСЬ КЛИЕНТА =================

# Шаг 1: Клиент нажал "📅 Записаться" -> показываем кнопки основных услуг
@router.message(F.text == "📅 Записаться")
async def start_booking(message: Message, state: FSMContext):
    await state.set_state(Booking.service)
    await message.answer("Выберите нужную услугу 👇", reply_markup=get_services_kb())

# Шаг 2: Клиент выбрал услугу -> предлагаем доп. услуги (0 мин) или сразу дни
@router.message(Booking.service)
async def process_service(message: Message, state: FSMContext):
    data = load_data()
    matched_durations = [
        info["duration"] for name, info in data["prices"].items()
        if message.text.startswith(name) and info["duration"] > 0
    ]
    if not matched_durations:
        await message.answer("Пожалуйста, выберите услугу с помощью кнопок ниже 👇")
        return

    chosen_duration = matched_durations[0]
    days_kb = get_days_kb(chosen_duration)

    if not days_kb.inline_keyboard:
        await message.answer(
            "😔 Свободных окон пока нет. Попробуйте выбрать другой день!",
            reply_markup=get_main_kb(message.from_user.id, BARBER_ID, DEMO_MODE)
        )
        await state.clear()
        return

    await state.update_data(service=message.text, duration=chosen_duration)

    # Проверяем, есть ли в прайсе доп. услуги на 0 минут (например, Воск или Укладка)
    addons = [
        (idx, name, info["price"])
        for idx, (name, info) in enumerate(data["prices"].items())
        if info["duration"] == 0
    ]

    if addons:
        addon_btns = [
            [InlineKeyboardButton(text=f"➕ {name} (+{price} BYN)", callback_data=f"addon|{idx}")]
            for idx, name, price in addons
        ]
        addon_btns.append([InlineKeyboardButton(text="➡️ Нет, перейти к выбору дня", callback_data="addon|none")])
        await state.set_state(Booking.day)
        await message.answer(
            "Хотите добавить дополнительную услугу? 👇",
            reply_markup=InlineKeyboardMarkup(inline_keyboard=addon_btns)
        )
    else:
        await state.set_state(Booking.day)
        await message.answer("Отлично! Теперь выберите удобный день 👇", reply_markup=days_kb)

# Обработка выбора дополнительной услуги (0 мин)
@router.callback_query(Booking.day, F.data.startswith("addon|"))
async def process_addon(callback: CallbackQuery, state: FSMContext):
    choice = callback.data.split("|")[1]
    user_data = await state.get_data()
    service_text = user_data["service"]
    duration = user_data["duration"]

    if choice != "none":
        idx = int(choice)
        data = load_data()
        services = list(data.get("prices", {}).items())
        if idx < len(services):
            addon_name, addon_info = services[idx]
            service_text = f"{service_text} + {addon_name} ({addon_info['price']} BYN)"
            await state.update_data(service=service_text)

    await callback.message.edit_text(
        f"Выбрано: <b>{service_text}</b>\nТеперь выберите удобный день 👇",
        reply_markup=get_days_kb(duration),
        parse_mode="HTML"
    )
    await callback.answer()

# Шаг 3: Клиент выбрал день -> показываем сетку свободного времени
@router.callback_query(Booking.day, F.data.startswith("day:"))
async def process_day(callback: CallbackQuery, state: FSMContext):
    day = callback.data.split(":", 1)[1]
    user_data = await state.get_data()
    await state.update_data(day=day)
    await state.set_state(Booking.time)
    await callback.message.edit_text(
        f"Выбран день: <b>{day}</b>\nВыберите свободное время 👇",
        reply_markup=get_slots_kb(day, user_data["duration"]),
        parse_mode="HTML"
    )
    await callback.answer()

# Кнопка "⬅️ Назад к выбору дня"
@router.callback_query(Booking.time, F.data == "back_to_days")
async def process_back_to_days(callback: CallbackQuery, state: FSMContext):
    user_data = await state.get_data()
    await state.set_state(Booking.day)
    await callback.message.edit_text(
        "Выберите удобный день 👇",
        reply_markup=get_days_kb(user_data["duration"])
    )
    await callback.answer()

# Шаг 4: Клиент выбрал время -> проверяем сохранённый контакт для автозаполнения
@router.callback_query(Booking.time, F.data.startswith("slot:"))
async def process_slot(callback: CallbackQuery, state: FSMContext):
    _, day, time_slot = callback.data.split(":", 2)
    await state.update_data(time=time_slot)
    await state.set_state(Booking.phone)

    data = load_data()
    saved_contact = data.get("clients", {}).get(str(callback.from_user.id))

    await callback.message.edit_text(f"Выбрано: <b>{day} в {time_slot}</b>", parse_mode="HTML")

    if saved_contact:
        contact_kb = ReplyKeyboardMarkup(
            keyboard=[[KeyboardButton(text=saved_contact)], [KeyboardButton(text="❌ Отмена")]],
            resize_keyboard=True
        )
        await callback.message.answer(
            "Нажмите кнопку ниже для автозаполнения или напишите <b>имя и телефон</b> 👇",
            reply_markup=contact_kb,
            parse_mode="HTML"
        )
    else:
        await callback.message.answer("Теперь напишите ваше <b>имя и номер телефона</b> 👇", parse_mode="HTML")
    await callback.answer()

# Шаг 5 (Финал): Клиент ввёл имя и телефон -> бронируем время и отправляем заявку
@router.message(Booking.phone)
async def process_phone(message: Message, state: FSMContext, bot: Bot):
    user_data = await state.get_data()
    day = user_data["day"]
    time_slot = user_data["time"]
    service = user_data["service"]
    duration = user_data["duration"]

    start_m = time_to_min(time_slot)
    slots_to_book = {min_to_time(start_m + i * 30) for i in range((duration + 29) // 30)}
    data = load_data()

    # Защита от одновременной записи двух клиентов на одно окно
    available_now = set(data.get("schedule", {}).get(day, []))
    if not slots_to_book.issubset(available_now):
        await message.answer(
            "😔 Упс! Это время уже успели занять. Выберите другое окно 👇",
            reply_markup=get_main_kb(message.from_user.id, BARBER_ID, DEMO_MODE)
        )
        await state.clear()
        return

    # Запоминаем контакт клиента для будущих визитов (кроме ручной записи самим мастером)
    if message.from_user.id != BARBER_ID:
        data["clients"][str(message.from_user.id)] = message.text.strip()

    # Вычёркиваем занятые слоты из расписания
    if day in data["schedule"]:
        data["schedule"][day] = [s for s in data["schedule"][day] if s not in slots_to_book]

    # Сохраняем запись в журнал
    day_bookings = data["bookings"].setdefault(day, [])
    day_bookings.append({
        "time": time_slot,
        "end_time": min_to_time(start_m + duration),
        "service": service,
        "client": message.text.strip(),
        "client_id": message.from_user.id,
        "status": "⏳ Ожидает"
    })
    day_bookings.sort(key=lambda b: time_to_min(b["time"]))
    save_data(data)

    day_idx = list(data["bookings"].keys()).index(day)
    approve_kb = InlineKeyboardMarkup(inline_keyboard=[[
        InlineKeyboardButton(text="✅ Принять", callback_data=f"ans|ok|{message.from_user.id}|{day_idx}|{time_slot}|{duration}"),
        InlineKeyboardButton(text="❌ Отклонить", callback_data=f"ans|no|{message.from_user.id}|{day_idx}|{time_slot}|{duration}")
    ]])

    order_text = (
        f"🔥 <b>Новая заявка на запись!</b>\n\n"
        f"✂️ <b>Услуга:</b> {service}\n"
        f"📆 <b>День:</b> {day}\n"
        f"🕒 <b>Время:</b> {time_slot} – {min_to_time(start_m + duration)}\n"
        f"👤 <b>Клиент:</b> {message.text.strip()}\n"
        f"🔗 <b>Профиль:</b> @{message.from_user.username or 'без username'}"
    )

    # В демо-режиме заявка приходит самому тестирующему, в боевом — владельцу BARBER_ID
    recipient_id = message.from_user.id if DEMO_MODE else BARBER_ID
    await bot.send_message(recipient_id, order_text, reply_markup=approve_kb, parse_mode="HTML")
    await message.answer(
        "✅ Заявка отправлена! Ожидайте подтверждения в этом чате.",
        reply_markup=get_main_kb(message.from_user.id, BARBER_ID, DEMO_MODE)
    )
    await state.clear()