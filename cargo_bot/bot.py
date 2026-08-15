import html
import logging
import re
import time
import asyncio
from typing import List, Tuple

from aiogram import Bot, Dispatcher, Router, F
from aiogram.types import (
    Message, ReplyKeyboardMarkup, KeyboardButton, ReplyKeyboardRemove,
    InlineKeyboardMarkup, InlineKeyboardButton, BotCommand
)
from aiogram.types.error_event import ErrorEvent
from aiogram.fsm.context import FSMContext
from aiogram.fsm.state import StatesGroup, State
from aiogram.filters import CommandStart

from cargo_bot.config import TELEGRAM_TOKEN, SUPPORT_TELEGRAM, SUPPORT_PHONE, SUPERADMIN_ID
from cargo_bot.database import (
    get_db_connection, close_db, init_db, get_mandatory_channels,
    get_setting, get_addresses, get_price_for_weight, get_weight_tiers,
    get_user_language, ensure_user_code, get_china_destinations
)
from cargo_bot.texts import get_text, get_display_status, get_internal_status, STATUS_MAPPING
from cargo_bot.keyboards import (
    get_keyboard, get_language_keyboard, get_contact_keyboard,
    get_tracking_status_keyboard, get_calc_type_keyboard,
    get_warehouse_keyboard, get_back_keyboard, get_china_destination_keyboard
)

# Enable logging
logging.basicConfig(format='%(asctime)s - %(name)s - %(levelname)s - %(message)s', level=logging.INFO)

# Initialization
bot = Bot(token=TELEGRAM_TOKEN)
dp = Dispatcher()
router = Router()

PHONE_RE = re.compile(r'^\+?[\d\s\-()]{7,20}$')

# Telegram hard limit is 4096 chars; keep a safety margin.
MAX_MESSAGE_LEN = 3500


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
    SELECT_CHINA_DESTINATION = State()
    FILTER_TRACKING = State()


def esc(value) -> str:
    return html.escape(str(value)) if value is not None else ""


async def get_lang(state: FSMContext, user_id: int, default: str = 'ru') -> str:
    """Language from FSM data, falling back to the DB (survives restarts)."""
    data = await state.get_data()
    lang = data.get('lang')
    if lang:
        return lang
    lang = await get_user_language(user_id, default)
    await state.update_data(lang=lang)
    return lang


async def answer_long(message: Message, text: str, **kwargs):
    """Send text splitting it into chunks under Telegram's 4096-char limit."""
    while text:
        if len(text) <= MAX_MESSAGE_LEN:
            await message.answer(text, **kwargs)
            return
        cut = text.rfind('\n', 0, MAX_MESSAGE_LEN)
        if cut <= 0:
            cut = MAX_MESSAGE_LEN
        await message.answer(text[:cut], **kwargs)
        text = text[cut:].lstrip('\n')


@dp.errors()
async def on_error(event: ErrorEvent):
    logging.exception(
        "Unhandled error while processing update %s",
        event.update.update_id, exc_info=event.exception
    )
    message = event.update.message
    if message:
        try:
            await message.answer(
                "Хатогии техникӣ рӯй дод, лутфан /start пахш кунед.\n"
                "Произошла техническая ошибка, пожалуйста, нажмите /start."
            )
        except Exception:
            pass
    if SUPERADMIN_ID:
        try:
            user = message.from_user if message else None
            context = f"user={user.id} @{user.username}" if user else "no message"
            await bot.send_message(
                SUPERADMIN_ID,
                f"⚠️ Хатогӣ дар боти муштариён:\n{context}\n{type(event.exception).__name__}: {event.exception}"
            )
        except Exception:
            pass
    return True


# --- Subscription check with a short positive-result cache ---
_sub_cache = {}  # user_id -> expiry timestamp (only successful checks are cached)
SUB_CACHE_TTL = 60

async def is_user_subscribed(user_id: int) -> Tuple[bool, List[dict]]:
    channels = await get_mandatory_channels()
    if not channels:
        return True, []

    now = time.monotonic()
    if _sub_cache.get(user_id, 0) > now:
        return True, []

    unsubscribed = []
    for ch in channels:
        try:
            member = await bot.get_chat_member(chat_id=ch['channel_id'], user_id=user_id)
            if member.status not in ('member', 'administrator', 'creator', 'restricted'):
                unsubscribed.append(ch)
        except Exception as e:
            logging.warning(f"Cannot check subscription for chat {ch['channel_id']}: {e}. Skipping.")

    if not unsubscribed:
        if len(_sub_cache) > 5000:
            for uid in [uid for uid, exp in _sub_cache.items() if exp <= now]:
                _sub_cache.pop(uid, None)
        _sub_cache[user_id] = now + SUB_CACHE_TTL
    return len(unsubscribed) == 0, unsubscribed


def subscription_keyboard(unsubscribed) -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text=ch['name'], url=ch['invite_link'])] for ch in unsubscribed
    ])


@router.message(CommandStart())
async def start_cmd(message: Message, state: FSMContext):
    user = message.from_user
    lang = await get_lang(state, user.id, default='')

    subscribed, unsubscribed = await is_user_subscribed(user.id)
    if not subscribed:
        msg = get_text('subscribe_req', lang or 'tj') if lang != 'ru' else get_text('subscribe_req', 'ru')
        button_text = get_text('check_sub_btn', 'ru' if lang == 'ru' else 'tj')
        keyboard = ReplyKeyboardMarkup(keyboard=[[KeyboardButton(text=button_text)]], resize_keyboard=True)

        await message.answer(msg, reply_markup=subscription_keyboard(unsubscribed))
        await message.answer(
            get_text('after_sub', 'ru' if lang == 'ru' else 'tj'),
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
        await message.answer(
            get_text('welcome_back', row['language'], name=row['name']),
            reply_markup=get_keyboard(row['language'])
        )
        await state.set_state(UserStates.MAIN_MENU)
    else:
        await message.answer(get_text('choose_lang', 'ru'), reply_markup=get_language_keyboard())
        await state.set_state(UserStates.LANGUAGE)

@router.message(UserStates.CHECK_SUBSCRIPTION, F.text.in_({get_text('check_sub_btn', 'tj'), get_text('check_sub_btn', 'ru')}))
async def check_subscription_handler(message: Message, state: FSMContext):
    user = message.from_user
    lang = await get_lang(state, user.id)

    subscribed, unsubscribed = await is_user_subscribed(user.id)
    if subscribed:
        await message.answer(get_text('sub_thanks', lang))
        await start_cmd(message, state)  # retrigger start
    else:
        await message.answer(get_text('sub_not_all', lang), reply_markup=subscription_keyboard(unsubscribed))

@router.message(UserStates.LANGUAGE, F.text)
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
    await conn.commit()

    # Ensure a canonical 4-digit user code exists
    await ensure_user_code(user.id)

    await message.answer(get_text('enter_name', lang), reply_markup=ReplyKeyboardRemove())
    await state.set_state(UserStates.GET_NAME)

@router.message(UserStates.GET_NAME, F.text)
async def get_name_handler(message: Message, state: FSMContext):
    name = message.text.strip()
    lang = await get_lang(state, message.from_user.id)

    if not re.match(r'^[a-zA-Z\s\-]+$', name):
        await message.answer(get_text('name_error', lang))
        return

    user = message.from_user
    conn = await get_db_connection()
    cursor = await conn.cursor()
    await cursor.execute("UPDATE users SET name = ? WHERE telegram_id = ?", (name, user.id))
    await conn.commit()

    await message.answer(get_text('send_phone', lang), reply_markup=get_contact_keyboard(lang))
    await state.set_state(UserStates.GET_PHONE)

@router.message(UserStates.GET_PHONE, F.contact | F.text)
async def get_phone_handler(message: Message, state: FSMContext):
    lang = await get_lang(state, message.from_user.id)
    user = message.from_user

    if message.contact:
        phone = message.contact.phone_number
    else:
        phone = message.text.strip()
        if not PHONE_RE.match(phone):
            error_msg = (
                "Рақами телефон нодуруст аст. Лутфан рақамро дуруст ворид кунед (масалан: +992 900 00 00 00):"
                if lang == 'tj' else
                "Неверный номер телефона. Пожалуйста, введите номер правильно (например: +992 900 00 00 00):"
            )
            await message.answer(error_msg, reply_markup=get_contact_keyboard(lang))
            return

    conn = await get_db_connection()
    cursor = await conn.cursor()
    await cursor.execute("UPDATE users SET phone = ? WHERE telegram_id = ?", (phone, user.id))
    await conn.commit()

    await message.answer(get_text('reg_success', lang), reply_markup=get_keyboard(lang))
    await state.set_state(UserStates.MAIN_MENU)

async def check_sub_middleware(message: Message, state: FSMContext) -> bool:
    subscribed, _ = await is_user_subscribed(message.from_user.id)
    if not subscribed:
        # Prompt them to subscribe again
        await start_cmd(message, state)
        return False
    return True

@router.message(UserStates.MAIN_MENU, F.text)
async def main_menu_handler(message: Message, state: FSMContext):
    if not await check_sub_middleware(message, state): return

    text = message.text
    lang = await get_lang(state, message.from_user.id)

    if "Трек-кодҳои ман" in text or "Мои трек-коды" in text:
        await message.answer(get_text('status_prompt', lang), reply_markup=get_tracking_status_keyboard(lang))
        await state.set_state(UserStates.FILTER_TRACKING)

    elif "Иловаи трек-код" in text or "Добавить трек-код" in text:
        await message.answer(get_text('enter_track_add', lang))
        await state.set_state(UserStates.ADD_TRACKING)

    elif "Санҷиши трек-код" in text or "Проверить статус" in text:
        await message.answer(get_text('enter_track_check', lang))
        await state.set_state(UserStates.CHECK_TRACKING)

    elif "Фармоиш" in text or "Заказать доставку" in text:
        support_telegram = await get_setting('support_telegram', SUPPORT_TELEGRAM)
        await message.answer(get_text('order_support', lang, support_telegram=support_telegram))

    elif "Ҳисобкунак" in text or "Калькулятор" in text:
        await message.answer(get_text('calc_type', lang), reply_markup=get_calc_type_keyboard(lang))
        await state.set_state(UserStates.CALC_TYPE)

    elif "Суроғаҳо" in text or "Адреса складов" in text:
        await message.answer(get_text('choose_country', lang), reply_markup=get_warehouse_keyboard(lang))
        await state.set_state(UserStates.SELECT_WAREHOUSE)

    elif "Тамос бо мо" in text or "Поддержка" in text:
        support_phone = await get_setting('support_phone', SUPPORT_PHONE)
        support_telegram = await get_setting('support_telegram', SUPPORT_TELEGRAM)
        await message.answer(f"📞 Телефон: {support_phone}\n💬 Telegram: {support_telegram}")

    elif "Танзимот" in text or "Профиль" in text:
        await message.answer(get_text('change_lang_prompt', lang), reply_markup=get_language_keyboard())
        await state.set_state(UserStates.CHANGE_LANGUAGE)

    else:
        await message.answer(get_text('choose_from_btns', lang))

@router.message(UserStates.ADD_TRACKING, F.text)
async def add_tracking_handler(message: Message, state: FSMContext):
    if not await check_sub_middleware(message, state): return
    text = message.text
    user_id = message.from_user.id
    lang = await get_lang(state, user_id)

    codes = re.split(r'[\n\s]+', text.strip())
    codes = [c for c in codes if c]

    if not codes:
        await message.answer(get_text('track_add_empty', lang))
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
                status_responses.append(f"❌ {code}: " + get_text('track_already_reg', lang))
                continue
        else:
            await cursor.execute(
                "INSERT OR IGNORE INTO tracking_codes (user_id, tracking_code, status) VALUES (?, ?, ?)",
                (user_id, code, "pending")
            )
            db_status = "pending"

        display_status = get_display_status(db_status, lang)
        status_responses.append(f"🔸 {code} - {display_status}")

    await conn.commit()

    msg = get_text('track_add_result', lang) + "\n".join(status_responses)
    await answer_long(message, msg, reply_markup=get_keyboard(lang))
    await state.set_state(UserStates.MAIN_MENU)

@router.message(UserStates.FILTER_TRACKING, F.text)
async def filter_tracking_handler(message: Message, state: FSMContext):
    if not await check_sub_middleware(message, state): return
    text = message.text
    lang = await get_lang(state, message.from_user.id)
    user_id = message.from_user.id

    if "Ба ақиб" in text or "Назад" in text:
        await message.answer(get_text('main_menu', lang), reply_markup=get_keyboard(lang))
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
            msg = get_text('track_not_found', lang)
        else:
            display_name = STATUS_MAPPING[search_status].get(lang, STATUS_MAPPING[search_status]['ru'])
            msg = get_text('track_found_header', lang, display_name=display_name)
            msg += "\n".join(f"🔸 {c}" for c in filtered_codes)
        await answer_long(message, msg)
    else:
        await message.answer(get_text('choose_from_btns', lang))

@router.message(UserStates.CHECK_TRACKING, F.text)
async def check_tracking_handler(message: Message, state: FSMContext):
    if not await check_sub_middleware(message, state): return
    code = message.text.strip()
    lang = await get_lang(state, message.from_user.id)

    conn = await get_db_connection()
    cursor = await conn.cursor()
    await cursor.execute("SELECT status FROM tracking_codes WHERE tracking_code = ?", (code,))
    row = await cursor.fetchone()

    if row:
        display_status = get_display_status(row['status'], lang)
        msg = get_text('track_status_is', lang, display_status=display_status)
    else:
        msg = get_text('track_not_found_check', lang)

    await message.answer(msg, reply_markup=get_keyboard(lang))
    await state.set_state(UserStates.MAIN_MENU)

@router.message(UserStates.CALC_TYPE, F.text)
async def calculator_type_handler(message: Message, state: FSMContext):
    if not await check_sub_middleware(message, state): return
    text = message.text
    lang = await get_lang(state, message.from_user.id)

    if "Кг" in text:
        await message.answer(get_text('calc_enter_kg', lang), reply_markup=get_back_keyboard(lang))
        await state.set_state(UserStates.CALC_KG)
    elif "Куб" in text:
        await message.answer(get_text('calc_enter_l', lang), reply_markup=get_back_keyboard(lang))
        await state.set_state(UserStates.CALC_VOLUME_L)
    elif "Ба ақиб" in text or "Назад" in text:
        await message.answer(get_text('main_menu', lang), reply_markup=get_keyboard(lang))
        await state.set_state(UserStates.MAIN_MENU)
    else:
        await message.answer(get_text('choose_from_btns', lang))

@router.message(UserStates.CALC_KG, F.text)
async def calc_kg_handler(message: Message, state: FSMContext):
    if not await check_sub_middleware(message, state): return
    text = message.text
    lang = await get_lang(state, message.from_user.id)

    if "Ба ақиб" in text or "Назад" in text:
        await message.answer(get_text('calc_type', lang), reply_markup=get_calc_type_keyboard(lang))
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
            header = "\n\n📋 <i>Нархҳои кило:</i>\n" if lang == 'tj' else "\n\n📋 <i>Тарифная сетка:</i>\n"
            tiers_text = header + "\n".join(tiers_lines)

        if lang == 'tj':
            msg = (f"⚖️ <b>Ҳисоб аз рӯи вазн:</b>\n\n"
                   f"Вазн: {weight} кг\n"
                   f"Нарх: {tier_info}\n\n"
                   f"<b>Ҷамъ: {total:.2f} $</b>"
                   f"{tiers_text}\n\n"
                   f"💡 <i>Нарх бо доллар фақат барои нишон додан аст. Пардохт танҳо бо сомонӣ бо курси ҳамонрӯза супорида мешавад.</i>")
        else:
            msg = (f"⚖️ <b>Расчет по весу:</b>\n\n"
                   f"Вес: {weight} кг\n"
                   f"Цена: {tier_info}\n\n"
                   f"<b>Итого: {total:.2f} $</b>"
                   f"{tiers_text}\n\n"
                   f"💡 <i>Цена в долларах — только для информации. Оплата производится только в сомони по курсу дня.</i>")

        await message.answer(msg, reply_markup=get_keyboard(lang), parse_mode='HTML')
        await state.set_state(UserStates.MAIN_MENU)
    except ValueError:
        await message.answer(get_text('enter_number_err', lang))

@router.message(UserStates.CALC_VOLUME_L, F.text)
async def calc_v_length_handler(message: Message, state: FSMContext):
    if not await check_sub_middleware(message, state): return
    text = message.text
    lang = await get_lang(state, message.from_user.id)

    if "Ба ақиб" in text or "Назад" in text:
        await message.answer(get_text('calc_type', lang), reply_markup=get_calc_type_keyboard(lang))
        await state.set_state(UserStates.CALC_TYPE)
        return

    try:
        val = float(text.replace(',', '.'))
        if val <= 0:
            raise ValueError
        await state.update_data(temp_l=val)
        await message.answer(get_text('calc_enter_w', lang))
        await state.set_state(UserStates.CALC_VOLUME_W)
    except ValueError:
        await message.answer(get_text('enter_number', lang))

@router.message(UserStates.CALC_VOLUME_W, F.text)
async def calc_v_width_handler(message: Message, state: FSMContext):
    if not await check_sub_middleware(message, state): return
    text = message.text
    lang = await get_lang(state, message.from_user.id)

    if "Ба ақиб" in text or "Назад" in text:
        await message.answer(get_text('calc_enter_l', lang), reply_markup=get_back_keyboard(lang))
        await state.set_state(UserStates.CALC_VOLUME_L)
        return

    try:
        val = float(text.replace(',', '.'))
        if val <= 0:
            raise ValueError
        await state.update_data(temp_w=val)
        await message.answer(get_text('calc_enter_h', lang))
        await state.set_state(UserStates.CALC_VOLUME_H)
    except ValueError:
        await message.answer(get_text('enter_number', lang))

@router.message(UserStates.CALC_VOLUME_H, F.text)
async def calc_v_height_handler(message: Message, state: FSMContext):
    if not await check_sub_middleware(message, state): return
    text = message.text
    lang = await get_lang(state, message.from_user.id)

    if "Ба ақиб" in text or "Назад" in text:
        await message.answer(get_text('calc_enter_w', lang), reply_markup=get_back_keyboard(lang))
        await state.set_state(UserStates.CALC_VOLUME_W)
        return

    price_per_cube = float(await get_setting('price_per_cube', 2500))

    try:
        h = float(text.replace(',', '.'))
        if h <= 0:
            raise ValueError
        data = await state.get_data()
        l = data.get('temp_l', 0)
        w = data.get('temp_w', 0)

        volume = (l * w * h) / 1_000_000  # Convert cm³ to m³
        total = volume * price_per_cube

        if lang == 'tj':
            msg = (f"📦 <b>Ҳисоб аз рӯи ҳаҷм (Куб):</b>\n\n"
                   f"Андозаҳо: {l}x{w}x{h} см\n"
                   f"Ҳаҷм: {volume:.4f} м³\n"
                   f"Нарх: {price_per_cube} $ /м³\n\n"
                   f"<b>Ҷамъ: {total:.2f} $</b>\n\n"
                   f"💡 <i>Нарх бо доллар фақат барои нишон додан аст. Пардохт танҳо бо сомонӣ бо курси ҳамонрӯза супорида мешавад.</i>")
        else:
            msg = (f"📦 <b>Расчет по объему (Куб):</b>\n\n"
                   f"Размеры: {l}x{w}x{h} см\n"
                   f"Объем: {volume:.4f} м³\n"
                   f"Цена: {price_per_cube} $ /м³\n\n"
                   f"<b>Итого: {total:.2f} $</b>\n\n"
                   f"💡 <i>Цена в долларах — только для информации. Оплата производится только в сомони по курсу дня.</i>")

        await message.answer(msg, reply_markup=get_keyboard(lang), parse_mode='HTML')
        await state.set_state(UserStates.MAIN_MENU)
    except ValueError:
        await message.answer(get_text('enter_number', lang))

@router.message(UserStates.CHANGE_LANGUAGE, F.text)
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

    await message.answer(get_text('lang_changed', lang), reply_markup=get_keyboard(lang))
    await state.set_state(UserStates.MAIN_MENU)

@router.message(UserStates.SELECT_WAREHOUSE, F.text)
async def select_warehouse_handler(message: Message, state: FSMContext):
    if not await check_sub_middleware(message, state): return
    text = message.text
    lang = await get_lang(state, message.from_user.id)

    if "Ба ақиб" in text or "Назад" in text:
        await message.answer(get_text('main_menu', lang), reply_markup=get_keyboard(lang))
        await state.set_state(UserStates.MAIN_MENU)
        return

    if "Тоҷикистон" in text or "Таджикистан" in text:
        addresses = await get_addresses("Таджикистан")
        if not addresses:
            await message.answer(get_text('no_addresses', lang))
        else:
            for addr in addresses:
                msg = f"📍 <b>{esc(addr['city'])}</b>:\n\n<code>{esc(addr['full_address'])}</code>"
                await message.answer(msg, parse_mode='HTML')
        await message.answer(get_text('what_else', lang), reply_markup=get_keyboard(lang))
        await state.set_state(UserStates.MAIN_MENU)
        return

    if "Хитой" in text or "Китай" in text:
        destinations = await get_china_destinations()
        if not destinations:
            await message.answer(get_text('no_china_destinations', lang))
            await message.answer(get_text('what_else', lang), reply_markup=get_keyboard(lang))
            await state.set_state(UserStates.MAIN_MENU)
            return
        await message.answer(
            get_text('choose_china_destination', lang),
            reply_markup=get_china_destination_keyboard(destinations, lang)
        )
        await state.set_state(UserStates.SELECT_CHINA_DESTINATION)
        return

    await message.answer(get_text('choose_from_btns', lang))

@router.message(UserStates.SELECT_CHINA_DESTINATION, F.text)
async def select_china_destination_handler(message: Message, state: FSMContext):
    if not await check_sub_middleware(message, state): return
    text = message.text
    lang = await get_lang(state, message.from_user.id)
    user = message.from_user

    if "Ба ақиб" in text or "Назад" in text:
        await message.answer(get_text('choose_country', lang), reply_markup=get_warehouse_keyboard(lang))
        await state.set_state(UserStates.SELECT_WAREHOUSE)
        return

    addresses = await get_addresses("Китай", destination_city=text)
    if not addresses:
        await message.answer(get_text('no_addresses', lang))
    else:
        conn = await get_db_connection()
        async with conn.execute("SELECT phone FROM users WHERE telegram_id = ?", (user.id,)) as cursor:
            user_row = await cursor.fetchone()
        user_phone = user_row['phone'] if user_row and user_row['phone'] else ""
        db_user_code = await ensure_user_code(user.id) or ""
        id_num = "".join(c for c in db_user_code if c.isdigit())

        for addr in addresses:
            raw = addr['full_address']
            if '{code}' in raw or '{phone}' in raw:
                formatted_address = raw.replace('{code}', id_num).replace('{phone}', user_phone)
            else:
                # Admin didn't use placeholders — keep their address text as-is and
                # append the customer's code/phone the same way the default template does.
                formatted_address = f"{raw}-VT{id_num}-{user_phone}"
            msg = f"📍 <b>{esc(addr['city'])}</b>:\n\n<code>{esc(formatted_address)}</code>"
            await message.answer(msg, parse_mode='HTML')

    await message.answer(get_text('what_else', lang), reply_markup=get_keyboard(lang))
    await state.set_state(UserStates.MAIN_MENU)


@router.message()
async def fallback_handler(message: Message, state: FSMContext):
    """Catches everything unmatched: unknown state after a restart, or
    non-text content sent in a text-only state."""
    current_state = await state.get_state()
    if current_state is None:
        # State lost (e.g. bot restart) — restore the user via the start flow
        await start_cmd(message, state)
    else:
        lang = await get_lang(state, message.from_user.id)
        await message.answer(get_text('choose_from_btns', lang))


async def main():
    await init_db()
    dp.include_router(router)
    await bot.set_my_commands([
        BotCommand(command="start", description="Оғоз / Старт"),
    ])
    try:
        await dp.start_polling(bot)
    finally:
        await close_db()

if __name__ == '__main__':
    try:
        asyncio.run(main())
    except KeyboardInterrupt:
        pass
    except Exception as e:
        logging.exception(f"Fatal error: {e}")
