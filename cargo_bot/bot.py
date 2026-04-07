import logging
import re
import asyncio
from typing import List, Tuple

from aiogram import Bot, Dispatcher, Router, F
from aiogram.types import Message, ReplyKeyboardMarkup, KeyboardButton, InlineKeyboardMarkup, InlineKeyboardButton, CallbackQuery
from aiogram.fsm.context import FSMContext
from aiogram.fsm.state import StatesGroup, State
from aiogram.filters import CommandStart, Command
from aiogram.exceptions import TelegramAPIError

from cargo_bot.config import TELEGRAM_TOKEN, WEBAPP_URL, SUPPORT_TELEGRAM, SUPPORT_PHONE
from cargo_bot.database import get_db_connection, init_db, get_mandatory_channels
from cargo_bot.texts import get_text, get_internal_status, get_display_status, STATUS_MAPPING
from cargo_bot.keyboards import (
    get_keyboard, get_language_keyboard, get_contact_keyboard,
    get_tracking_status_keyboard, get_calc_type_keyboard,
    get_warehouse_keyboard, get_back_keyboard
)

# Enable logging
logging.basicConfig(format='%(asctime)s - %(name)s - %(levelname)s - %(message)s', level=logging.INFO)

# Initialization
bot = Bot(token=TELEGRAM_TOKEN)
dp = Dispatcher()
router = Router()



class UserStates(StatesGroup):
    LANGUAGE = State()
    CHECK_SUBSCRIPTION = State()
    GET_NAME = State()
    GET_PHONE = State()
    MAIN_MENU = State()
    ADD_TRACKING = State()
    CHECK_TRACKING = State()
    CALC_TYPE = State()
    CALC_KG = State()
    CALC_VOLUME_L = State()
    CALC_VOLUME_W = State()
    CALC_VOLUME_H = State()
    CHANGE_LANGUAGE = State()
    SELECT_WAREHOUSE = State()
    FILTER_TRACKING = State()


async def is_user_subscribed(user_id: int) -> Tuple[bool, List[dict]]:
    channels = await get_mandatory_channels()
    if not channels:
        return True, []
    
    unsubscribed = []
    for ch in channels:
        try:
            chat_id = ch['channel_id']
            member = await bot.get_chat_member(chat_id=chat_id, user_id=user_id)
            if member.status in ['member', 'administrator', 'creator', 'restricted']:
                continue
            else:
                unsubscribed.append(ch)
        except Exception as e:
            logging.warning(f"Cannot check subscription for chat {ch['channel_id']}: {e}. Skipping.")
    
    return len(unsubscribed) == 0, unsubscribed

@router.message(CommandStart())
async def start_cmd(message: Message, state: FSMContext):
    user = message.from_user
    data = await state.get_data()
    lang = data.get('lang')
    
    subscribed, unsubscribed = await is_user_subscribed(user.id)
    if not subscribed:
        msg = "Салом! Барои истифода бурдани бот, лутфан ба каналҳои зерин обуна шавед:" if lang != 'ru' else "Привет! Чтобы использовать бот, пожалуйста, подпишитесь на следующие каналы:"
        
        inline_keyboard = []
        for ch in unsubscribed:
            inline_keyboard.append([InlineKeyboardButton(text=ch['name'], url=ch['invite_link'])])
        
        reply_markup = InlineKeyboardMarkup(inline_keyboard=inline_keyboard)
        button_text = "�� Санҷиши обуна" if lang != 'ru' else "🔄 Проверить подписку"
        keyboard = ReplyKeyboardMarkup(keyboard=[[KeyboardButton(text=button_text)]], resize_keyboard=True)
        
        await message.answer(msg, reply_markup=reply_markup)
        await message.answer(
            "Пас аз обуна шудан тугмаи зерро пахш кунед:" if lang != 'ru' else "После подписки нажмите кнопку ниже:",
            reply_markup=keyboard
        )
        await state.set_state(UserStates.CHECK_SUBSCRIPTION)
        return

    conn = await get_db_connection()
    cursor = await conn.cursor()
    await cursor.execute("SELECT language, name, phone FROM users WHERE telegram_id = ?", (user.id,))
    row = await cursor.fetchone()

    if row and row['language'] and row['name'] and row['phone']:
        await state.update_data(lang=row['language'])
        welcome_text = f"С возвращением, {row['name']}!" if row['language'] == 'ru' else f"Хуш омадед, {row['name']}!"
        await message.answer(welcome_text, reply_markup=get_keyboard(row['language']))
        await state.set_state(UserStates.MAIN_MENU)
    else:
        keyboard = ReplyKeyboardMarkup(keyboard=[[KeyboardButton(text='🇹🇯 Тоҷикӣ'), KeyboardButton(text='🇷🇺 Русский')]], resize_keyboard=True, one_time_keyboard=True)
        welcome_message = (
            "Салом! Ин боти расмии VATAN CARGO барои муштариён мебошад.\n"
            "Лутфан забонро интихоб кунед:\n\n"
            "Привет! Это официальный бот VATAN CARGO для клиентов.\n"
            "Пожалуйста, выберите язык:"
        )
        await message.answer(welcome_message, reply_markup=keyboard)
        await state.set_state(UserStates.LANGUAGE)

@router.message(UserStates.CHECK_SUBSCRIPTION, F.text.in_(["🔄 Санҷиши обуна", "🔄 Проверить подписку"]))
async def check_subscription_handler(message: Message, state: FSMContext):
    user = message.from_user
    data = await state.get_data()
    lang = data.get('lang', 'ru')
    
    subscribed, unsubscribed = await is_user_subscribed(user.id)
    if subscribed:
        msg = "Ташаккур барои обуна! Бақайдгириро идома диҳед:" if lang == 'tj' else "Спасибо за подписку! Продолжайте регистрацию:"
        await message.answer(msg)
        await start_cmd(message, state) # retrigger start
    else:
        msg = "Шумо ҳануз ба ҳамаи каналҳо обуна нашудаед. Лутфан обуна шавед:" if lang != 'ru' else "Вы еще не подписались на все каналы. Пожалуйста, подпишитесь:"
        inline_keyboard = []
        for ch in unsubscribed:
            inline_keyboard.append([InlineKeyboardButton(text=ch['name'], url=ch['invite_link'])])
        reply_markup = InlineKeyboardMarkup(inline_keyboard=inline_keyboard)
        await message.answer(msg, reply_markup=reply_markup)

@router.message(UserStates.LANGUAGE)
async def set_language(message: Message, state: FSMContext):
    text = message.text
    lang = 'tj' if 'Тоҷикӣ' in text else 'ru'
    await state.update_data(lang=lang)
    
    user = message.from_user
    conn = await get_db_connection()
    cursor = await conn.cursor()
    
    await cursor.execute("INSERT OR IGNORE INTO users (telegram_id, name, language) VALUES (?, ?, ?)",
                   (user.id, user.full_name, lang))
    await cursor.execute("UPDATE users SET language = ? WHERE telegram_id = ?", (lang, user.id))
    
    # Generate 4-digit user code if it doesn't exist or is in the old long format
    await cursor.execute("SELECT id, user_code FROM users WHERE telegram_id = ?", (user.id,))
    row = await cursor.fetchone()
    if row and (not row['user_code'] or len(row['user_code']) > 7):
        new_code = f"VT-{1000 + row['id']}"
        await cursor.execute("UPDATE users SET user_code = ? WHERE telegram_id = ?", (new_code, user.id))
    
    await conn.commit()

    welcome_msg = "Шумо забони тоҷикиро интихоб кардед. Лутфан номи худро бо ҳуруфи лотинӣ ворид кунед:" if lang == 'tj' else "Вы выбрали русский язык. Пожалуйста, введите ваше имя латинскими буквами:"
    from aiogram.types import ReplyKeyboardRemove
    await message.answer(welcome_msg, reply_markup=ReplyKeyboardRemove())
    await state.set_state(UserStates.GET_NAME)

@router.message(UserStates.GET_NAME)
async def get_name_handler(message: Message, state: FSMContext):
    name = message.text
    data = await state.get_data()
    lang = data.get('lang', 'ru')
    
    if not re.match(r'^[a-zA-Z\s\-]+$', name):
        error_msg = (
            "Лутфан номи худро танҳо бо ҳуруфи лотинӣ (англисӣ) ворид кунед:" 
            if lang == 'tj' else 
            "Пожалуйста, введите ваше имя только латинскими буквами (на английском):"
        )
        await message.answer(error_msg)
        return

    user = message.from_user
    conn = await get_db_connection()
    cursor = await conn.cursor()
    await cursor.execute("UPDATE users SET name = ? WHERE telegram_id = ?", (name, user.id))
    await conn.commit()

    if lang == 'tj':
        msg = "Раҳмат! Акнун рақами телефони худро фиристед ё ворид кунед:"
        button_text = "📞 Фиристодани рақам"
    else:
        msg = "Спасибо! Теперь отправьте или введите ваш номер телефона:"
        button_text = "📞 Отправить номер"

    keyboard = ReplyKeyboardMarkup(keyboard=[[KeyboardButton(text=button_text, request_contact=True)]], resize_keyboard=True, one_time_keyboard=True)
    await message.answer(msg, reply_markup=keyboard)
    await state.set_state(UserStates.GET_PHONE)

@router.message(UserStates.GET_PHONE)
async def get_phone_handler(message: Message, state: FSMContext):
    data = await state.get_data()
    lang = data.get('lang', 'ru')
    user = message.from_user
    
    if message.contact:
        phone = message.contact.phone_number
    else:
        phone = message.text

    conn = await get_db_connection()
    cursor = await conn.cursor()
    await cursor.execute("UPDATE users SET phone = ? WHERE telegram_id = ?", (phone, user.id))
    
    await conn.commit()

    msg = "Бақайдгирӣ бо муваффақият анҷом ёфт!" if lang == 'tj' else "Регистрация успешно завершена!"
    await message.answer(msg, reply_markup=get_keyboard(lang))
    await state.set_state(UserStates.MAIN_MENU)

async def check_sub_middleware(message: Message, state: FSMContext) -> bool:
    subscribed, _ = await is_user_subscribed(message.from_user.id)
    if not subscribed:
        # Prompt them to subscribe again
        await start_cmd(message, state)
        return False
    return True

@router.message(UserStates.MAIN_MENU)
async def main_menu_handler(message: Message, state: FSMContext):
    if not await check_sub_middleware(message, state): return
    
    text = message.text
    data = await state.get_data()
    lang = data.get('lang', 'ru')
    
    if "Трек-кодҳои ман" in text or "Мои трек-коды" in text:
        keyboard = ReplyKeyboardMarkup(keyboard=[
            [KeyboardButton(text=STATUS_MAPPING['pending'][lang])],
            [KeyboardButton(text=STATUS_MAPPING['in_china'][lang])],
            [KeyboardButton(text=STATUS_MAPPING['in_transit'][lang])],
            [KeyboardButton(text=STATUS_MAPPING['arrived'][lang])],
            [KeyboardButton(text=STATUS_MAPPING['delivered'][lang])],
            [KeyboardButton(text="⬅️ Ба ақиб" if lang == 'tj' else "⬅️ Назад")]
        ], resize_keyboard=True)
        msg = "Лутфан ҳолати борро интихоб кунед:" if lang == 'tj' else "Пожалуйста, выберите статус груза:"
        await message.answer(msg, reply_markup=keyboard)
        await state.set_state(UserStates.FILTER_TRACKING)

    elif "Иловаи трек-код" in text or "Добавить трек-код" in text:
        msg = "Лутфан трек-кодро ворид кунед:" if lang == 'tj' else "Пожалуйста, введите трек-код:"
        await message.answer(msg)
        await state.set_state(UserStates.ADD_TRACKING)

    elif "Санҷиши трек-код" in text or "Проверить статус" in text:
        msg = "Лутфан трек-кодро барои санҷиш ворид кунед:" if lang == 'tj' else "Пожалуйста, введите трек-код для проверки:"
        await message.answer(msg)
        await state.set_state(UserStates.CHECK_TRACKING)

    elif "Фармоиш" in text or "Заказать доставку" in text:
        from cargo_bot.database import get_setting
        support_telegram = await get_setting('support_telegram', SUPPORT_TELEGRAM)
        msg = f"Барои фармоиш ба оператор муроҷиат кунед: {support_telegram}" if lang == 'tj' else f"Для заказа свяжитесь с оператором: {support_telegram}"
        await message.answer(msg)

    elif "Ҳисобкунак" in text or "Калькулятор" in text:
        keyboard = ReplyKeyboardMarkup(keyboard=[
            [KeyboardButton(text="⚖️ Кг"), KeyboardButton(text="📦 Куб")],
            [KeyboardButton(text="⬅️ Ба ақиб" if lang == 'tj' else "⬅️ Назад")]
        ], resize_keyboard=True)
        msg = "Навъи ҳисобкунакро интихоб кунед:" if lang == 'tj' else "Выберите тип калькулятора:"
        await message.answer(msg, reply_markup=keyboard)
        await state.set_state(UserStates.CALC_TYPE)

    elif "Суроғаҳо" in text or "Адреса складов" in text:
        btns = [KeyboardButton(text="🇹🇯 Тоҷикистон"), KeyboardButton(text="🇨🇳 Хитой")] if lang == 'tj' else [KeyboardButton(text="🇹🇯 Таджикистан"), KeyboardButton(text="🇨🇳 Китай")]
        keyboard = ReplyKeyboardMarkup(keyboard=[
            btns,
            [KeyboardButton(text="⬅️ Ба ақиб" if lang == 'tj' else "⬅️ Назад")]
        ], resize_keyboard=True)
        msg = "Лутфан кишварро интихоб кунед:" if lang == 'tj' else "Пожалуйста, выберите страну:"
        await message.answer(msg, reply_markup=keyboard)
        await state.set_state(UserStates.SELECT_WAREHOUSE)

    elif "Тамос бо мо" in text or "Поддержка" in text:
        from cargo_bot.database import get_setting
        support_phone = await get_setting('support_phone', SUPPORT_PHONE)
        support_telegram = await get_setting('support_telegram', SUPPORT_TELEGRAM)
        msg = f"📞 Телефон: {support_phone}\n💬 Telegram: {support_telegram}"
        await message.answer(msg)

    elif "Танзимот" in text or "Профиль" in text:
        keyboard = ReplyKeyboardMarkup(keyboard=[[KeyboardButton(text='🇹🇯 Тоҷикӣ'), KeyboardButton(text='🇷🇺 Русский')]], one_time_keyboard=True, resize_keyboard=True)
        msg = "Интихоби забон:\nВыберите язык:"
        await message.answer(msg, reply_markup=keyboard)
        await state.set_state(UserStates.CHANGE_LANGUAGE)

@router.message(UserStates.ADD_TRACKING)
async def add_tracking_handler(message: Message, state: FSMContext):
    if not await check_sub_middleware(message, state): return
    text = message.text
    user_id = message.from_user.id
    data = await state.get_data()
    lang = data.get('lang', 'ru')
    
    codes = re.split(r'[\n\s]+', text.strip())
    codes = [c for c in codes if c]
    
    if not codes:
        msg = "Лутфан камаш як трек-кодро ворид кунед:" if lang == 'tj' else "Пожалуйста, введите хотя бы один трек-код:"
        await message.answer(msg)
        return

    conn = await get_db_connection()
    cursor = await conn.cursor()
    status_responses = []
    
    for code in codes:
        await cursor.execute("SELECT id, user_id, status FROM tracking_codes WHERE tracking_code = ?", (code,))
        row = await cursor.fetchone()
        
        if row:
            if row['user_id'] == 0:
                await cursor.execute("UPDATE tracking_codes SET user_id = ? WHERE id = ?", (user_id, row['id']))
                db_status = row['status']
            elif row['user_id'] == user_id:
                db_status = row['status']
            else:
                status_responses.append(f"❌ {code}: " + ("Аллакай ба қайд гирифта шудааст!" if lang == 'tj' else "Уже зарегистрирован!"))
                continue
        else:
            await cursor.execute("INSERT INTO tracking_codes (user_id, tracking_code, status) VALUES (?, ?, ?)", (user_id, code, "pending"))
            db_status = "pending"
            
        display_status = get_display_status(db_status, lang)
        status_responses.append(f"🔸 {code} - {display_status}")
        
    await conn.commit()
    
    header = "📦 Натиҷаи иловакунии трек-кодҳо:\n\n" if lang == 'tj' else "📦 Результат добавления трек-кодов:\n\n"
    msg = header + "\n".join(status_responses)
    await message.answer(msg, reply_markup=get_keyboard(lang))
    await state.set_state(UserStates.MAIN_MENU)

@router.message(UserStates.FILTER_TRACKING)
async def filter_tracking_handler(message: Message, state: FSMContext):
    if not await check_sub_middleware(message, state): return
    text = message.text
    data = await state.get_data()
    lang = data.get('lang', 'ru')
    user_id = message.from_user.id

    if "Ба ақиб" in text or "Назад" in text:
        await message.answer("Менюи асосӣ" if lang == 'tj' else "Главное меню", reply_markup=get_keyboard(lang))
        await state.set_state(UserStates.MAIN_MENU)
        return

    search_status = None
    for internal_key, translations in STATUS_MAPPING.items():
        if text in translations.values():
            search_status = internal_key
            break

    if search_status:
        conn = await get_db_connection()
        cursor = await conn.cursor()
        await cursor.execute("SELECT tracking_code, status FROM tracking_codes WHERE user_id = ?", (user_id,))
        codes = await cursor.fetchall()

        filtered_codes = [r['tracking_code'] for r in codes if get_internal_status(r['status']) == search_status]

        if not filtered_codes:
            msg = f"Ягон трек-код бо ин ҳолат ёфт нашуд." if lang == 'tj' else f"Трек-кодов с таким статусом не найдено."
        else:
            display_name = STATUS_MAPPING[search_status].get(lang, STATUS_MAPPING[search_status]['ru'])
            msg = f"📦 Трек-кодҳо бо ҳолати '{display_name}':\n\n" if lang == 'tj' else f"📦 Трек-коды со статусом '{display_name}':\n\n"
            for c in filtered_codes:
                msg += f"🔸 {c}\n"
        await message.answer(msg)
    else:
        msg = "Лутфан аз тугмаҳои поён интихоб кунед:" if lang == 'tj' else "Пожалуйста, выберите из кнопок ниже:"
        await message.answer(msg)

@router.message(UserStates.CHECK_TRACKING)
async def check_tracking_handler(message: Message, state: FSMContext):
    if not await check_sub_middleware(message, state): return
    code = message.text
    data = await state.get_data()
    lang = data.get('lang', 'ru')
    
    conn = await get_db_connection()
    cursor = await conn.cursor()
    await cursor.execute("SELECT status FROM tracking_codes WHERE tracking_code = ?", (code,))
    row = await cursor.fetchone()
    
    if row:
        display_status = get_display_status(row['status'], lang)
        msg = f"Ҳолати бор: {display_status}" if lang == 'tj' else f"Статус груза: {display_status}"
    else:
        msg = "Трек-код ёфт нашуд." if lang == 'tj' else "Трек-код не найден."
    
    await message.answer(msg, reply_markup=get_keyboard(lang))
    await state.set_state(UserStates.MAIN_MENU)

@router.message(UserStates.CALC_TYPE)
async def calculator_type_handler(message: Message, state: FSMContext):
    if not await check_sub_middleware(message, state): return
    text = message.text
    data = await state.get_data()
    lang = data.get('lang', 'ru')
    btn_back = KeyboardButton(text="⬅️ Ба ақиб" if lang == 'tj' else "⬅️ Назад")

    if "Кг" in text:
        msg = "Лутфан вазни борро ворид кунед (бо кг):" if lang == 'tj' else "Пожалуйста, введите вес груза (в кг):"
        await message.answer(msg, reply_markup=ReplyKeyboardMarkup(keyboard=[[btn_back]], resize_keyboard=True))
        await state.set_state(UserStates.CALC_KG)
    elif "Куб" in text:
        msg = "Лутфан дарозии борро ворид кунед (бо см):" if lang == 'tj' else "Пожалуйста, введите длину груза (в см):"
        await message.answer(msg, reply_markup=ReplyKeyboardMarkup(keyboard=[[btn_back]], resize_keyboard=True))
        await state.set_state(UserStates.CALC_VOLUME_L)
    elif "Ба ақиб" in text or "Назад" in text:
        await message.answer("Менюи асосӣ" if lang == 'tj' else "Главное меню", reply_markup=get_keyboard(lang))
        await state.set_state(UserStates.MAIN_MENU)
    else:
        await message.answer("?" if lang == 'tj' else "?")

@router.message(UserStates.CALC_KG)
async def calc_kg_handler(message: Message, state: FSMContext):
    if not await check_sub_middleware(message, state): return
    text = message.text
    data = await state.get_data()
    lang = data.get('lang', 'ru')
    from cargo_bot.database import get_setting, get_price_for_weight, get_weight_tiers

    if "Ба ақиб" in text or "Назад" in text:
        keyboard = ReplyKeyboardMarkup(keyboard=[[KeyboardButton(text="⚖️ Кг"), KeyboardButton(text="📦 Куб")], [KeyboardButton(text="⬅️ Ба ақиб" if lang == 'tj' else "⬅️ Назад")]], resize_keyboard=True)
        msg = "Навъи ҳисобкунакро интихоб кунед:" if lang == 'tj' else "Выберите тип калькулятора:"
        await message.answer(msg, reply_markup=keyboard)
        await state.set_state(UserStates.CALC_TYPE)
        return

    try:
        weight = float(text.replace(',', '.'))
        if weight <= 0:
            raise ValueError("Weight must be positive")

        # Try tiered pricing first
        price_per_kg, tier = await get_price_for_weight(weight)
        if price_per_kg is None:
            price_per_kg = float(await get_setting('price_per_kg', 25))
            tier_info = f"{price_per_kg} $ /кг"
        else:
            tier_info = f"{price_per_kg} $ /кг  ({tier['kg_from']}-{tier['kg_to']} кг)"

        total = weight * price_per_kg

        # Build tiers legend to show at bottom
        tiers = await get_weight_tiers()
        tiers_text = ""
        if tiers:
            tiers_lines = [f"  {t['kg_from']}-{t['kg_to']} кг → {t['price_per_kg']} $/кг" for t in tiers]
            header = "\n\n📋 _Нархҳои кило:_\n" if lang == 'tj' else "\n\n📋 _Тарифная сетка:_\n"
            tiers_text = header + "\n".join(tiers_lines)

        if lang == 'tj':
            msg = (f"⚖️ **Ҳисоб аз рӯи вазн:**\n\n"
                   f"Вазн: {weight} кг\n"
                   f"Нарх: {tier_info}\n\n"
                   f"**Ҷамъ: {total:.2f} $**"
                   f"{tiers_text}\n\n"
                   f"💡 _Нарх бо доллар фақат барои нишон додан аст. Пардохт танҳо бо сомонӣ бо курси ҳамонрӯза супорида мешавад._")
        else:
            msg = (f"⚖️ **Расчет по весу:**\n\n"
                   f"Вес: {weight} кг\n"
                   f"Цена: {tier_info}\n\n"
                   f"**Итого: {total:.2f} $**"
                   f"{tiers_text}\n\n"
                   f"💡 _Цена в долларах — только для информации. Оплата производится только в сомони по курсу дня._")

        await message.answer(msg, reply_markup=get_keyboard(lang), parse_mode='Markdown')
        await state.set_state(UserStates.MAIN_MENU)
    except ValueError:
        msg = "Лутфан рақамро дуруст ворид кунед:" if lang == 'tj' else "Пожалуйста, введите число правильно:"
        await message.answer(msg)

@router.message(UserStates.CALC_VOLUME_L)
async def calc_v_length_handler(message: Message, state: FSMContext):
    if not await check_sub_middleware(message, state): return
    text = message.text
    data = await state.get_data()
    lang = data.get('lang', 'ru')

    if "Ба ақиб" in text or "Назад" in text:
        keyboard = ReplyKeyboardMarkup(keyboard=[[KeyboardButton(text="⚖️ Кг"), KeyboardButton(text="📦 Куб")], [KeyboardButton(text="⬅️ Ба ақиб" if lang == 'tj' else "⬅️ Назад")]], resize_keyboard=True)
        msg = "Навъи ҳисобкунакро интихоб кунед:" if lang == 'tj' else "Выберите тип калькулятора:"
        await message.answer(msg, reply_markup=keyboard)
        await state.set_state(UserStates.CALC_TYPE)
        return

    try:
        val = float(text.replace(',', '.'))
        await state.update_data(temp_l=val)
        msg = "Лутфан паҳнои (ширина) борро ворид кунед (бо см):" if lang == 'tj' else "Пожалуйста, введите ширину груза (в см):"
        await message.answer(msg)
        await state.set_state(UserStates.CALC_VOLUME_W)
    except ValueError:
        await message.answer("Лутфан рақамро ворид кунед:" if lang == 'tj' else "Пожалуйста, введите число:")

@router.message(UserStates.CALC_VOLUME_W)
async def calc_v_width_handler(message: Message, state: FSMContext):
    if not await check_sub_middleware(message, state): return
    text = message.text
    data = await state.get_data()
    lang = data.get('lang', 'ru')
    btn_back = KeyboardButton(text="⬅️ Ба ақиб" if lang == 'tj' else "⬅️ Назад")

    if "Ба ақиб" in text or "Назад" in text:
        msg = "Лутфан дарозии борро ворид кунед (бо см):" if lang == 'tj' else "Пожалуйста, введите длину груза (в см):"
        await message.answer(msg, reply_markup=ReplyKeyboardMarkup(keyboard=[[btn_back]], resize_keyboard=True))
        await state.set_state(UserStates.CALC_VOLUME_L)
        return

    try:
        val = float(text.replace(',', '.'))
        await state.update_data(temp_w=val)
        msg = "Лутфан баландии (высота) борро ворид кунед (бо см):" if lang == 'tj' else "Пожалуйста, введите высоту груза (в см):"
        await message.answer(msg)
        await state.set_state(UserStates.CALC_VOLUME_H)
    except ValueError:
        await message.answer("Лутфан рақамро ворид кунед:" if lang == 'tj' else "Пожалуйста, введите число:")

@router.message(UserStates.CALC_VOLUME_H)
async def calc_v_height_handler(message: Message, state: FSMContext):
    if not await check_sub_middleware(message, state): return
    text = message.text
    data = await state.get_data()
    lang = data.get('lang', 'ru')
    btn_back = KeyboardButton(text="⬅️ Ба ақиб" if lang == 'tj' else "⬅️ Назад")
    
    from cargo_bot.database import get_setting
    PRICE_PER_CUBE = float(await get_setting('price_per_cube', 2500))

    if "Ба ақиб" in text or "Назад" in text:
        msg = "Лутфан паҳнои (ширина) борро ворид кунед (бо см):" if lang == 'tj' else "Пожалуйста, введите ширину груза (в см):"
        await message.answer(msg, reply_markup=ReplyKeyboardMarkup(keyboard=[[btn_back]], resize_keyboard=True))
        await state.set_state(UserStates.CALC_VOLUME_W)
        return

    try:
        h = float(text.replace(',', '.'))
        l = data.get('temp_l', 0)
        w = data.get('temp_w', 0)
        
        volume = (l * w * h) / 1_000_000  # Convert cm³ to m³
        total = volume * PRICE_PER_CUBE
        
        if lang == 'tj':
            msg = (f"📦 **Ҳисоб аз рӯи ҳаҷм (Куб):**\n\n"
                   f"Андозаҳо: {l}x{w}x{h} см\n"
                   f"Ҳаҷм: {volume:.4f} м\u00b3\n"
                   f"Нарх: {PRICE_PER_CUBE} $ /м\u00b3\n\n"
                   f"**Ҷамъ: {total:.2f} $**\n\n"
                   f"💡 _Нарх бо доллар фақат барои нишон додан аст. Пардохт танҳо бо сомонӣ бо курси ҳамонрӯза супорида мешавад._")
        else:
            msg = (f"📦 **Расчет по объему (Куб):**\n\n"
                   f"Размеры: {l}x{w}x{h} см\n"
                   f"Объем: {volume:.4f} м\u00b3\n"
                   f"Цена: {PRICE_PER_CUBE} $ /м\u00b3\n\n"
                   f"**Итого: {total:.2f} $**\n\n"
                   f"💡 _Цена в долларах — только для информации. Оплата производится только в сомони по курсу дня._")
        
        await message.answer(msg, reply_markup=get_keyboard(lang), parse_mode='Markdown')
        await state.set_state(UserStates.MAIN_MENU)
    except ValueError:
        await message.answer("Лутфан рақамро ворид кунед:" if lang == 'tj' else "Пожалуйста, введите число:")

@router.message(UserStates.CHANGE_LANGUAGE)
async def change_language_handler(message: Message, state: FSMContext):
    if not await check_sub_middleware(message, state): return
    text = message.text
    lang = 'tj' if 'Тоҷикӣ' in text else 'ru'
    await state.update_data(lang=lang)
    
    user = message.from_user
    conn = await get_db_connection()
    cursor = await conn.cursor()
    await cursor.execute("UPDATE users SET language = ? WHERE telegram_id = ?", (lang, user.id))
    await conn.commit()

    msg = "Забон иваз шуд!" if lang == 'tj' else "Язык изменен!"
    await message.answer(msg, reply_markup=get_keyboard(lang))
    await state.set_state(UserStates.MAIN_MENU)

@router.message(UserStates.SELECT_WAREHOUSE)
async def select_warehouse_handler(message: Message, state: FSMContext):
    if not await check_sub_middleware(message, state): return
    text = message.text
    data = await state.get_data()
    lang = data.get('lang', 'ru')
    user = message.from_user

    user_code = f"VT-{user.id}"

    country_filter = None
    if "Тоҷикистон" in text or "Таджикистан" in text:
        country_filter = "Таджикистан"
    elif "Хитой" in text or "Китай" in text:
        country_filter = "Китай"
    elif "Ба ақиб" in text or "Назад" in text:
        await message.answer("Менюи асосӣ" if lang == 'tj' else "Главное меню", reply_markup=get_keyboard(lang))
        await state.set_state(UserStates.MAIN_MENU)
        return

    from cargo_bot.database import get_addresses
    addresses = await get_addresses(country_filter) if country_filter else []

    if not addresses:
        msg = "Ҳоло суроғаҳо илова нашудаанд." if lang == 'tj' else "Адреса пока не добавлены."
        await message.answer(msg)
    else:
        # Fetch user phone and user_code from DB
        conn = await get_db_connection()
        async with conn.execute("SELECT phone, user_code FROM users WHERE telegram_id = ?", (user.id,)) as cursor:
            user_row = await cursor.fetchone()
        user_phone = user_row['phone'] if user_row and user_row['phone'] else ""
        db_user_code = user_row['user_code'] if user_row and user_row['user_code'] else user_code

        for addr in addresses:
            city = addr['city']
            if addr['country'] == "Китай":
                # Ensure we have a 4-digit code (extract digits from VT-XXXX)
                id_num = "".join([c for c in db_user_code if c.isdigit()])
                if len(id_num) > 4: # Fallback if migration missed something, though 1000+id is usually 4 digits
                    id_num = id_num[-4:]
                
                formatted_address = (
                    f"收货人: VT{id_num}\n"
                    f"手机号: 19730315384\n"
                    f"浙江省金华市义乌市福田街道荷塘区洪界三区3栋5单元一楼仓库2号门-VT{id_num}-{user_phone}"
                )
            else:
                formatted_address = addr['full_address']

            msg = f"📍 **{city}**:\n\n`{formatted_address}`"
            await message.answer(msg, parse_mode='Markdown')
    
    await message.answer("Боз чиро донистан мехоҳед?" if lang == 'tj' else "Что еще вы хотите узнать?", reply_markup=get_keyboard(lang))
    await state.set_state(UserStates.MAIN_MENU)

async def main():
    await init_db()
    dp.include_router(router)
    # Start polling
    await dp.start_polling(bot)

if __name__ == '__main__':
    try:
        asyncio.run(main())
    except KeyboardInterrupt:
        pass
    except Exception as e:
        logging.error(f"Error: {e}")
