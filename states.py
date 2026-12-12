from aiogram.fsm.state import State, StatesGroup  # Инструменты для создания пошаговых анкет

# ================= ШАГИ ЗАПИСИ КЛИЕНТА =================
class Booking(StatesGroup):
    service = State()  # Шаг 1: выбор основной услуги
    day = State()      # Шаг 2: выбор доп. услуги (воск) и выбор дня
    time = State()     # Шаг 3: выбор свободного времени
    phone = State()    # Шаг 4: ввод имени и номера телефона

# ================= ШАГИ АДМИН-ПАНЕЛИ МАСТЕРА =================
class AdminState(StatesGroup):
    add_day = State()           # Ждём название дня/даты (например, "Сб 12.12")
    add_slots = State()         # Ждём рабочие часы (например, "10-19")
    service_name = State()      # Ждём название новой услуги
    service_price = State()     # Ждём цену услуги в BYN
    service_duration = State()  # Ждём длительность услуги (90, 1:20, 0)