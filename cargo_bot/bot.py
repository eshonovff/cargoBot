import logging
import re
import time
from functools import wraps
from telegram import Update, ReplyKeyboardMarkup, KeyboardButton, WebAppInfo, InlineKeyboardMarkup, InlineKeyboardButton
from telegram.ext import ApplicationBuilder, CommandHandler, MessageHandler, filters, ContextTypes, ConversationHandler

from typing import Dict
USER_LAST_REQUEST: Dict[int, float] = {}

def rate_limit(func):
    @wraps(func)
    async def wrapper(update: Update, context: ContextTypes.DEFAULT_TYPE, *args, **kwargs):
        if not update.effective_user:
            return await func(update, context, *args, **kwargs)
        user_id = update.effective_user.id
        now = time.time()
        last_time = USER_LAST_REQUEST.get(user_id, 0)
        if now - last_time < 1.0:
            logging.getLogger('rate_limiter').warning(f"Rate limited user {user_id}")
            return
        USER_LAST_REQUEST[user_id] = now
        return await func(update, context, *args, **kwargs)
    return wrapper

async def is_user_subscribed(user_id, context: ContextTypes.DEFAULT_TYPE):
    channels = get_mandatory_channels()
    if not channels:
        return True, []
    
    unsubscribed = []
    for ch in channels:
        try:
            chat_id = ch['channel_id']
            # logging.info(f"Checking subscription for user {user_id} in chat {chat_id}")
            member = await context.bot.get_chat_member(chat_id=chat_id, user_id=user_id)
            
            # Statuses that mean the user IS in the chat
            if member.status in ['member', 'administrator', 'creator', 'restricted']:
                continue
            else:
                logging.info(f"User {user_id} NOT subscribed to {chat_id}. Status: {member.status}")
                unsubscribed.append(ch)
        except Exception as e:
            # If bot is not admin or can't check - DON'T block the user, just skip this channel
            logging.warning(f"Cannot check subscription for chat {ch['channel_id']}: {e}. Skipping.")
    
    return len(unsubscribed) == 0, unsubscribed

def subscription_check(func):
    @wraps(func)
    async def wrapper(update: Update, context: ContextTypes.DEFAULT_TYPE, *args, **kwargs):
        if not update.effective_user:
            return await func(update, context, *args, **kwargs)
        
        user_id = update.effective_user.id
        
        # Don't check for these to avoid recursion and permit startup
        if func.__name__ in ['check_subscription_handler', 'start']:
            return await func(update, context, *args, **kwargs)

        subscribed, unsubscribed = await is_user_subscribed(user_id, context)
        if not subscribed:
            # We don't import here, we use the function defined above or in global scope
            return await check_subscription_handler(update, context)
            
        return await func(update, context, *args, **kwargs)
    return wrapper

from .config import TELEGRAM_TOKEN, WEBAPP_URL, SUPPORT_TELEGRAM, SUPPORT_PHONE
from .database import get_db_connection, init_db, get_mandatory_channels

# Enable logging
logging.basicConfig(format='%(asctime)s - %(name)s - %(levelname)s - %(message)s', level=logging.INFO)

# Selection states
# Selection states
LANGUAGE, MAIN_MENU, ADD_TRACKING, CHECK_TRACKING, CALCULATOR, GET_NAME, GET_PHONE, CHANGE_LANGUAGE, SELECT_WAREHOUSE, \
    CALC_TYPE, CALC_KG, CALC_VOLUME_L, CALC_VOLUME_W, CALC_VOLUME_H, FILTER_TRACKING, CHECK_SUBSCRIPTION = range(16)

STATUS_MAPPING = {
    'pending': {'tj': '🕒 БОР ДАР СКЛАД ҚАБУЛ НАШУДААСТ', 'ru': '🕒 ОЖИДАЕТСЯ НА СКЛАДЕ'},
    'in_china': {'tj': '🇨🇳 БОР ДАР СКЛАДИ ХИТОЙ', 'ru': '🇨🇳 ГРУЗ НА СКЛАДЕ В КИТАЕ'},
    'in_transit': {'tj': '🚚 ДАР РОҲИ ХИТОЙ ТОҶИКИСТОН', 'ru': '🚚 В ПУТИ КИТАЙ - ТАДЖИКИСТАН'},
    'arrived': {'tj': '🏢 БОРАТОНРО ОМАДА ГИРЕД', 'ru': '🏢 ЗАБЕРИТЕ ВАШ ГРУЗ'},
    'delivered': {'tj': '✅ БОР СУПОРИДА ШУД', 'ru': '✅ ГРУЗ ВЫДАН'}
}

def get_internal_status(db_status):
    if db_status in ('Ожидается', 'БОР ДАР СКЛАД ҚАБУЛ НАШУДААСТ', 'pending'): return 'pending'
    if db_status in ('Received in China', 'in_china'): return 'in_china'
    if db_status in ('ДАР РОҲИ ХИТОЙ ТОҶИКИСТОН', 'in_transit'): return 'in_transit'
    if db_status in ('БОРАТОНРО ОМАДА ГИРЕД', 'arrived'): return 'arrived'
    if db_status in ('БОР СУПОРИДА ШУД', 'delivered'): return 'delivered'
    return db_status

def get_display_status(db_status, lang):
    internal = get_internal_status(db_status)
    if internal in STATUS_MAPPING:
        return STATUS_MAPPING[internal].get(lang, STATUS_MAPPING[internal]['ru'])
    return db_status

def get_keyboard(lang):
    if lang == 'tj':
        return ReplyKeyboardMarkup([
            [KeyboardButton("📦 Трек-кодҳои ман"), KeyboardButton("➕ Иловаи трек-код")],
            [KeyboardButton("🔍 Санҷиши трек-код"), KeyboardButton("🚚 Фармоиш")],
            [KeyboardButton("🧮 Ҳисобкунак"), KeyboardButton("📍 Суроғаҳо")],
            [KeyboardButton("💬 Тамос бо мо"), KeyboardButton("⚙️ Танзимот")]
        ], resize_keyboard=True)
    else:  # Default to 'ru'
        return ReplyKeyboardMarkup([
            [KeyboardButton("📦 Мои трек-коды"), KeyboardButton("➕ Добавить трек-код")],
            [KeyboardButton("🔍 Проверить статус"), KeyboardButton("🚚 Заказать доставку")],
            [KeyboardButton("🧮 Калькулятор"), KeyboardButton("📍 Адреса складов")],
            [KeyboardButton("💬 Поддержка"), KeyboardButton("⚙️ Профиль")]
        ], resize_keyboard=True)

@rate_limit
async def start(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user = update.effective_user
    
    # Check mandatory subscription
    subscribed, unsubscribed = await is_user_subscribed(user.id, context)
    if not subscribed:
        msg = "Салом! Барои истифода бурдани бот, лутфан ба каналҳои зерин обуна шавед:" if not context.user_data.get('lang') or context.user_data['lang'] == 'tj' else "Привет! Чтобы использовать бот, пожалуйста, подпишитесь на следующие каналы:"
        
        inline_keyboard = []
        for ch in unsubscribed:
            inline_keyboard.append([InlineKeyboardButton(text=ch['name'], url=ch['invite_link'])])
        
        reply_markup = InlineKeyboardMarkup(inline_keyboard)
        
        button_text = "🔄 Санҷиши обуна" if not context.user_data.get('lang') or context.user_data['lang'] == 'tj' else "🔄 Проверить подписку"
        keyboard = [[KeyboardButton(button_text)]]
        
        await update.message.reply_text(msg, reply_markup=reply_markup)
        await update.message.reply_text(
            "Пас аз обуна шудан тугмаи зерро пахш кунед:" if not context.user_data.get('lang') or context.user_data['lang'] == 'tj' else "После подписки нажмите кнопку ниже:",
            reply_markup=ReplyKeyboardMarkup(keyboard, resize_keyboard=True)
        )
        return CHECK_SUBSCRIPTION

    conn = get_db_connection()
    cursor = conn.cursor()
    cursor.execute("SELECT language, name, phone FROM users WHERE telegram_id = ?", (user.id,))
    row = cursor.fetchone()
    conn.close()

    if row and row['language'] and row['name'] and row['phone']:
        context.user_data['lang'] = row['language']
        welcome_text = (
            f"С возвращением, {row['name']}!" if row['language'] == 'ru' else f"Хуш омадед, {row['name']}!"
        )
        await update.message.reply_text(welcome_text, reply_markup=get_keyboard(row['language']))
        return MAIN_MENU
    else:
        keyboard = [['🇹🇯 Тоҷикӣ', '🇷🇺 Русский']]
        welcome_message = (
            "Салом! Ин боти расмии VATAN CARGO барои муштариён мебошад.\n"
            "Лутфан забонро интихоб кунед:\n\n"
            "Привет! Это официальный бот VATAN CARGO для клиентов.\n"
            "Пожалуйста, выберите язык:"
        )
        await update.message.reply_text(
            welcome_message,
            reply_markup=ReplyKeyboardMarkup(keyboard, one_time_keyboard=True, resize_keyboard=True)
        )
        return LANGUAGE

@rate_limit
@subscription_check
async def set_language(update: Update, context: ContextTypes.DEFAULT_TYPE):
    text = update.message.text
    lang = 'tj' if 'Тоҷикӣ' in text else 'ru'
    context.user_data['lang'] = lang
    
    user = update.effective_user
    conn = get_db_connection()
    cursor = conn.cursor()
    
    user_code = f"VT-{user.id}"
    cursor.execute("INSERT OR IGNORE INTO users (telegram_id, name, language, user_code) VALUES (?, ?, ?, ?)",
                   (user.id, user.full_name, lang, user_code))
    cursor.execute("UPDATE users SET language = ? WHERE telegram_id = ?", (lang, user.id))
    
    conn.commit()
    conn.close()

    welcome_msg = "Шумо забони тоҷикиро интихоб кардед. Лутфан номи худро бо ҳуруфи лотинӣ ворид кунед:" if lang == 'tj' else "Вы выбрали русский язык. Пожалуйста, введите ваше имя латинскими буквами:"
    await update.message.reply_text(welcome_msg, reply_markup=ReplyKeyboardMarkup([], resize_keyboard=True))
    return GET_NAME

@rate_limit
@subscription_check
async def get_name_handler(update: Update, context: ContextTypes.DEFAULT_TYPE):
    name = update.message.text
    lang = context.user_data.get('lang', 'ru')
    
    # Check for Latin characters only
    if not re.match(r'^[a-zA-Z\s\-]+$', name):
        error_msg = (
            "Лутфан номи худро танҳо бо ҳуруфи лотинӣ (англисӣ) ворид кунед:" 
            if lang == 'tj' else 
            "Пожалуйста, введите ваше имя только латинскими буквами (на английском):"
        )
        await update.message.reply_text(error_msg)
        return GET_NAME

    user = update.effective_user
    conn = get_db_connection()
    cursor = conn.cursor()
    cursor.execute("UPDATE users SET name = ? WHERE telegram_id = ?", (name, user.id))
    conn.commit()
    conn.close()

    if lang == 'tj':
        msg = "Раҳмат! Акнун рақами телефони худро фиристед ё ворид кунед:"
        button_text = "📞 Фиристодани рақам"
    else:
        msg = "Спасибо! Теперь отправьте или введите ваш номер телефона:"
        button_text = "📞 Отправить номер"

    keyboard = [[KeyboardButton(button_text, request_contact=True)]]
    await update.message.reply_text(msg, reply_markup=ReplyKeyboardMarkup(keyboard, resize_keyboard=True, one_time_keyboard=True))
    return GET_PHONE

@rate_limit
@subscription_check
async def get_phone_handler(update: Update, context: ContextTypes.DEFAULT_TYPE):
    lang = context.user_data.get('lang', 'ru')
    user = update.effective_user
    
    if update.message.contact:
        phone = update.message.contact.phone_number
    else:
        phone = update.message.text

    conn = get_db_connection()
    cursor = conn.cursor()
    cursor.execute("UPDATE users SET phone = ? WHERE telegram_id = ?", (phone, user.id))
    
    # Generate unique user code if not exists
    cursor.execute("SELECT id, user_code FROM users WHERE telegram_id = ?", (user.id,))
    row = cursor.fetchone()
    if row and not row['user_code']:
        user_code = f"VT-{1000 + row['id']}"
        cursor.execute("UPDATE users SET user_code = ? WHERE telegram_id = ?", (user_code, user.id))
    
    conn.commit()
    conn.close()

    msg = "Бақайдгирӣ бо муваффақият анҷом ёфт!" if lang == 'tj' else "Регистрация успешно завершена!"
    await update.message.reply_text(msg, reply_markup=get_keyboard(lang))
    return MAIN_MENU

@rate_limit
async def check_subscription_handler(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user = update.effective_user
    subscribed, unsubscribed = await is_user_subscribed(user.id, context)
    
    if subscribed:
        lang = context.user_data.get('lang', 'ru')
        msg = "Ташаккур барои обуна! Бақайдгириро идома диҳед:" if lang == 'tj' else "Спасибо за подписку! Продолжайте регистрацию:"
        await update.message.reply_text(msg)
        return await start(update, context)
    else:
        msg = "Шумо ҳануз ба ҳамаи каналҳо обуна нашудаед. Лутфан обуна шавед:" if not context.user_data.get('lang') or context.user_data['lang'] == 'tj' else "Вы еще не подписались на все каналы. Пожалуйста, подпишитесь:"
        
        inline_keyboard = []
        for ch in unsubscribed:
            inline_keyboard.append([InlineKeyboardButton(text=ch['name'], url=ch['invite_link'])])
        
        reply_markup = InlineKeyboardMarkup(inline_keyboard)
        
        button_text = "🔄 Санҷиши обуна" if not context.user_data.get('lang') or context.user_data['lang'] == 'tj' else "🔄 Проверить подписку"
        keyboard = [[KeyboardButton(button_text)]]
        
        await update.message.reply_text(msg, reply_markup=reply_markup)
        await update.message.reply_text(
            "Лутфан ба ҳамаи каналҳо обуна шавед ва тугмаро пахш кунед:" if not context.user_data.get('lang') or context.user_data['lang'] == 'tj' else "Пожалуйста, подпишитесь на все каналы и нажмите кнопку:",
            reply_markup=ReplyKeyboardMarkup(keyboard, resize_keyboard=True)
        )
        return CHECK_SUBSCRIPTION

@rate_limit
@subscription_check
async def main_menu_handler(update: Update, context: ContextTypes.DEFAULT_TYPE):
    text = update.message.text
    lang = context.user_data.get('lang', 'ru')
    
    if "Трек-кодҳои ман" in text or "Мои трек-коды" in text:
        keyboard = [
            [STATUS_MAPPING['pending'][lang]],
            [STATUS_MAPPING['in_china'][lang]],
            [STATUS_MAPPING['in_transit'][lang]],
            [STATUS_MAPPING['arrived'][lang]],
            [STATUS_MAPPING['delivered'][lang]],
            ["⬅️ Ба ақиб" if lang == 'tj' else "⬅️ Назад"]
        ]
        msg = "Лутфан ҳолати борро интихоб кунед:" if lang == 'tj' else "Пожалуйста, выберите статус груза:"
        await update.message.reply_text(msg, reply_markup=ReplyKeyboardMarkup(keyboard, resize_keyboard=True))
        return FILTER_TRACKING

    elif "Иловаи трек-код" in text or "Добавить трек-код" in text:
        msg = "Лутфан трек-кодро ворид кунед:" if lang == 'tj' else "Пожалуйста, введите трек-код:"
        await update.message.reply_text(msg)
        return ADD_TRACKING

    elif "Санҷиши трек-код" in text or "Проверить статус" in text:
        msg = "Лутфан трек-кодро барои санҷиш ворид кунед:" if lang == 'tj' else "Пожалуйста, введите трек-код для проверки:"
        await update.message.reply_text(msg)
        return CHECK_TRACKING

    elif "Фармоиш" in text or "Заказать доставку" in text:
        msg = f"Барои фармоиш ба оператор муроҷиат кунед: {SUPPORT_TELEGRAM}" if lang == 'tj' else f"Для заказа свяжитесь с оператором: {SUPPORT_TELEGRAM}"
        await update.message.reply_text(msg)

    elif "Ҳисобкунак" in text or "Калькулятор" in text:
        keyboard = [
            ["⚖️ Кг", "📦 Куб"],
            ["⬅️ Ба ақиб" if lang == 'tj' else "⬅️ Назад"]
        ]
        msg = "Навъи ҳисобкунакро интихоб кунед:" if lang == 'tj' else "Выберите тип калькулятора:"
        await update.message.reply_text(msg, reply_markup=ReplyKeyboardMarkup(keyboard, resize_keyboard=True))
        return CALC_TYPE

    elif "Суроғаҳо" in text or "Адреса складов" in text:
        keyboard = [
            ["🇹🇯 Тоҷикистон", "🇨🇳 Хитой"] if lang == 'tj' else ["🇹🇯 Таджикистан", "🇨🇳 Китай"],
            ["⬅️ Ба ақиб" if lang == 'tj' else "⬅️ Назад"]
        ]
        msg = "Лутфан кишварро интихоб кунед:" if lang == 'tj' else "Пожалуйста, выберите страну:"
        await update.message.reply_text(msg, reply_markup=ReplyKeyboardMarkup(keyboard, resize_keyboard=True))
        return SELECT_WAREHOUSE

    elif "Тамос бо мо" in text or "Поддержка" in text:
        msg = f"📞 Телефон: {SUPPORT_PHONE}\n💬 Telegram: {SUPPORT_TELEGRAM}"
        await update.message.reply_text(msg)

    elif "Танзимот" in text or "Профиль" in text:
        keyboard = [['🇹🇯 Тоҷикӣ', '🇷🇺 Русский']]
        msg = "Интихоби забон:\nВыберите язык:"
        await update.message.reply_text(msg, reply_markup=ReplyKeyboardMarkup(keyboard, one_time_keyboard=True, resize_keyboard=True))
        return CHANGE_LANGUAGE

    return MAIN_MENU

@rate_limit
@subscription_check
async def add_tracking_handler(update: Update, context: ContextTypes.DEFAULT_TYPE):
    text = update.message.text
    user_id = update.effective_user.id
    lang = context.user_data.get('lang', 'ru')
    
    # Split text by newlines or spaces to get multiple codes
    codes = re.split(r'[\n\s]+', text.strip())
    codes = [c for c in codes if c] # Remove empty strings
    
    if not codes:
        msg = "Лутфан камаш як трек-кодро ворид кунед:" if lang == 'tj' else "Пожалуйста, введите хотя бы один трек-код:"
        await update.message.reply_text(msg)
        return ADD_TRACKING

    conn = get_db_connection()
    cursor = conn.cursor()
    
    status_responses = []
    
    for code in codes:
        cursor.execute("SELECT id, user_id, status FROM tracking_codes WHERE tracking_code = ?", (code,))
        row = cursor.fetchone()
        
        if row:
            if row['user_id'] == 0:
                # Admin added this code earlier unlinked. Now link to this user.
                cursor.execute("UPDATE tracking_codes SET user_id = ? WHERE id = ?", (user_id, row['id']))
                db_status = row['status']
            elif row['user_id'] == user_id:
                # Already added by this user
                db_status = row['status']
            else:
                # Belong to someone else
                status_responses.append(f"❌ {code}: " + ("Аллакай ба қайд гирифта шудааст!" if lang == 'tj' else "Уже зарегистрирован!"))
                continue
        else:
            # Completely new code, insert as pending
            cursor.execute(
                "INSERT INTO tracking_codes (user_id, tracking_code, status) VALUES (?, ?, ?)", 
                (user_id, code, "pending")
            )
            db_status = "pending"
            
        display_status = get_display_status(db_status, lang)
        status_responses.append(f"🔸 {code} - {display_status}")
        
    conn.commit()
    conn.close()
    
    header = "📦 Натиҷаи иловакунии трек-кодҳо:\n\n" if lang == 'tj' else "📦 Результат добавления трек-кодов:\n\n"
    msg = header + "\n".join(status_responses)
        
    await update.message.reply_text(msg, reply_markup=get_keyboard(lang))
    return MAIN_MENU

@rate_limit
@subscription_check
async def filter_tracking_handler(update: Update, context: ContextTypes.DEFAULT_TYPE):
    text = update.message.text
    lang = context.user_data.get('lang', 'ru')
    user_id = update.effective_user.id

    if "Ба ақиб" in text or "Назад" in text:
        await update.message.reply_text("Менюи асосӣ" if lang == 'tj' else "Главное меню", reply_markup=get_keyboard(lang))
        return MAIN_MENU

    search_status = None
    for internal_key, translations in STATUS_MAPPING.items():
        if text in translations.values():
            search_status = internal_key
            break

    if search_status:
        conn = get_db_connection()
        cursor = conn.cursor()
        cursor.execute("SELECT tracking_code, status FROM tracking_codes WHERE user_id = ?", (user_id,))
        codes = cursor.fetchall()
        conn.close()

        filtered_codes = [r['tracking_code'] for r in codes if get_internal_status(r['status']) == search_status]

        if not filtered_codes:
            msg = f"Ягон трек-код бо ин ҳолат ёфт нашуд." if lang == 'tj' else f"Трек-кодов с таким статусом не найдено."
        else:
            display_name = STATUS_MAPPING[search_status].get(lang, STATUS_MAPPING[search_status]['ru'])
            msg = f"📦 Трек-кодҳо бо ҳолати '{display_name}':\n\n" if lang == 'tj' else f"📦 Трек-коды со статусом '{display_name}':\n\n"
            for c in filtered_codes:
                msg += f"🔸 {c}\n"
        
        await update.message.reply_text(msg)
        return FILTER_TRACKING
    else:
        msg = "Лутфан аз тугмаҳои поён интихоб кунед:" if lang == 'tj' else "Пожалуйста, выберите из кнопок ниже:"
        await update.message.reply_text(msg)
        return FILTER_TRACKING

@rate_limit
@subscription_check
async def check_tracking_handler(update: Update, context: ContextTypes.DEFAULT_TYPE):
    code = update.message.text
    lang = context.user_data.get('lang', 'ru')
    
    conn = get_db_connection()
    cursor = conn.cursor()
    cursor.execute("SELECT status FROM tracking_codes WHERE tracking_code = ?", (code,))
    row = cursor.fetchone()
    conn.close()
    
    if row:
        display_status = get_display_status(row['status'], lang)
        msg = f"Ҳолати бор: {display_status}" if lang == 'tj' else f"Статус груза: {display_status}"
    else:
        msg = "Трек-код ёфт нашуд." if lang == 'tj' else "Трек-код не найден."
    
    await update.message.reply_text(msg, reply_markup=get_keyboard(lang))
    return MAIN_MENU

@rate_limit
@subscription_check
async def calculator_type_handler(update: Update, context: ContextTypes.DEFAULT_TYPE):
    text = update.message.text
    lang = context.user_data.get('lang', 'ru')

    if "Кг" in text:
        msg = "Лутфан вазни борро ворид кунед (бо кг):" if lang == 'tj' else "Пожалуйста, введите вес груза (в кг):"
        await update.message.reply_text(msg, reply_markup=ReplyKeyboardMarkup([["⬅️ Ба ақиб" if lang == 'tj' else "⬅️ Назад"]], resize_keyboard=True))
        return CALC_KG
    elif "Куб" in text:
        msg = "Лутфан дарозии борро ворид кунед (бо см):" if lang == 'tj' else "Пожалуйста, введите длину груза (в см):"
        await update.message.reply_text(msg, reply_markup=ReplyKeyboardMarkup([["⬅️ Ба ақиб" if lang == 'tj' else "⬅️ Назад"]], resize_keyboard=True))
        return CALC_VOLUME_L
    elif "Ба ақиб" in text or "Назад" in text:
        await update.message.reply_text(
            "Менюи асосӣ" if lang == 'tj' else "Главное меню",
            reply_markup=get_keyboard(lang)
        )
        return MAIN_MENU
    
    return CALC_TYPE

@rate_limit
@subscription_check
async def calc_kg_handler(update: Update, context: ContextTypes.DEFAULT_TYPE):
    text = update.message.text
    lang = context.user_data.get('lang', 'ru')
    from .database import get_setting
    PRICE_PER_KG = float(get_setting('price_per_kg', 25))

    if "Ба ақиб" in text or "Назад" in text:
        keyboard = [["⚖️ Кг", "📦 Куб"], ["⬅️ Ба ақиб" if lang == 'tj' else "⬅️ Назад"]]
        msg = "Навъи ҳисобкунакро интихоб кунед:" if lang == 'tj' else "Выберите тип калькулятора:"
        await update.message.reply_text(msg, reply_markup=ReplyKeyboardMarkup(keyboard, resize_keyboard=True))
        return CALC_TYPE

    try:
        weight = float(text.replace(',', '.'))
        total = weight * PRICE_PER_KG
        if lang == 'tj':
            msg = (f"⚖️ **Ҳисоб аз рӯи вазн:**\n\n"
                   f"Вазн: {weight} кг\n"
                   f"Нарх: {PRICE_PER_KG} $ /кг\n\n"
                   f"**Ҷамъ: {total:.2f} $**\n\n"
                   f"💡 _Нарх бо доллар фақат барои нишон додан аст. Пардохт танҳо бо сомонӣ бо курси ҳамонрӯза супорида мешавад._")
        else:
            msg = (f"⚖️ **Расчет по весу:**\n\n"
                   f"Вес: {weight} кг\n"
                   f"Цена: {PRICE_PER_KG} $ /кг\n\n"
                   f"**Итого: {total:.2f} $**\n\n"
                   f"💡 _Цена в долларах — только для информации. Оплата производится только в сомони по курсу дня._")
        await update.message.reply_text(msg, reply_markup=get_keyboard(lang), parse_mode='Markdown')
        return MAIN_MENU
    except ValueError:
        msg = "Лутфан рақамро дуруст ворид кунед:" if lang == 'tj' else "Пожалуйста, введите число правильно:"
        await update.message.reply_text(msg)
        return CALC_KG

@rate_limit
@subscription_check
async def calc_v_length_handler(update: Update, context: ContextTypes.DEFAULT_TYPE):
    text = update.message.text
    lang = context.user_data.get('lang', 'ru')

    if "Ба ақиб" in text or "Назад" in text:
        keyboard = [["⚖️ Кг", "📦 Куб"], ["⬅️ Ба ақиб" if lang == 'tj' else "⬅️ Назад"]]
        msg = "Навъи ҳисобкунакро интихоб кунед:" if lang == 'tj' else "Выберите тип калькулятора:"
        await update.message.reply_text(msg, reply_markup=ReplyKeyboardMarkup(keyboard, resize_keyboard=True))
        return CALC_TYPE

    try:
        val = float(text.replace(',', '.'))
        context.user_data['temp_l'] = val
        msg = "Лутфан паҳнои (ширина) борро ворид кунед (бо см):" if lang == 'tj' else "Пожалуйста, введите ширину груза (в см):"
        await update.message.reply_text(msg)
        return CALC_VOLUME_W
    except ValueError:
        await update.message.reply_text("Лутфан рақамро ворид кунед:" if lang == 'tj' else "Пожалуйста, введите число:")
        return CALC_VOLUME_L

@rate_limit
@subscription_check
async def calc_v_width_handler(update: Update, context: ContextTypes.DEFAULT_TYPE):
    text = update.message.text
    lang = context.user_data.get('lang', 'ru')

    if "Ба ақиб" in text or "Назад" in text:
        msg = "Лутфан дарозии борро ворид кунед (бо см):" if lang == 'tj' else "Пожалуйста, введите длину груза (в см):"
        await update.message.reply_text(msg, reply_markup=ReplyKeyboardMarkup([["⬅️ Ба ақиб" if lang == 'tj' else "⬅️ Назад"]], resize_keyboard=True))
        return CALC_VOLUME_L

    try:
        val = float(text.replace(',', '.'))
        context.user_data['temp_w'] = val
        msg = "Лутфан баландии (высота) борро ворид кунед (бо см):" if lang == 'tj' else "Пожалуйста, введите высоту груза (в см):"
        await update.message.reply_text(msg)
        return CALC_VOLUME_H
    except ValueError:
        await update.message.reply_text("Лутфан рақамро ворид кунед:" if lang == 'tj' else "Пожалуйста, введите число:")
        return CALC_VOLUME_W

@rate_limit
@subscription_check
async def calc_v_height_handler(update: Update, context: ContextTypes.DEFAULT_TYPE):
    text = update.message.text
    lang = context.user_data.get('lang', 'ru')
    from .database import get_setting
    PRICE_PER_CUBE = float(get_setting('price_per_cube', 2500))

    if "Ба ақиб" in text or "Назад" in text:
        msg = "Лутфан паҳнои (ширина) борро ворид кунед (бо см):" if lang == 'tj' else "Пожалуйста, введите ширину груза (в см):"
        await update.message.reply_text(msg, reply_markup=ReplyKeyboardMarkup([["⬅️ Ба ақиб" if lang == 'tj' else "⬅️ Назад"]], resize_keyboard=True))
        return CALC_VOLUME_W

    try:
        h = float(text.replace(',', '.'))
        l = context.user_data.get('temp_l', 0)
        w = context.user_data.get('temp_w', 0)
        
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
        
        await update.message.reply_text(msg, reply_markup=get_keyboard(lang), parse_mode='Markdown')
        return MAIN_MENU
    except ValueError:
        await update.message.reply_text("Лутфан рақамро ворид кунед:" if lang == 'tj' else "Пожалуйста, введите число:")
        return CALC_VOLUME_H

@rate_limit
@subscription_check
async def change_language_handler(update: Update, context: ContextTypes.DEFAULT_TYPE):
    text = update.message.text
    lang = 'tj' if 'Тоҷикӣ' in text else 'ru'
    context.user_data['lang'] = lang
    
    user = update.effective_user
    conn = get_db_connection()
    cursor = conn.cursor()
    cursor.execute("UPDATE users SET language = ? WHERE telegram_id = ?", (lang, user.id))
    conn.commit()
    conn.close()

    msg = "Забон иваз шуд!" if lang == 'tj' else "Язык изменен!"
    await update.message.reply_text(msg, reply_markup=get_keyboard(lang))
    return MAIN_MENU

@rate_limit
@subscription_check
async def select_warehouse_handler(update: Update, context: ContextTypes.DEFAULT_TYPE):
    text = update.message.text
    lang = context.user_data.get('lang', 'ru')
    user = update.effective_user

    # user_code is tied to telegram ID, meaning it survives any database wipes!
    user_code = f"VT-{user.id}"

    country_filter = None
    if "Тоҷикистон" in text or "Таджикистан" in text:
        country_filter = "Таджикистан"
    elif "Хитой" in text or "Китай" in text:
        country_filter = "Китай"
    elif "Ба ақиб" in text or "Назад" in text:
        await update.message.reply_text("Менюи асосӣ" if lang == 'tj' else "Главное меню", reply_markup=get_keyboard(lang))
        return MAIN_MENU

    from .database import get_addresses
    addresses = get_addresses(country_filter) if country_filter else []

    if not addresses:
        msg = "Ҳоло суроғаҳо илова нашудаанд." if lang == 'tj' else "Адреса пока не добавлены."
        await update.message.reply_text(msg)
    else:
        for addr in addresses:
            formatted_address = addr['full_address']
            if addr['country'] == "Китай":
                formatted_address += f" {user_code}"
            
            city = addr['city']
            msg = f"📍 **{city}**:\n\n`{formatted_address}`"
            await update.message.reply_text(msg, parse_mode='Markdown')
    
    await update.message.reply_text("Боз чиро донистан мехоҳед?" if lang == 'tj' else "Что еще вы хотите узнать?", reply_markup=get_keyboard(lang))
    return MAIN_MENU

async def main():
    init_db()
    
    # Initialize application
    application = ApplicationBuilder().token(TELEGRAM_TOKEN).build()
    
    # Setup conversation handler
    conv_handler = ConversationHandler(
        entry_points=[CommandHandler('start', start)],
        states={
            LANGUAGE: [MessageHandler(filters.TEXT & ~filters.COMMAND, set_language)],
            CHECK_SUBSCRIPTION: [MessageHandler(filters.TEXT & ~filters.COMMAND, check_subscription_handler)],
            GET_NAME: [MessageHandler(filters.TEXT & ~filters.COMMAND, get_name_handler)],
            GET_PHONE: [MessageHandler((filters.TEXT | filters.CONTACT) & ~filters.COMMAND, get_phone_handler)],
            MAIN_MENU: [MessageHandler(filters.TEXT & ~filters.COMMAND, main_menu_handler)],
            ADD_TRACKING: [MessageHandler(filters.TEXT & ~filters.COMMAND, add_tracking_handler)],
            CHECK_TRACKING: [MessageHandler(filters.TEXT & ~filters.COMMAND, check_tracking_handler)],
            CALC_TYPE: [MessageHandler(filters.TEXT & ~filters.COMMAND, calculator_type_handler)],
            CALC_KG: [MessageHandler(filters.TEXT & ~filters.COMMAND, calc_kg_handler)],
            CALC_VOLUME_L: [MessageHandler(filters.TEXT & ~filters.COMMAND, calc_v_length_handler)],
            CALC_VOLUME_W: [MessageHandler(filters.TEXT & ~filters.COMMAND, calc_v_width_handler)],
            CALC_VOLUME_H: [MessageHandler(filters.TEXT & ~filters.COMMAND, calc_v_height_handler)],
            CHANGE_LANGUAGE: [MessageHandler(filters.TEXT & ~filters.COMMAND, change_language_handler)],
            SELECT_WAREHOUSE: [MessageHandler(filters.TEXT & ~filters.COMMAND, select_warehouse_handler)],
            FILTER_TRACKING: [MessageHandler(filters.TEXT & ~filters.COMMAND, filter_tracking_handler)],
        },
        fallbacks=[CommandHandler('start', start)],
    )
    
    application.add_handler(conv_handler)
    
    # Start the bot
    await application.initialize()
    await application.start()
    await application.updater.start_polling()
    
    # Run until the user presses Ctrl-C
    # Using a simple loop for persistence in this context
    import asyncio
    while True:
        await asyncio.sleep(1)

if __name__ == '__main__':
    import asyncio
    try:
        asyncio.run(main())
    except KeyboardInterrupt:
        pass
    except Exception as e:
        logging.error(f"Error: {e}")
