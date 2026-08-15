import html
import logging
import io
import csv
import re
import asyncio

from aiogram import Bot, Dispatcher, Router, F
from aiogram.types import (
    Message, ReplyKeyboardMarkup, KeyboardButton, BufferedInputFile, BotCommand
)
from aiogram.types.error_event import ErrorEvent
from aiogram.fsm.context import FSMContext
from aiogram.fsm.state import StatesGroup, State
from aiogram.filters import CommandStart
from aiogram.exceptions import TelegramRetryAfter

from cargo_bot.config import ADMIN_BOT_TOKEN, SUPERADMIN_ID, SUPERADMIN_USERNAME, TELEGRAM_TOKEN
from cargo_bot.database import (
    get_db_connection, close_db, init_db, get_setting, set_setting, is_admin, add_admin,
    remove_admin, get_all_admins, add_mandatory_channel, remove_mandatory_channel,
    get_mandatory_channels, get_addresses, delete_address, add_address,
    get_weight_tiers, remove_weight_tier, add_weight_tier,
    get_china_destinations, update_address_destination
)
from cargo_bot.texts import get_display_status, get_internal_status

logging.basicConfig(format='%(asctime)s - %(name)s - %(levelname)s - %(message)s', level=logging.INFO)

# Initialization
admin_bot = Bot(token=ADMIN_BOT_TOKEN)
user_bot = Bot(token=TELEGRAM_TOKEN)
dp = Dispatcher()
router = Router()

BACK_KB = ReplyKeyboardMarkup(keyboard=[[KeyboardButton(text="⬅️ Ба ақиб")]], resize_keyboard=True)

# Pause between broadcast sends to stay under Telegram's ~30 msg/s limit
BROADCAST_DELAY = 0.05


def esc(value) -> str:
    return html.escape(str(value)) if value is not None else ""


class AdminStates(StatesGroup):
    MAIN_MENU = State()
    SEARCH_CUSTOMER = State()
    EDIT_TRACKING = State()
    EDIT_TRACKING_STATUS = State()
    BROADCAST_MESSAGE = State()
    SET_PRICE_KG = State()
    SET_PRICE_CUBE = State()
    SET_SUPPORT_TELEGRAM = State()
    SET_SUPPORT_PHONE = State()
    MANAGE_ADMINS = State()
    ADD_ADMIN = State()
    MANAGE_CHANNELS = State()
    MANAGE_KG_TIERS = State()
    ADD_CHANNEL_ID = State()
    ADD_CHANNEL_NAME = State()
    ADD_CHANNEL_LINK = State()
    MANAGE_ADDRESSES = State()
    ADD_ADDRESS_COUNTRY = State()
    ADD_ADDRESS_CITY = State()
    ADD_ADDRESS_DESTINATION = State()
    ADD_ADDRESS_FULL = State()
    EDIT_ADDRESS_DESTINATION = State()


def is_superadmin(user):
    # Numeric ID is the source of truth; username match is only a legacy
    # fallback for setups where SUPERADMIN_ID is not configured yet.
    if SUPERADMIN_ID is not None:
        return user.id == SUPERADMIN_ID
    return user.username == SUPERADMIN_USERNAME

async def check_admin(user_id, user=None):
    if user and is_superadmin(user):
        return True
    return await is_admin(user_id)


@router.message.middleware()
async def admin_only_middleware(handler, event, data):
    """Every message to the admin bot must come from an admin."""
    user = event.from_user
    if not user or not await check_admin(user.id, user):
        await event.answer("Шумо ҳуқуқи админ надоред. (У вас нет прав администратора).")
        return None
    return await handler(event, data)


@dp.errors()
async def on_error(event: ErrorEvent):
    logging.exception(
        "Unhandled error while processing update %s",
        event.update.update_id, exc_info=event.exception
    )
    message = event.update.message
    if message:
        try:
            await message.answer(f"⚠️ Хатогии техникӣ: {type(event.exception).__name__}. Лутфан /start пахш кунед.")
        except Exception:
            pass
    if SUPERADMIN_ID:
        try:
            await admin_bot.send_message(
                SUPERADMIN_ID,
                f"⚠️ Хатогӣ дар боти админ:\n{type(event.exception).__name__}: {event.exception}"
            )
        except Exception:
            pass
    return True


async def send_with_retry(coro_factory):
    """Run a Telegram send, waiting out one flood-control window if needed."""
    try:
        return await coro_factory()
    except TelegramRetryAfter as e:
        logging.warning(f"Flood control: sleeping {e.retry_after}s")
        await asyncio.sleep(e.retry_after + 1)
        return await coro_factory()


def get_admin_keyboard(user=None):
    buttons = [
        [KeyboardButton(text="👤 Муштариён"), KeyboardButton(text="📦 Тағйири Ҳолати Бор")],
        [KeyboardButton(text="📨 Хабар фиристодан"), KeyboardButton(text="📊 Омор")],
        [KeyboardButton(text="💰 Нархнома"), KeyboardButton(text="📢 Каналҳои ҳатмӣ")],
        [KeyboardButton(text="📝 Идоракунии суроғаҳо"), KeyboardButton(text="📞 Тамосҳо")]
    ]
    if user and is_superadmin(user):
        buttons.append([KeyboardButton(text="🔐 Маъмурият")])
    return ReplyKeyboardMarkup(keyboard=buttons, resize_keyboard=True)

def get_customers_keyboard():
    return ReplyKeyboardMarkup(keyboard=[
        [KeyboardButton(text="🔍 Ҷустуҷӯи муштарӣ"), KeyboardButton(text="📥 Боргирии рӯйхат")],
        [KeyboardButton(text="⬅️ Ба ақиб")]
    ], resize_keyboard=True)


# --- Shared view renderers (used from several states) ---

async def show_admins_view(message: Message):
    admins = await get_all_admins()
    msg = "🔐 <b>Маъмурият (Управление админами)</b>\n\nРӯйхати маъмурон:\n"
    keyboard_btns = []
    for admin in admins:
        username = admin['username'] or ''
        msg += f"• {esc(username)} ({admin['telegram_id']})\n"
        btn_text = f"❌ Ҳазфи {username} ({admin['telegram_id']})" if username else f"❌ Ҳазфи ({admin['telegram_id']})"
        keyboard_btns.append([KeyboardButton(text=btn_text)])
    keyboard_btns.append([KeyboardButton(text="➕ Иловаи маъмур")])
    keyboard_btns.append([KeyboardButton(text="⬅️ Ба ақиб")])
    await message.answer(msg, parse_mode='HTML', reply_markup=ReplyKeyboardMarkup(keyboard=keyboard_btns, resize_keyboard=True))

async def show_channels_view(message: Message):
    channels = await get_mandatory_channels()
    msg = "📢 <b>Каналҳои ҳатмӣ барои обуна:</b>\n\n"
    keyboard_btns = []
    if channels:
        for ch in channels:
            msg += f"• {esc(ch['name'])} (ID: {ch['channel_id']})\n🔗 {esc(ch['invite_link'])}\n\n"
            keyboard_btns.append([KeyboardButton(text=f"❌ Ҳазфи канал {ch['channel_id']}")])
    else:
        msg += "Ягон канал илова нашудааст."
    keyboard_btns.append([KeyboardButton(text="➕ Иловаи канал")])
    keyboard_btns.append([KeyboardButton(text="⬅️ Ба ақиб")])
    await message.answer(msg, parse_mode='HTML', reply_markup=ReplyKeyboardMarkup(keyboard=keyboard_btns, resize_keyboard=True))

async def show_tiers_view(message: Message):
    tiers = await get_weight_tiers()
    msg = "⚖️ <b>Диапазонҳои нархи кг:</b>\n\n"
    keyboard_btns = []
    if tiers:
        for t in tiers:
            msg += f"🔸 {t['kg_from']}-{t['kg_to']} кг → <b>{t['price_per_kg']} $/кг</b>\n"
            keyboard_btns.append([KeyboardButton(text=f"❌ Ҳазфи #{t['id']}: {t['kg_from']}-{t['kg_to']}кг")])
    else:
        msg += "<i>Диапазон илова нашудааст.</i>"
    msg += "\n\n➕ Барои иловаи диапазон ворид кунед:\n<code>аз_кг то_кг нарх</code>\nМисол: <code>1 10 2.2</code>"
    keyboard_btns.append([KeyboardButton(text="⬅️ Ба ақиб")])
    await message.answer(msg, parse_mode='HTML', reply_markup=ReplyKeyboardMarkup(keyboard=keyboard_btns, resize_keyboard=True))

async def show_prices_view(message: Message):
    price_kg = await get_setting('price_per_kg', '?')
    price_cube = await get_setting('price_per_cube', '?')
    msg = (
        f"💰 <b>Нархномаи ҳозира:</b>\n\n"
        f"⚖️ Нархи 1 кг: <b>{esc(price_kg)} $</b>\n"
        f"📦 Нархи 1 м³ (Куб): <b>{esc(price_cube)} $</b>\n\n"
        f"Барои иваз кардан тугмаро пахш кунед:"
    )
    keyboard = ReplyKeyboardMarkup(keyboard=[
        [KeyboardButton(text="✏️ Тағйири нархи Кг"), KeyboardButton(text="✏️ Тағйири нархи Куб")],
        [KeyboardButton(text="⚖️ Диапазонҳои нархи кг")],
        [KeyboardButton(text="⬅️ Ба ақиб")]
    ], resize_keyboard=True)
    await message.answer(msg, parse_mode='HTML', reply_markup=keyboard)

async def show_contacts_view(message: Message):
    support_phone = await get_setting('support_phone', '?')
    support_telegram = await get_setting('support_telegram', '?')
    msg = (
        f"📞 <b>Тамосҳо барои муштариён:</b>\n\n"
        f"📱 Телефон: <b>{esc(support_phone)}</b>\n"
        f"💬 Telegram: <b>{esc(support_telegram)}</b>\n\n"
        f"Барои иваз кардан интихоб кунед:"
    )
    keyboard = ReplyKeyboardMarkup(keyboard=[
        [KeyboardButton(text="✏️ Тағйири Телефон"), KeyboardButton(text="✏️ Тағйири Telegram")],
        [KeyboardButton(text="⬅️ Ба ақиб")]
    ], resize_keyboard=True)
    await message.answer(msg, parse_mode='HTML', reply_markup=keyboard)


@router.message(CommandStart())
async def start_cmd(message: Message, state: FSMContext):
    user = message.from_user
    await message.answer(
        f"Хуш омадед, Маъмур {user.first_name}!\n\nМақсади худро интихоб кунед:",
        reply_markup=get_admin_keyboard(user)
    )
    await state.set_state(AdminStates.MAIN_MENU)

@router.message(AdminStates.MAIN_MENU, F.text)
async def main_menu_handler(message: Message, state: FSMContext):
    text = message.text

    if "Муштариён" in text:
        await message.answer("Лутфан аз тугмаҳои зер интихоб кунед:", reply_markup=get_customers_keyboard())
        await state.set_state(AdminStates.SEARCH_CUSTOMER)

    elif "Тағйири Ҳолати Бор" in text:
        await message.answer(
            "Лутфан трек-кодро дохил кунед:\n\nШумо метавонед якчанд трек-кодро бо фосила (пробел) ворид кунед.",
            reply_markup=BACK_KB
        )
        await state.set_state(AdminStates.EDIT_TRACKING)

    elif "Хабар фиристодан" in text:
        await message.answer(
            "Тексти хабари худро, ки мехоҳед ба ҳама фиристед, ворид кунед:",
            reply_markup=BACK_KB
        )
        await state.set_state(AdminStates.BROADCAST_MESSAGE)

    elif "Омор" in text:
        conn = await get_db_connection()
        cursor = await conn.cursor()
        await cursor.execute("SELECT COUNT(*) FROM users")
        row1 = await cursor.fetchone()
        total_users = row1[0] if row1 else 0
        await cursor.execute("SELECT COUNT(*) FROM tracking_codes")
        row2 = await cursor.fetchone()
        total_codes = row2[0] if row2 else 0
        msg = f"📊 <b>Омори умумии бот:</b>\n\nМуштариён: {total_users}\nТрек-кодҳо: {total_codes}"
        await message.answer(msg, parse_mode='HTML')

    elif "Нархнома" in text:
        await show_prices_view(message)
        await state.set_state(AdminStates.SET_PRICE_KG)

    elif "Тамосҳо" in text:
        await show_contacts_view(message)
        await state.set_state(AdminStates.SET_SUPPORT_PHONE)

    elif "Каналҳои ҳатмӣ" in text:
        await show_channels_view(message)
        await state.set_state(AdminStates.MANAGE_CHANNELS)

    elif "Идоракунии суроғаҳо" in text:
        addresses = await get_addresses()
        msg = "📝 <b>Суроғаҳои интиқол (Адреса складов)</b>\n\n"
        keyboard_btns = []
        if addresses:
            for addr in addresses:
                title = f"{esc(addr['country'])} - {esc(addr['city'])}"
                if addr['country'] == "Китай":
                    title += f" → {esc(addr['destination_city'])}" if addr['destination_city'] else " → ⚠️ шаҳри мақсад таъин нашудааст"
                msg += f"📍 <b>{title}</b>\n<code>{esc(addr['full_address'])}</code>\n\n"
                keyboard_btns.append([KeyboardButton(text=f"❌ Ҳазфи суроға {addr['id']}")])
                if addr['country'] == "Китай" and not addr['destination_city']:
                    keyboard_btns.append([KeyboardButton(text=f"✏️ Таъини шаҳр {addr['id']}")])
        else:
            msg += "Ягон суроға илова нашудааст.\n"

        keyboard_btns.append([KeyboardButton(text="➕ Иловаи суроға")])
        keyboard_btns.append([KeyboardButton(text="⬅️ Ба ақиб")])

        await message.answer(msg, parse_mode='HTML', reply_markup=ReplyKeyboardMarkup(keyboard=keyboard_btns, resize_keyboard=True))
        await state.set_state(AdminStates.MANAGE_ADDRESSES)

    elif "Маъмурият" in text and is_superadmin(message.from_user):
        await show_admins_view(message)
        await state.set_state(AdminStates.MANAGE_ADMINS)

    elif "Ба ақиб" in text:
        await message.answer("Менюи асосӣ", reply_markup=get_admin_keyboard(message.from_user))

    else:
        await message.answer("Лутфан аз тугмаҳои поён интихоб кунед.")


@router.message(AdminStates.SEARCH_CUSTOMER, F.text)
async def search_customer_handler(message: Message, state: FSMContext):
    text = message.text
    if "Ба ақиб" in text:
        await message.answer("Менюи асосӣ", reply_markup=get_admin_keyboard(message.from_user))
        await state.set_state(AdminStates.MAIN_MENU)
        return

    if "Ҷустуҷӯи муштарӣ" in text:
        await message.answer(
            "Лутфан коди муштарӣ (масалан: VT-1005) ё рақами телефонашро ворид кунед:",
            reply_markup=BACK_KB
        )
        return

    if "Боргирии рӯйхат" in text:
        conn = await get_db_connection()
        cursor = await conn.cursor()
        await cursor.execute('''
            SELECT u.user_code, u.name, u.phone, u.language,
                   COUNT(t.id) as total_packages
            FROM users u
            LEFT JOIN tracking_codes t ON u.telegram_id = t.user_id
            GROUP BY u.telegram_id
        ''')
        users_data = await cursor.fetchall()

        output = io.StringIO()
        writer = csv.writer(output, delimiter=';')
        writer.writerow(['Коди Муштарӣ', 'Номи пурра', 'Телефон', 'Забон', 'Шумораи борҳо'])

        for user in users_data:
            writer.writerow([user['user_code'], user['name'], user['phone'], user['language'], user['total_packages']])

        csv_bytes = output.getvalue().encode('utf-8-sig')
        doc = BufferedInputFile(csv_bytes, filename="Муштариён_CARGO.csv")

        await message.answer_document(
            document=doc,
            caption="📥 Рӯйхати ҳамаи муштариён гирифта шуд.\nАгар бо телефон бошед, барномаи Excel-ро барои кушодан истифода баред.",
            reply_markup=get_customers_keyboard()
        )
        return

    conn = await get_db_connection()
    cursor = await conn.cursor()
    like_pattern = "%" + text.replace("\\", "\\\\").replace("%", r"\%").replace("_", r"\_") + "%"
    await cursor.execute(
        r"SELECT * FROM users WHERE user_code = ? OR phone LIKE ? ESCAPE '\'",
        (text, like_pattern)
    )
    user = await cursor.fetchone()

    if user:
        await cursor.execute("SELECT id, tracking_code, status FROM tracking_codes WHERE user_id = ?", (user['telegram_id'],))
        codes = await cursor.fetchall()
        codes_count = len(codes)

        msg = (f"👤 <b>Маълумоти Муштарӣ:</b>\n\n"
               f"Код: {esc(user['user_code'])}\n"
               f"Ном: {esc(user['name'])}\n"
               f"Телефон: {esc(user['phone'])}\n"
               f"Шумораи борҳо: {codes_count}")

        if codes_count > 0:
            output = io.StringIO()
            writer = csv.writer(output, delimiter=';')
            writer.writerow(['Трек-код', 'Ҳолат (Статус)'])

            lang = user['language'] if user['language'] else 'ru'
            status_order = {'pending': 1, 'in_china': 2, 'in_transit': 3, 'arrived': 4, 'delivered': 5}
            sorted_codes = sorted(codes, key=lambda x: status_order.get(get_internal_status(x['status']), 99))

            for code_row in sorted_codes:
                internal_status = get_internal_status(code_row['status'])
                display_status = get_display_status(internal_status, lang)
                writer.writerow([code_row['tracking_code'], display_status])

            csv_bytes = output.getvalue().encode('utf-8-sig')
            doc = BufferedInputFile(csv_bytes, filename=f"Трек_кодҳо_{user['user_code']}.csv")

            await message.answer_document(document=doc, caption=msg, parse_mode='HTML')
        else:
            await message.answer(msg, parse_mode='HTML')
    else:
        await message.answer("Муштарӣ ёфт нашуд. Шумо метавонед боз рақами дигареро кобед ё ба ақиб баргардед:")

@router.message(AdminStates.EDIT_TRACKING, F.text)
async def edit_tracking_handler(message: Message, state: FSMContext):
    text = message.text
    if "Ба ақиб" in text:
        await message.answer("Менюи асосӣ", reply_markup=get_admin_keyboard(message.from_user))
        await state.set_state(AdminStates.MAIN_MENU)
        return

    codes = re.split(r'[\n\s]+', text.strip())
    codes = [c for c in codes if c]

    if not codes:
        await message.answer("Трек-код ворид накардед.")
        return

    conn = await get_db_connection()
    cursor = await conn.cursor()

    statuses = set()
    found_codes = []
    newly_added = []

    for code in codes:
        await cursor.execute("SELECT status FROM tracking_codes WHERE tracking_code = ?", (code,))
        row = await cursor.fetchone()
        if row:
            statuses.add(get_internal_status(row['status']))
            found_codes.append(code)
        else:
            await cursor.execute("INSERT OR IGNORE INTO tracking_codes (user_id, tracking_code, status) VALUES (?, ?, ?)", (0, code, "pending"))
            newly_added.append(code)
            found_codes.append(code)
            statuses.add('pending')

    await conn.commit()

    if newly_added and len(newly_added) == len(found_codes):
        codes_list = "\n".join(f"🔸 {c}" for c in newly_added)
        await message.answer(
            f"✅ {len(newly_added)} трек-код бо муваффақият илова шуд:\n\n{codes_list}\n\n"
            f"Акнун трек-кодеро ворид кунед, ки мехоҳед ҳолатро иваз кунед:",
            reply_markup=BACK_KB
        )
        return

    if not found_codes:
        await message.answer("Ягон трек-код ёфт нашуд.")
        return

    if len(statuses) > 1:
        await message.answer("Хатогӣ: Трек-кодҳои воридшуда ҳолатҳои (статусҳои) гуногун доранд интихоб кунед танҳо трек-кодҳоеро, ки як ҳолат доранд! (Трек-кодҳои нав чун 'Қабул нашудааст' илова мешаванд).")
        return

    current_status = statuses.pop()
    next_options = {
        'pending': "🇨🇳 Дар анбори Чин",
        'in_china': "🚚 Дар роҳ ба Тоҷикистон",
        'in_transit': "🏢 Расид (Боратонро омада гиред)",
        'arrived': "✅ Бор супорида шуд"
    }

    if current_status == 'delivered':
        await message.answer("Ин трек-кодҳо аллакай ба муштарӣ расонида шудаанд ва ҳолати оянда надоранд.", reply_markup=get_admin_keyboard(message.from_user))
        await state.set_state(AdminStates.MAIN_MENU)
        return

    if current_status not in next_options:
        await message.answer(f"Ҳолати номаълум: {current_status}")
        return

    next_status_text = next_options[current_status]
    await state.update_data(edit_codes=found_codes)

    newly_note = f"\n\n⚠️ ({len(newly_added)} код нав илова шуд)" if newly_added else ""
    keyboard = ReplyKeyboardMarkup(keyboard=[[KeyboardButton(text=next_status_text)], [KeyboardButton(text="⬅️ Бекор кардан")]], resize_keyboard=True)

    await message.answer(
        f"Шумо {len(found_codes)} трек-кодро бо ҳолати якхела интихоб кардед.{newly_note}\n\nҲолати ояндаи ин борҳо ин аст:",
        reply_markup=keyboard
    )
    await state.set_state(AdminStates.EDIT_TRACKING_STATUS)


@router.message(AdminStates.EDIT_TRACKING_STATUS, F.text)
async def set_tracking_status_handler(message: Message, state: FSMContext):
    text = message.text
    data = await state.get_data()
    codes = data.get('edit_codes', [])

    if "Бекор кардан" in text or "Ба ақиб" in text:
        await message.answer("Амалиёт бекор шуд.", reply_markup=get_admin_keyboard(message.from_user))
        await state.set_state(AdminStates.MAIN_MENU)
        return

    status_map = {
        "🇨🇳 Дар анбори Чин": "in_china",
        "🚚 Дар роҳ ба Тоҷикистон": "in_transit",
        "🏢 Расид (Боратонро омада гиред)": "arrived",
        "✅ Бор супорида шуд": "delivered"
    }

    if text not in status_map:
        await message.answer("Лутфан аз тугмаҳои поён интихоб кунед.")
        return

    new_status = status_map[text]
    conn = await get_db_connection()
    cursor = await conn.cursor()

    updated_count = 0
    error_messages = []
    notifications = []  # (chat_id, text) — sent only after the commit succeeds

    for code in codes:
        await cursor.execute("SELECT id, user_id, status FROM tracking_codes WHERE tracking_code = ?", (code,))
        row = await cursor.fetchone()
        if not row:
            error_messages.append(f"❌ {code}: Трек-код дар система ёфт нашуд!")
            continue

        current_status = get_internal_status(row['status'])

        if new_status == 'in_china' and current_status != 'pending':
            error_messages.append(f"❌ {code}: Статуси 'Дар Чин' танҳо баъд аз 'Қабул нашудааст' мумкин аст!")
            continue
        if new_status == 'in_transit' and current_status != 'in_china':
            error_messages.append(f"❌ {code}: Статуси 'Дар роҳ' танҳо баъд аз 'Дар Чин' мумкин аст!")
            continue
        if new_status == 'arrived' and current_status != 'in_transit':
            error_messages.append(f"❌ {code}: Статуси 'Расид' танҳо баъд аз 'Дар роҳ' мумкин аст!")
            continue
        if new_status == 'delivered' and current_status != 'arrived':
            error_messages.append(f"❌ {code}: Статуси 'Бор супорида шуд' танҳо баъд аз 'Расид' мумкин аст!")
            continue
        if current_status == new_status:
            error_messages.append(f"⚠️ {code}: Аллакай дар ин ҳолат аст.")
            continue

        await cursor.execute("UPDATE tracking_codes SET status = ? WHERE tracking_code = ?", (new_status, code))
        updated_count += 1

        if row['user_id'] != 0:
            await cursor.execute("SELECT language FROM users WHERE telegram_id = ?", (row['user_id'],))
            user_row = await cursor.fetchone()
            lang = user_row['language'] if user_row and user_row['language'] else 'ru'

            display_status = get_display_status(new_status, lang)
            if lang == 'tj':
                msg_text = f"📦 Ҳолати бори шумо (Трек-код: {code}) ба '{display_status}' иваз шуд!"
            else:
                msg_text = f"📦 Статус вашего груза (Трек-код: {code}) изменен на '{display_status}'!"
            notifications.append((row['user_id'], msg_text))

    await conn.commit()

    for chat_id, msg_text in notifications:
        try:
            await send_with_retry(lambda cid=chat_id, t=msg_text: user_bot.send_message(chat_id=cid, text=t))
        except Exception as e:
            logging.error(f"Failed to send status update to {chat_id}: {e}")
        await asyncio.sleep(BROADCAST_DELAY)

    final_msg = f"Ҳолати {updated_count} трек-код иваз шуд ва ба муштариён хабар фиристода шуд!"
    if error_messages:
        final_msg += "\n\nХатогиҳо:\n" + "\n".join(error_messages)

    await message.answer(final_msg, reply_markup=get_admin_keyboard(message.from_user))
    await state.set_state(AdminStates.MAIN_MENU)


@router.message(AdminStates.SET_PRICE_KG, F.text)
async def set_price_kg_handler(message: Message, state: FSMContext):
    text = message.text
    if "Ба ақиб" in text:
        await message.answer("Менюи асосӣ", reply_markup=get_admin_keyboard(message.from_user))
        await state.set_state(AdminStates.MAIN_MENU)
        return

    if "Тағйири нархи Кг" in text:
        current = await get_setting('price_per_kg', '?')
        await message.answer(
            f"⚖️ Нархи ҳозираи 1 кг: <b>{esc(current)} $</b>\n\nНархи нав (бо доллар) ворид кунед:",
            parse_mode='HTML',
            reply_markup=BACK_KB
        )
        await state.update_data(setting_price_type='kg')
        await state.set_state(AdminStates.SET_PRICE_CUBE)
        return

    if "Тағйири нархи Куб" in text:
        current = await get_setting('price_per_cube', '?')
        await message.answer(
            f"📦 Нархи ҳозираи 1 м³ (Куб): <b>{esc(current)} $</b>\n\nНархи нав (бо доллар) ворид кунед:",
            parse_mode='HTML',
            reply_markup=BACK_KB
        )
        await state.update_data(setting_price_type='cube')
        await state.set_state(AdminStates.SET_PRICE_CUBE)
        return

    if "Диапазонҳои нархи кг" in text:
        await state.set_state(AdminStates.MANAGE_KG_TIERS)
        await show_tiers_view(message)
        return

    await show_prices_view(message)

@router.message(AdminStates.SET_PRICE_CUBE, F.text)
async def set_price_value_handler(message: Message, state: FSMContext):
    text = message.text
    if "Ба ақиб" in text:
        await show_prices_view(message)
        await state.set_state(AdminStates.SET_PRICE_KG)
        return

    try:
        new_price = float(text.replace(',', '.'))
        if new_price <= 0: raise ValueError("Price must be positive")
        data = await state.get_data()
        price_type = data.get('setting_price_type', 'kg')

        if price_type == 'kg':
            await set_setting('price_per_kg', new_price)
            await message.answer(f"✅ Нархи 1 кг иваз шуд: <b>{new_price} $</b>", parse_mode='HTML', reply_markup=get_admin_keyboard(message.from_user))
        else:
            await set_setting('price_per_cube', new_price)
            await message.answer(f"✅ Нархи 1 м³ (Куб) иваз шуд: <b>{new_price} $</b>", parse_mode='HTML', reply_markup=get_admin_keyboard(message.from_user))
        await state.set_state(AdminStates.MAIN_MENU)
    except ValueError:
        await message.answer("❌ Рақами нодуруст! Лутфан рақами мусбат ворид кунед (масалан: 3.5):")

@router.message(AdminStates.SET_SUPPORT_PHONE, F.text)
async def set_support_phone_handler(message: Message, state: FSMContext):
    text = message.text
    if "Ба ақиб" in text:
        await message.answer("Менюи асосӣ", reply_markup=get_admin_keyboard(message.from_user))
        await state.set_state(AdminStates.MAIN_MENU)
        return

    if "Тағйири Телефон" in text:
        current = await get_setting('support_phone', '?')
        await message.answer(
            f"📱 Телефони ҳозира: <b>{esc(current)}</b>\n\nРақами навро ворид кунед:",
            parse_mode='HTML',
            reply_markup=BACK_KB
        )
        await state.update_data(setting_contact_type='phone')
        await state.set_state(AdminStates.SET_SUPPORT_TELEGRAM)
        return

    if "Тағйири Telegram" in text:
        current = await get_setting('support_telegram', '?')
        await message.answer(
            f"💬 Telegram-и ҳозира: <b>{esc(current)}</b>\n\nРақами нав ё юзернеймро ворид кунед:",
            parse_mode='HTML',
            reply_markup=BACK_KB
        )
        await state.update_data(setting_contact_type='telegram')
        await state.set_state(AdminStates.SET_SUPPORT_TELEGRAM)
        return

    await show_contacts_view(message)

@router.message(AdminStates.SET_SUPPORT_TELEGRAM, F.text)
async def set_contact_value_handler(message: Message, state: FSMContext):
    text = message.text
    if "Ба ақиб" in text:
        await show_contacts_view(message)
        await state.set_state(AdminStates.SET_SUPPORT_PHONE)
        return

    data = await state.get_data()
    contact_type = data.get('setting_contact_type', 'phone')

    if contact_type == 'phone':
        await set_setting('support_phone', text)
        await message.answer(f"✅ Рақами телефон иваз шуд: <b>{esc(text)}</b>", parse_mode='HTML', reply_markup=get_admin_keyboard(message.from_user))
    else:
        await set_setting('support_telegram', text)
        await message.answer(f"✅ Адреси Telegram иваз шуд: <b>{esc(text)}</b>", parse_mode='HTML', reply_markup=get_admin_keyboard(message.from_user))

    await state.set_state(AdminStates.MAIN_MENU)

@router.message(AdminStates.BROADCAST_MESSAGE, F.content_type.in_({'text', 'photo', 'video', 'document'}))
async def broadcast_message_handler(message: Message, state: FSMContext):
    if message.text and "Ба ақиб" in message.text:
        await message.answer("Менюи асосӣ", reply_markup=get_admin_keyboard(message.from_user))
        await state.set_state(AdminStates.MAIN_MENU)
        return

    conn = await get_db_connection()
    cursor = await conn.cursor()
    await cursor.execute("SELECT telegram_id, name, user_code FROM users")
    users = await cursor.fetchall()

    if not users:
        await message.answer("⚠️ Базаи маълумот холӣ аст. Ягон муштарӣ сабти ном нашудааст.", reply_markup=get_admin_keyboard(message.from_user))
        await state.set_state(AdminStates.MAIN_MENU)
        return

    caption = message.caption or ""
    announcement_prefix = "📢 ЭЪЛОН"

    media_bytes = None
    media_type = 'text'
    filename = "media.bin"

    # Note: file_id is bot-scoped, so admin-bot file_ids can't be reused by the
    # user bot. We download once, upload once via the user bot, then reuse the
    # user-bot file_id for everyone else.
    if message.photo:
        media_type = 'photo'
        file_io = io.BytesIO()
        await admin_bot.download(message.photo[-1], destination=file_io)
        media_bytes = file_io.getvalue()
        filename = "media.jpg"
    elif message.video:
        media_type = 'video'
        file_io = io.BytesIO()
        await admin_bot.download(message.video, destination=file_io)
        media_bytes = file_io.getvalue()
        filename = "media.mp4"
    elif message.document:
        media_type = 'document'
        file_io = io.BytesIO()
        await admin_bot.download(message.document, destination=file_io)
        media_bytes = file_io.getvalue()
        filename = message.document.file_name or "document.bin"

    await message.answer(f"Рассылка оғоз шуд... ({len(users)} муштарӣ)\nИн метавонад чанд вақтро гирад.")

    caption_text = f"{announcement_prefix}\n\n{caption}" if caption else announcement_prefix
    sent_count = 0
    failed_count = 0
    successful_users = []
    media_file_id = None

    for user in users:
        chat_id = user['telegram_id']
        try:
            if media_type == 'text':
                announcement_text = f"{announcement_prefix}\n\n{message.text}"
                await send_with_retry(lambda cid=chat_id, t=announcement_text: user_bot.send_message(chat_id=cid, text=t))
            else:
                media = media_file_id if media_file_id else BufferedInputFile(media_bytes, filename=filename)
                if media_type == 'photo':
                    result = await send_with_retry(lambda cid=chat_id, m=media: user_bot.send_photo(chat_id=cid, photo=m, caption=caption_text))
                    if media_file_id is None:
                        media_file_id = result.photo[-1].file_id
                elif media_type == 'video':
                    result = await send_with_retry(lambda cid=chat_id, m=media: user_bot.send_video(chat_id=cid, video=m, caption=caption_text))
                    if media_file_id is None:
                        media_file_id = result.video.file_id
                else:
                    result = await send_with_retry(lambda cid=chat_id, m=media: user_bot.send_document(chat_id=cid, document=m, caption=caption_text))
                    if media_file_id is None:
                        media_file_id = result.document.file_id

            sent_count += 1
            successful_users.append({'name': user['name'] or 'Номаълум', 'user_code': user['user_code'] or 'Бе код'})
        except Exception as e:
            failed_count += 1
            logging.error(f"Failed to send to {chat_id}: {e}")

        await asyncio.sleep(BROADCAST_DELAY)

    result_msg = f"✅ Рассылка ба анҷом расид!\n\nФиристода шуд: {sent_count} муштарӣ"
    if failed_count > 0: result_msg += f"\n❌ Нафиристода шуд: {failed_count} (шояд бот блок карда шудааст)"
    await message.answer(result_msg, reply_markup=get_admin_keyboard(message.from_user))
    await state.set_state(AdminStates.MAIN_MENU)

    if successful_users:
        output = io.StringIO()
        writer = csv.writer(output, delimiter=';')
        writer.writerow(['Номи пурра', 'Коди Муштарӣ'])
        for su in successful_users: writer.writerow([su['name'], su['user_code']])
        csv_bytes = output.getvalue().encode('utf-8-sig')
        doc = BufferedInputFile(csv_bytes, filename="Successful_Broadcast.csv")
        await message.answer_document(document=doc)

@router.message(AdminStates.MANAGE_ADMINS, F.text)
async def manage_admins_handler(message: Message, state: FSMContext):
    text = message.text
    user = message.from_user
    if not is_superadmin(user):
        await message.answer("Шумо ҳуқуқи ин амалро надоред.")
        await state.set_state(AdminStates.MAIN_MENU)
        return

    if "Ба ақиб" in text:
        await message.answer("Менюи асосӣ", reply_markup=get_admin_keyboard(user))
        await state.set_state(AdminStates.MAIN_MENU)
        return

    if "Иловаи маъмур" in text:
        await message.answer("Лутфан Telegram ID-и маъмури навро ворид кунед (ва ихтиёрӣ Юзернейм):\n\nФормат: <code>ID</code> ё <code>ID Username</code>", parse_mode='HTML', reply_markup=BACK_KB)
        await state.set_state(AdminStates.ADD_ADMIN)
        return

    if text.startswith("❌ Ҳазфи"):
        match = re.search(r'\((\d+)\)', text)
        if match:
            admin_id = int(match.group(1))
            await remove_admin(admin_id)
            await message.answer(f"✅ Маъмур (ID: {admin_id}) ҳазф шуд.")
            await show_admins_view(message)

@router.message(AdminStates.ADD_ADMIN, F.text)
async def add_admin_handler(message: Message, state: FSMContext):
    text = message.text
    if not is_superadmin(message.from_user):
        await message.answer("Шумо ҳуқуқи ин амалро надоред.")
        await state.set_state(AdminStates.MAIN_MENU)
        return

    if "Ба ақиб" in text:
        await show_admins_view(message)
        await state.set_state(AdminStates.MANAGE_ADMINS)
        return

    parts = text.split()
    try:
        admin_id = int(parts[0])
        username = parts[1] if len(parts) > 1 else "NoUsername"
        await add_admin(admin_id, username)
        await message.answer(f"✅ Маъмури нав илова шуд: {username} ({admin_id})")
        await show_admins_view(message)
        await state.set_state(AdminStates.MANAGE_ADMINS)
    except (ValueError, IndexError):
        await message.answer("❌ Хатогӣ: Лутфан ID-ро дуруст ворид кунед.")

@router.message(AdminStates.MANAGE_CHANNELS, F.text)
async def manage_channels_handler(message: Message, state: FSMContext):
    text = message.text
    if "Ба ақиб" in text:
        await message.answer("Менюи асосӣ", reply_markup=get_admin_keyboard(message.from_user))
        await state.set_state(AdminStates.MAIN_MENU)
        return

    if "➕ Иловаи канал" in text:
        await message.answer("Лутфан ID-и каналро ворид кунед (масалан: -1001234567890):", reply_markup=BACK_KB)
        await state.set_state(AdminStates.ADD_CHANNEL_ID)
        return

    if text.startswith("❌ Ҳазфи канал"):
        try:
            channel_id = int(text.split()[-1])
        except ValueError:
            await message.answer("❌ ID-и канал нодуруст аст.")
            return
        await remove_mandatory_channel(channel_id)
        await message.answer(f"✅ Канал (ID: {channel_id}) ҳазф шуд.")
        await show_channels_view(message)

@router.message(AdminStates.ADD_CHANNEL_ID, F.text)
async def add_channel_id_handler(message: Message, state: FSMContext):
    text = message.text
    if "Ба ақиб" in text:
        await state.set_state(AdminStates.MANAGE_CHANNELS)
        await show_channels_view(message)
        return

    try:
        channel_id = int(text)
        await state.update_data(new_channel_id=channel_id)
        await message.answer("Лутфан номи каналро ворид кунед (барои нишон додан ба муштарӣ):")
        await state.set_state(AdminStates.ADD_CHANNEL_NAME)
    except ValueError:
        await message.answer("❌ ID-и нодуруст. Лутфан танҳо рақам ворид кунед.")

@router.message(AdminStates.ADD_CHANNEL_NAME, F.text)
async def add_channel_name_handler(message: Message, state: FSMContext):
    text = message.text
    if "Ба ақиб" in text:
        await state.set_state(AdminStates.MANAGE_CHANNELS)
        await show_channels_view(message)
        return

    await state.update_data(new_channel_name=text)
    await message.answer("Лутфан истиноди (ссылка) даъватии каналро ворид кунед:")
    await state.set_state(AdminStates.ADD_CHANNEL_LINK)

@router.message(AdminStates.ADD_CHANNEL_LINK, F.text)
async def add_channel_link_handler(message: Message, state: FSMContext):
    text = message.text
    if "Ба ақиб" in text:
        await state.set_state(AdminStates.MANAGE_CHANNELS)
        await show_channels_view(message)
        return

    data = await state.get_data()
    channel_id = data.get('new_channel_id')
    name = data.get('new_channel_name')

    await add_mandatory_channel(channel_id, name, text)
    await message.answer(f"✅ Канали '{name}' бо муваффақият илова шуд.")
    await state.set_state(AdminStates.MANAGE_CHANNELS)
    await show_channels_view(message)

@router.message(AdminStates.MANAGE_ADDRESSES, F.text)
async def manage_addresses_handler(message: Message, state: FSMContext):
    text = message.text
    if "Ба ақиб" in text:
        await message.answer("Менюи асосӣ", reply_markup=get_admin_keyboard(message.from_user))
        await state.set_state(AdminStates.MAIN_MENU)
        return

    if "➕ Иловаи суроға" in text:
        keyboard = ReplyKeyboardMarkup(keyboard=[[KeyboardButton(text="Хитой"), KeyboardButton(text="Тоҷикистон")], [KeyboardButton(text="⬅️ Ба ақиб")]], resize_keyboard=True)
        await message.answer("Лутфан кишварро интихоб кунед:", reply_markup=keyboard)
        await state.set_state(AdminStates.ADD_ADDRESS_COUNTRY)
        return

    if text.startswith("❌ Ҳазфи суроға"):
        try:
            addr_id = int(text.split()[-1])
            await delete_address(addr_id)
            await message.answer("✅ Суроға ҳазф шуд.")
        except ValueError:
            await message.answer("Хатогӣ ҳангоми ҳазф.")

        await message.answer("Менюи асосӣ", reply_markup=get_admin_keyboard(message.from_user))
        await state.set_state(AdminStates.MAIN_MENU)
        return

    if text.startswith("✏️ Таъини шаҳр"):
        try:
            addr_id = int(text.split()[-1])
        except ValueError:
            await message.answer("Хатогӣ.")
            return
        await state.update_data(edit_address_id=addr_id)
        cities = await get_china_destinations()
        keyboard = ReplyKeyboardMarkup(
            keyboard=[[KeyboardButton(text=c)] for c in cities] + [[KeyboardButton(text="⬅️ Ба ақиб")]],
            resize_keyboard=True
        )
        await message.answer(
            "Ин склад ба кадом шаҳри Тоҷикистон бор мефиристад? "
            "Аз рӯйхат интихоб кунед ё номи шаҳри навро нависед:",
            reply_markup=keyboard
        )
        await state.set_state(AdminStates.EDIT_ADDRESS_DESTINATION)

@router.message(AdminStates.ADD_ADDRESS_COUNTRY, F.text)
async def add_address_country_handler(message: Message, state: FSMContext):
    text = message.text
    if "Ба ақиб" in text:
        await message.answer("Менюи асосӣ", reply_markup=get_admin_keyboard(message.from_user))
        await state.set_state(AdminStates.MAIN_MENU)
        return

    if text in ["Хитой", "Тоҷикистон"]:
        await state.update_data(new_address_country="Китай" if text == "Хитой" else "Таджикистан")
        await message.answer("Лутфан номи шаҳрро дохил кунед (масалан: Гуанчжоу ё Душанбе):", reply_markup=BACK_KB)
        await state.set_state(AdminStates.ADD_ADDRESS_CITY)
    else:
        await message.answer("Лутфан аз тугмаҳои зер истифода баред.")

@router.message(AdminStates.ADD_ADDRESS_CITY, F.text)
async def add_address_city_handler(message: Message, state: FSMContext):
    text = message.text
    if "Ба ақиб" in text:
        await message.answer("Менюи асосӣ", reply_markup=get_admin_keyboard(message.from_user))
        await state.set_state(AdminStates.MAIN_MENU)
        return

    await state.update_data(new_address_city=text)

    data = await state.get_data()
    if data.get('new_address_country') == "Китай":
        cities = await get_china_destinations()
        keyboard = ReplyKeyboardMarkup(
            keyboard=[[KeyboardButton(text=c)] for c in cities] + [[KeyboardButton(text="⬅️ Ба ақиб")]],
            resize_keyboard=True
        )
        await message.answer(
            "Ин склад ба кадом шаҳри Тоҷикистон бор мефиристад? "
            "Аз рӯйхат интихоб кунед ё номи шаҳри навро нависед (масалан: Душанбе):",
            reply_markup=keyboard
        )
        await state.set_state(AdminStates.ADD_ADDRESS_DESTINATION)
    else:
        await message.answer(
            "Лутфан матни пурраи суроғаро дохил кунед:",
            reply_markup=BACK_KB
        )
        await state.set_state(AdminStates.ADD_ADDRESS_FULL)

@router.message(AdminStates.ADD_ADDRESS_DESTINATION, F.text)
async def add_address_destination_handler(message: Message, state: FSMContext):
    text = message.text
    if "Ба ақиб" in text:
        await message.answer("Менюи асосӣ", reply_markup=get_admin_keyboard(message.from_user))
        await state.set_state(AdminStates.MAIN_MENU)
        return

    await state.update_data(new_address_destination=text)
    await message.answer(
        "Лутфан матни пурраи суроғаро дохил кунед:\n\n"
        "Агар дар матн {code} ва {phone} нависед, ба ҷои онҳо "
        "коди муштарӣ ва телефонаш гузошта мешавад.",
        reply_markup=BACK_KB
    )
    await state.set_state(AdminStates.ADD_ADDRESS_FULL)

@router.message(AdminStates.ADD_ADDRESS_FULL, F.text)
async def add_address_full_handler(message: Message, state: FSMContext):
    text = message.text
    if "Ба ақиб" in text:
        await message.answer("Менюи асосӣ", reply_markup=get_admin_keyboard(message.from_user))
        await state.set_state(AdminStates.MAIN_MENU)
        return

    data = await state.get_data()
    country = data.get('new_address_country')
    city = data.get('new_address_city')
    destination_city = data.get('new_address_destination')

    await add_address(country, city, text, destination_city)

    await message.answer(f"✅ Суроға бо муваффақият илова шуд: {country}, {city}")
    await message.answer("Менюи асосӣ", reply_markup=get_admin_keyboard(message.from_user))
    await state.set_state(AdminStates.MAIN_MENU)

@router.message(AdminStates.EDIT_ADDRESS_DESTINATION, F.text)
async def edit_address_destination_handler(message: Message, state: FSMContext):
    text = message.text
    if "Ба ақиб" in text:
        await message.answer("Менюи асосӣ", reply_markup=get_admin_keyboard(message.from_user))
        await state.set_state(AdminStates.MAIN_MENU)
        return

    data = await state.get_data()
    addr_id = data.get('edit_address_id')
    if addr_id is None:
        await message.answer("Хатогӣ.")
        await message.answer("Менюи асосӣ", reply_markup=get_admin_keyboard(message.from_user))
        await state.set_state(AdminStates.MAIN_MENU)
        return

    await update_address_destination(addr_id, text)
    await message.answer(f"✅ Шаҳри мақсад таъин шуд: {esc(text)}", parse_mode='HTML')
    await message.answer("Менюи асосӣ", reply_markup=get_admin_keyboard(message.from_user))
    await state.set_state(AdminStates.MAIN_MENU)


@router.message(AdminStates.MANAGE_KG_TIERS, F.text)
async def manage_kg_tiers_handler(message: Message, state: FSMContext):
    text = message.text.strip()
    if "Ба ақиб" in text:
        await message.answer("Менюи асосӣ", reply_markup=get_admin_keyboard(message.from_user))
        await state.set_state(AdminStates.MAIN_MENU)
        return

    if text.startswith("❌ Ҳазфи #"):
        try:
            tier_id = int(text.split("#")[-1].split(":")[0].strip())
            await remove_weight_tier(tier_id)
            await message.answer("✅ Диапазон ҳазф шуд.")
        except ValueError:
            await message.answer("Хатогӣ ҳангоми ҳазф.")

    elif len(text.split()) == 3:
        try:
            parts = text.split()
            kg_from, kg_to, price = float(parts[0]), float(parts[1]), float(parts[2])
            error = await add_weight_tier(kg_from, kg_to, price)
            if error:
                await message.answer(f"<b>{esc(error)}</b>", parse_mode='HTML')
            else:
                await message.answer(
                    f"✅ Диапазон бо муваффақият илова шуд:\n<b>{kg_from}-{kg_to} кг → {price} $/кг</b>",
                    parse_mode='HTML'
                )
        except ValueError:
            await message.answer(
                "❌ Формат нодуруст!\n\nВорид кунед: <code>аз_кг то_кг нарх</code>\nМисол: <code>1 10 2.2</code>",
                parse_mode='HTML'
            )

    # Always refresh tiers list
    await show_tiers_view(message)


@router.message()
async def fallback_handler(message: Message, state: FSMContext):
    """Unknown state (e.g. after a restart) or non-text content."""
    current_state = await state.get_state()
    if current_state is None:
        await start_cmd(message, state)
    else:
        await message.answer("Лутфан аз тугмаҳои поён интихоб кунед ё /start пахш кунед.")


async def main():
    if SUPERADMIN_ID is None:
        logging.warning(
            "SUPERADMIN_ID is not set — falling back to username-based superadmin "
            "check, which is insecure. Set SUPERADMIN_ID in .env."
        )
    await init_db()
    dp.include_router(router)
    await admin_bot.set_my_commands([
        BotCommand(command="start", description="Менюи админ"),
    ])
    try:
        await dp.start_polling(admin_bot)
    finally:
        await user_bot.session.close()
        await close_db()

if __name__ == '__main__':
    try:
        asyncio.run(main())
    except KeyboardInterrupt:
        pass
    except Exception as e:
        logging.exception(f"Fatal error: {e}")
