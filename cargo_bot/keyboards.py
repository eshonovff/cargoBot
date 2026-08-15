from aiogram.types import ReplyKeyboardMarkup, KeyboardButton, InlineKeyboardMarkup, InlineKeyboardButton
from cargo_bot.texts import get_text, STATUS_MAPPING

def get_keyboard(lang: str) -> ReplyKeyboardMarkup:
    if lang == 'tj':
        return ReplyKeyboardMarkup(keyboard=[
            [KeyboardButton(text="📦 Трек-кодҳои ман"), KeyboardButton(text="➕ Иловаи трек-код")],
            [KeyboardButton(text="🔍 Санҷиши трек-код"), KeyboardButton(text="🚚 Фармоиш")],
            [KeyboardButton(text="🧮 Ҳисобкунак"), KeyboardButton(text="📍 Суроғаҳо")],
            [KeyboardButton(text="💬 Тамос бо мо"), KeyboardButton(text="⚙️ Танзимот")]
        ], resize_keyboard=True)
    else:  # Default to 'ru'
        return ReplyKeyboardMarkup(keyboard=[
            [KeyboardButton(text="📦 Мои трек-коды"), KeyboardButton(text="➕ Добавить трек-код")],
            [KeyboardButton(text="🔍 Проверить статус"), KeyboardButton(text="🚚 Заказать доставку")],
            [KeyboardButton(text="🧮 Калькулятор"), KeyboardButton(text="📍 Адреса складов")],
            [KeyboardButton(text="💬 Поддержка"), KeyboardButton(text="⚙️ Профиль")]
        ], resize_keyboard=True)

def get_language_keyboard() -> ReplyKeyboardMarkup:
    return ReplyKeyboardMarkup(
        keyboard=[[KeyboardButton(text='🇹🇯 Тоҷикӣ'), KeyboardButton(text='🇷🇺 Русский')]], 
        resize_keyboard=True, 
        one_time_keyboard=True
    )

def get_contact_keyboard(lang: str) -> ReplyKeyboardMarkup:
    return ReplyKeyboardMarkup(
        keyboard=[[KeyboardButton(text=get_text('send_phone_btn', lang), request_contact=True)]], 
        resize_keyboard=True, 
        one_time_keyboard=True
    )

def get_tracking_status_keyboard(lang: str) -> ReplyKeyboardMarkup:
    return ReplyKeyboardMarkup(keyboard=[
        [KeyboardButton(text=STATUS_MAPPING['pending'][lang])],
        [KeyboardButton(text=STATUS_MAPPING['in_china'][lang])],
        [KeyboardButton(text=STATUS_MAPPING['in_transit'][lang])],
        [KeyboardButton(text=STATUS_MAPPING['arrived'][lang])],
        [KeyboardButton(text=STATUS_MAPPING['delivered'][lang])],
        [KeyboardButton(text=get_text('btn_back', lang))]
    ], resize_keyboard=True)

def get_calc_type_keyboard(lang: str) -> ReplyKeyboardMarkup:
    return ReplyKeyboardMarkup(keyboard=[
        [KeyboardButton(text=get_text('kg', lang)), KeyboardButton(text=get_text('cube', lang))],
        [KeyboardButton(text=get_text('btn_back', lang))]
    ], resize_keyboard=True)

def get_warehouse_keyboard(lang: str) -> ReplyKeyboardMarkup:
    btns = [KeyboardButton(text=get_text('tj', lang)), KeyboardButton(text=get_text('cn', lang))]
    return ReplyKeyboardMarkup(keyboard=[
        btns,
        [KeyboardButton(text=get_text('btn_back', lang))]
    ], resize_keyboard=True)

def get_china_destination_keyboard(cities, lang: str) -> ReplyKeyboardMarkup:
    rows = [[KeyboardButton(text=city)] for city in cities]
    rows.append([KeyboardButton(text=get_text('btn_back', lang))])
    return ReplyKeyboardMarkup(keyboard=rows, resize_keyboard=True)

def get_back_keyboard(lang: str) -> ReplyKeyboardMarkup:
    return ReplyKeyboardMarkup(keyboard=[[KeyboardButton(text=get_text('btn_back', lang))]], resize_keyboard=True)
