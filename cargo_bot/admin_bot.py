import logging
from telegram import Update, ReplyKeyboardMarkup, KeyboardButton
from telegram.ext import ApplicationBuilder, CommandHandler, MessageHandler, filters, ContextTypes, ConversationHandler
from .config import ADMIN_BOT_TOKEN, ADMIN_IDS, SUPERADMIN_USERNAME
from .database import get_db_connection, init_db, get_setting, set_setting, is_admin, add_admin, remove_admin, get_all_admins, \
    add_mandatory_channel, remove_mandatory_channel, get_mandatory_channels
from .bot import get_display_status

# Enable logging
logging.basicConfig(format='%(asctime)s - %(name)s - %(levelname)s - %(message)s', level=logging.INFO)

# Selection states
MAIN_MENU, SEARCH_CUSTOMER, EDIT_TRACKING, BROADCAST_MESSAGE = range(4)
EDIT_TRACKING_STATUS = 4
SET_PRICE_KG = 5
SET_PRICE_CUBE = 6
IMPORT_TRACKING_EXCEL = 7
MANAGE_ADMINS = 8
ADD_ADMIN = 9
MANAGE_CHANNELS = 10
ADD_CHANNEL_ID = 11
ADD_CHANNEL_NAME = 12
ADD_CHANNEL_LINK = 13
MANAGE_ADDRESSES = 14
ADD_ADDRESS_COUNTRY = 15
ADD_ADDRESS_CITY = 16
ADD_ADDRESS_FULL = 17

def is_superadmin(user):
    return user.username == SUPERADMIN_USERNAME

def check_admin(user_id, user=None):
    if user and is_superadmin(user):
        return True
    return is_admin(user_id)

def get_admin_keyboard(user=None):
    buttons = [
        [KeyboardButton("👤 Муштариён"), KeyboardButton("📦 Тағйири Ҳолати Бор")],
        [KeyboardButton("📢 Хабар фиристодан"), KeyboardButton("📊 Омор")],
        [KeyboardButton("💰 Нархнома"), KeyboardButton("📂 Иловаи аз Excel")],
        [KeyboardButton("📢 Каналҳои ҳатмӣ"), KeyboardButton("📝 Идоракунии суроғаҳо")]
    ]
    if user and is_superadmin(user):
        buttons.append([KeyboardButton("🔐 Маъмурият")])
    return ReplyKeyboardMarkup(buttons, resize_keyboard=True)

def get_customers_keyboard():
    return ReplyKeyboardMarkup([
        [KeyboardButton("🔍 Ҷустуҷӯи муштарӣ"), KeyboardButton("📥 Боргирии рӯйхат")],
        [KeyboardButton("⬅️ Ба ақиб")]
    ], resize_keyboard=True)

async def start(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user = update.effective_user
    if not check_admin(user.id, user):
        await update.message.reply_text("Шумо ҳуқуқи админ надоред. (У вас нет прав администратора).")
        return ConversationHandler.END

    await update.message.reply_text(
        f"Хуш омадед, Маъмур {user.first_name}!\n\nМақсади худро интихоб кунед:",
        reply_markup=get_admin_keyboard(user)
    )
    return MAIN_MENU

async def main_menu_handler(update: Update, context: ContextTypes.DEFAULT_TYPE):
    text = update.message.text

    if "Муштариён" in text:
        await update.message.reply_text(
            "Лутфан аз тугмаҳои зер интихоб кунед:",
            reply_markup=get_customers_keyboard()
        )
        return SEARCH_CUSTOMER

    elif "Тағйири Ҳолати Бор" in text:
        await update.message.reply_text(
            "Лутфан трек-кодро дохил кунед:\n\nШумо метавонед якчанд трек-кодро бо фосила (пробел) ворид кунед.",
            reply_markup=ReplyKeyboardMarkup([["⬅️ Ба ақиб"]], resize_keyboard=True)
        )
        return EDIT_TRACKING

    elif "Хабар фиристодан" in text:
        await update.message.reply_text(
            "Тексти хабари худро, ки мехоҳед ба ҳама фиристед, ворид кунед:",
            reply_markup=ReplyKeyboardMarkup([["⬅️ Ба ақиб"]], resize_keyboard=True)
        )
        return BROADCAST_MESSAGE

    elif "Омор" in text:
        conn = get_db_connection()
        cursor = conn.cursor()
        
        cursor.execute("SELECT COUNT(*) FROM users")
        total_users = cursor.fetchone()[0]
        
        cursor.execute("SELECT COUNT(*) FROM tracking_codes")
        total_codes = cursor.fetchone()[0]
        
        conn.close()
        
        msg = f"📊 **Омори умумии бот:**\n\nМуштариён: {total_users}\nТрек-кодҳо: {total_codes}"
        await update.message.reply_text(msg, parse_mode='Markdown')
        return MAIN_MENU

    elif "Нархнома" in text:
        price_kg = get_setting('price_per_kg', '?')
        price_cube = get_setting('price_per_cube', '?')
        msg = (
            f"💰 **Нархномаи ҳозира:**\n\n"
            f"⚖️ Нархи 1 кг: **{price_kg} $**\n"
            f"📦 Нархи 1 м³ (Куб): **{price_cube} $**\n\n"
            f"Барои иваз кардан тугмаро зад кунед:"
        )
        keyboard = [
            ["✏️ Тағйири нархи Кг", "✏️ Тағйири нархи Куб"],
            ["⬅️ Ба ақиб"]
        ]
        await update.message.reply_text(msg, parse_mode='Markdown',
            reply_markup=ReplyKeyboardMarkup(keyboard, resize_keyboard=True))
        return SET_PRICE_KG

    elif "Иловаи аз Excel" in text:
        msg = (
            "📂 **Иловаи трек-кодҳо аз Excel:**\n\n"
            "Файли Excel-ро (.xlsx) ирсол кунед.\n\n"
            "📋 **Формати файл:**\n"
            "• Сутуни **A** → Трек-кодҳо\n"
            "• Сутуни **B** → Ҳолат *(ихтиёрӣ)*\n"
            "  — pending / in\\_china / in\\_transit / arrived / delivered\n\n"
            "Агар сутуни B холӣ бошад, ҳолати `pending` гузошта мешавад."
        )
        await update.message.reply_text(msg, parse_mode='Markdown',
            reply_markup=ReplyKeyboardMarkup([["⬅️ Ба ақиб"]], resize_keyboard=True))
        return IMPORT_TRACKING_EXCEL

    elif "Каналҳои ҳатмӣ" in text:
        from .database import get_mandatory_channels
        channels = get_mandatory_channels()
        msg = "📢 **Каналҳои ҳатмӣ барои обуна:**\n\n"
        keyboard = []
        if channels:
            for ch in channels:
                msg += f"• {ch['name']} (ID: {ch['channel_id']})\n🔗 {ch['invite_link']}\n\n"
                keyboard.append([f"❌ Ҳазфи канал {ch['channel_id']}"])
        else:
            msg += "Ягон канал илова нашудааст."
        
        keyboard.append(["➕ Иловаи канал"])
        keyboard.append(["⬅️ Ба ақиб"])
        
        await update.message.reply_text(msg, parse_mode='Markdown', reply_markup=ReplyKeyboardMarkup(keyboard, resize_keyboard=True))
        return MANAGE_CHANNELS

    elif "Идоракунии суроғаҳо" in text:
        from .database import get_addresses
        addresses = get_addresses()
        msg = "📝 **Суроғаҳои интиқол (Адреса складов)**\n\n"
        keyboard = []
        if addresses:
            for addr in addresses:
                msg += f"📍 **{addr['country']} - {addr['city']}**\n`{addr['full_address']}`\n\n"
                keyboard.append([f"❌ Ҳазфи суроға {addr['id']}"])
        else:
            msg += "Ягон суроға илова нашудааст.\n"
        
        keyboard.append(["➕ Иловаи суроға"])
        keyboard.append(["⬅️ Ба ақиб"])
        
        await update.message.reply_text(
            msg, parse_mode='Markdown',
            reply_markup=ReplyKeyboardMarkup(keyboard, resize_keyboard=True)
        )
        return MANAGE_ADDRESSES

    elif "Ба ақиб" in text:
        await update.message.reply_text("Менюи асосӣ", reply_markup=get_admin_keyboard(update.effective_user))
        return MAIN_MENU

    elif "Маъмурият" in text and is_superadmin(update.effective_user):
        admins = get_all_admins()
        msg = "🔐 **Маъмурият (Управление админами)**\n\nРӯйхати маъмурон:\n"
        keyboard = []
        for admin in admins:
            msg += f"• {admin['username']} ({admin['telegram_id']})\n"
            keyboard.append([f"❌ Ҳазфи {admin['username']} ({admin['telegram_id']})" if admin['username'] else f"❌ Ҳазфи ({admin['telegram_id']})"])
        
        keyboard.append(["➕ Иловаи маъмур"])
        keyboard.append(["⬅️ Ба ақиб"])
        
        await update.message.reply_text(
            msg,
            parse_mode='Markdown',
            reply_markup=ReplyKeyboardMarkup(keyboard, resize_keyboard=True)
        )
        return MANAGE_ADMINS

    elif "Каналҳои ҳатмӣ" in text:
        channels = get_mandatory_channels()
        msg = "📢 **Каналҳои ҳатмӣ барои обуна:**\n\n"
        keyboard = []
        if channels:
            for ch in channels:
                msg += f"• {ch['name']} (ID: {ch['channel_id']})\n🔗 {ch['invite_link']}\n\n"
                keyboard.append([f"❌ Ҳазфи канал {ch['channel_id']}"])
        else:
            msg += "Ягон канал илова нашудааст."
        
        keyboard.append(["➕ Иловаи канал"])
        keyboard.append(["⬅️ Ба ақиб"])
        
        await update.message.reply_text(
            msg,
            parse_mode='Markdown',
            reply_markup=ReplyKeyboardMarkup(keyboard, resize_keyboard=True)
        )
        return MANAGE_CHANNELS

    return MAIN_MENU


async def search_customer_handler(update: Update, context: ContextTypes.DEFAULT_TYPE):
    text = update.message.text
    if "Ба ақиб" in text:
        await update.message.reply_text("Менюи асосӣ", reply_markup=get_admin_keyboard(update.effective_user))
        return MAIN_MENU

    if "Ҷустуҷӯи муштарӣ" in text:
        await update.message.reply_text(
            "Лутфан коди муштарӣ (масалан: VT-1005) ё рақами телефонашро ворид кунед:",
            reply_markup=ReplyKeyboardMarkup([["⬅️ Ба ақиб"]], resize_keyboard=True)
        )
        return SEARCH_CUSTOMER
        
    if "Боргирии рӯйхат" in text:
        import csv
        import io
        
        conn = get_db_connection()
        cursor = conn.cursor()
        cursor.execute('''
            SELECT u.user_code, u.name, u.phone, u.language, 
                   COUNT(t.id) as total_packages 
            FROM users u
            LEFT JOIN tracking_codes t ON u.telegram_id = t.user_id
            GROUP BY u.telegram_id
        ''')
        users_data = cursor.fetchall()
        conn.close()
        
        # Create CSV in memory
        output = io.StringIO()
        writer = csv.writer(output, delimiter=';')
        writer.writerow(['Коди Муштарӣ', 'Номи пурра', 'Телефон', 'Забон', 'Шумораи борҳо'])
        
        for user in users_data:
            writer.writerow([
                user['user_code'], 
                user['name'], 
                user['phone'], 
                user['language'], 
                user['total_packages']
            ])
            
        csv_bytes = output.getvalue().encode('utf-8-sig') # UTF-8 with BOM for Excel
        
        await update.message.reply_document(
            document=csv_bytes,
            filename="Муштариён_CARGO.csv",
            caption="📥 Рӯйхати ҳамаи муштариён гирифта шуд.\n*Агар бо телефон бошед, барномаи Excel-ро барои кушодан истифода баред.*",
            reply_markup=get_customers_keyboard()
        )
        return SEARCH_CUSTOMER

    conn = get_db_connection()
    cursor = conn.cursor()
    
    # Try searching by user_code first, then phone
    cursor.execute("SELECT * FROM users WHERE user_code = ? OR phone LIKE ?", (text, f"%{text}%"))
    user = cursor.fetchone()
    
    if user:
        cursor.execute("SELECT id, tracking_code, status FROM tracking_codes WHERE user_id = ?", (user['telegram_id'],))
        codes = cursor.fetchall()
        codes_count = len(codes)
        
        msg = (f"👤 **Маълумоти Муштарӣ:**\n\n"
               f"Код: {user['user_code']}\n"
               f"Ном: {user['name']}\n"
               f"Телефон: {user['phone']}\n"
               f"Шумораи борҳо: {codes_count}")
               
        if codes_count > 0:
            import csv
            import io
            from .bot import get_display_status, get_internal_status
            
            output = io.StringIO()
            writer = csv.writer(output, delimiter=';')
            writer.writerow(['Трек-код', 'Ҳолат (Статус)'])
            
            lang = user['language'] if user['language'] else 'ru'
            
            status_order = {
                'pending': 1,
                'in_china': 2,
                'in_transit': 3,
                'arrived': 4,
                'delivered': 5
            }
            
            sorted_codes = sorted(
                codes, 
                key=lambda x: status_order.get(get_internal_status(x['status']), 99)
            )

            for code_row in sorted_codes:
                internal_status = get_internal_status(code_row['status'])
                display_status = get_display_status(internal_status, lang)
                writer.writerow([code_row['tracking_code'], display_status])
                
            csv_bytes = output.getvalue().encode('utf-8-sig')
            
            await update.message.reply_document(
                document=csv_bytes,
                filename=f"Трек_кодҳо_{user['user_code']}.csv",
                caption=msg,
                parse_mode='Markdown'
            )
            conn.close()
            return SEARCH_CUSTOMER
    else:
        msg = "Муштарӣ ёфт нашуд. Шумо метавонед боз рақами дигареро кобед ё ба ақиб баргардед:"
        
    conn.close()
    await update.message.reply_text(msg, parse_mode='Markdown')
    return SEARCH_CUSTOMER

async def edit_tracking_handler(update: Update, context: ContextTypes.DEFAULT_TYPE):
    text = update.message.text
    if "Ба ақиб" in text:
        await update.message.reply_text("Менюи асосӣ", reply_markup=get_admin_keyboard(update.effective_user))
        return MAIN_MENU

    import re
    codes = re.split(r'[\n\s]+', text.strip())
    codes = [c for c in codes if c]

    if not codes:
        await update.message.reply_text("Трек-код ворид накардед.")
        return EDIT_TRACKING

    conn = get_db_connection()
    cursor = conn.cursor()
    from .bot import get_internal_status
    
    statuses = set()
    found_codes = []
    newly_added = []
    
    for code in codes:
        cursor.execute("SELECT status FROM tracking_codes WHERE tracking_code = ?", (code,))
        row = cursor.fetchone()
        if row:
            statuses.add(get_internal_status(row['status']))
            found_codes.append(code)
        else:
            # Code doesn't exist: auto-insert as pending for an unknown user
            cursor.execute(
                "INSERT INTO tracking_codes (user_id, tracking_code, status) VALUES (?, ?, ?)", 
                (0, code, "pending")
            )
            newly_added.append(code)
            found_codes.append(code)
            statuses.add('pending')
            
    conn.commit()
    conn.close()
    
    # If only new codes were added (no existing ones), just confirm and stop here
    if newly_added and len(newly_added) == len(found_codes):
        codes_list = "\n".join(f"🔸 {c}" for c in newly_added)
        await update.message.reply_text(
            f"✅ {len(newly_added)} трек-код бо муваффақият илова шуд:\n\n{codes_list}\n\n"
            f"Акнун трек-кодеро ворид кунед, ки мехоҳед ҳолатро иваз кунед:",
            reply_markup=ReplyKeyboardMarkup([["⬅️ Ба ақиб"]], resize_keyboard=True)
        )
        return EDIT_TRACKING

    if not found_codes:
        await update.message.reply_text("Ягон трек-код ёфт нашуд.")
        return EDIT_TRACKING
        
    if len(statuses) > 1:
        await update.message.reply_text("Хатогӣ: Трек-кодҳои воридшуда ҳолатҳои (статусҳои) гуногун доранд интихоб кунед танҳо трек-кодҳоеро, ки як ҳолат доранд! (Трек-кодҳои нав чун 'Қабул нашудааст' илова мешаванд).")
        return EDIT_TRACKING

    current_status = statuses.pop()
    
    next_options = {
        'pending': "🇨🇳 Дар анбори Чин",
        'in_china': "🚚 Дар роҳ ба Тоҷикистон",
        'in_transit': "🏢 Расид (Боратонро омада гиред)",
        'arrived': "✅ Бор супорида шуд"
    }
    
    if current_status == 'delivered':
        await update.message.reply_text("Ин трек-кодҳо аллакай ба муштарӣ расонида шудаанд ва ҳолати оянда надоранд.")
        return MAIN_MENU
        
    if current_status not in next_options:
        await update.message.reply_text(f"Ҳолати номаълум: {current_status}")
        return EDIT_TRACKING
        
    next_status_text = next_options[current_status]
    context.user_data['edit_codes'] = found_codes
    
    newly_note = f"\n\n⚠️ ({len(newly_added)} код нав илова шуд)" if newly_added else ""
    
    keyboard = [
        [next_status_text],
        ["⬅️ Бекор кардан"]
    ]
    
    await update.message.reply_text(
        f"Шумо {len(found_codes)} трек-кодро бо ҳолати якхела интихоб кардед.{newly_note}\n\nҲолати ояндаи ин борҳо ин аст:",
        reply_markup=ReplyKeyboardMarkup(keyboard, resize_keyboard=True)
    )
    return EDIT_TRACKING_STATUS



async def set_tracking_status_handler(update: Update, context: ContextTypes.DEFAULT_TYPE):
    text = update.message.text
    codes = context.user_data.get('edit_codes', [])

    if "Бекор кардан" in text or "Ба ақиб" in text:
        await update.message.reply_text("Амалиёт бекор шуд.", reply_markup=get_admin_keyboard(update.effective_user))
        return MAIN_MENU

    status_map = {
        "🇨🇳 Дар анбори Чин": "in_china",
        "🚚 Дар роҳ ба Тоҷикистон": "in_transit",
        "🏢 Расид (Боратонро омада гиред)": "arrived",
        "✅ Бор супорида шуд": "delivered"
    }

    if text in status_map:
        new_status = status_map[text]
        conn = get_db_connection()
        cursor = conn.cursor()
        
        from .config import TELEGRAM_TOKEN
        from telegram import Bot
        from .bot import get_display_status, get_internal_status
        bot = Bot(token=TELEGRAM_TOKEN)
        
        updated_count = 0
        error_messages = []
        for code in codes:
            # We only update if the code exists
            cursor.execute("SELECT id, user_id, status FROM tracking_codes WHERE tracking_code = ?", (code,))
            row = cursor.fetchone()
            if row:
                current_status = get_internal_status(row['status'])
                
                # Check valid transitions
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
                
                cursor.execute("UPDATE tracking_codes SET status = ? WHERE tracking_code = ?", (new_status, code))
                updated_count += 1
                
                # Fetch user language for notification
                cursor.execute("SELECT language FROM users WHERE telegram_id = ?", (row['user_id'],))
                user_row = cursor.fetchone()
                lang = user_row['language'] if user_row else 'ru'
                
                display_status = get_display_status(new_status, lang)
                if lang == 'tj':
                    msg_text = f"📦 Ҳолати бори шумо (Трек-код: {code}) ба '{display_status}' иваз шуд!"
                else:
                    msg_text = f"📦 Статус вашего груза (Трек-код: {code}) изменен на '{display_status}'!"
                
                try:
                    await bot.send_message(chat_id=row['user_id'], text=msg_text)
                except Exception as e:
                    logging.error(f"Failed to send status update to {row['user_id']}: {e}")
            else:
                 error_messages.append(f"❌ {code}: Трек-код дар система ёфт нашуд!")
                 
        conn.commit()
        conn.close()

        final_msg = f"Ҳолати {updated_count} трек-код иваз шуд ва ба муштариён хабар фиристода шуд!"
        if error_messages:
            final_msg += "\n\nХатогиҳо:\n" + "\n".join(error_messages)
            
        await update.message.reply_text(final_msg, reply_markup=get_admin_keyboard(update.effective_user))
        return MAIN_MENU
    else:
        await update.message.reply_text("Лутфан аз тугмаҳои поён интихоб кунед.")
        return EDIT_TRACKING_STATUS

async def import_tracking_excel_handler(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Handles incoming Excel files to bulk import tracking codes."""

    # Handle back button via text
    if update.message.text and "Ба ақиб" in update.message.text:
        await update.message.reply_text("Менюи асосӣ", reply_markup=get_admin_keyboard(update.effective_user))
        return MAIN_MENU

    # Must be a document
    if not update.message.document:
        await update.message.reply_text(
            "⚠️ Лутфан файли Excel (.xlsx) ирсол кунед.",
            reply_markup=ReplyKeyboardMarkup([["⬅️ Ба ақиб"]], resize_keyboard=True)
        )
        return IMPORT_TRACKING_EXCEL

    doc = update.message.document
    filename = doc.file_name or ""

    if not filename.lower().endswith('.xlsx'):
        await update.message.reply_text(
            "❌ Формати файл нодуруст аст. Танҳо файли **.xlsx** қабул мешавад.",
            parse_mode='Markdown',
            reply_markup=ReplyKeyboardMarkup([["⬅️ Ба ақиб"]], resize_keyboard=True)
        )
        return IMPORT_TRACKING_EXCEL

    await update.message.reply_text("⏳ Файл коркард мешавад...")

    import io
    import openpyxl

    VALID_STATUSES = {'pending', 'in_china', 'in_transit', 'arrived', 'delivered'}

    try:
        tg_file = await context.bot.get_file(doc.file_id)
        file_bytes = await tg_file.download_as_bytearray()

        wb = openpyxl.load_workbook(io.BytesIO(file_bytes))
        ws = wb.active

        imported = 0
        skipped = 0
        invalid_rows = []

        conn = get_db_connection()
        cursor = conn.cursor()

        for i, row in enumerate(ws.iter_rows(min_row=2, values_only=True), start=2):
            # Column A: tracking code
            tracking_code = str(row[0]).strip() if row[0] is not None else ""
            if not tracking_code or tracking_code.lower() == 'none':
                continue

            # Column B: status (optional)
            raw_status = str(row[1]).strip().lower() if len(row) > 1 and row[1] is not None else ""
            if raw_status and raw_status not in VALID_STATUSES:
                invalid_rows.append(f"Сатр {i}: '{tracking_code}' — ҳолати нодуруст '{raw_status}'")
                continue

            status = raw_status if raw_status in VALID_STATUSES else 'pending'

            # Check if code already exists
            cursor.execute("SELECT id, user_id FROM tracking_codes WHERE tracking_code = ?", (tracking_code,))
            existing = cursor.fetchone()

            if existing:
                # Update status of existing code
                cursor.execute(
                    "UPDATE tracking_codes SET status = ? WHERE tracking_code = ?",
                    (status, tracking_code)
                )
                skipped += 1  # updated, not new
            else:
                # Insert as new (user_id=0 = unlinked)
                cursor.execute(
                    "INSERT INTO tracking_codes (user_id, tracking_code, status) VALUES (?, ?, ?)",
                    (0, tracking_code, status)
                )
                imported += 1

        conn.commit()
        conn.close()

        result_msg = (
            f"✅ **Иловаи аз Excel ба анҷом расид!**\n\n"
            f"🆕 Нав илова шуд: **{imported}** трек-код\n"
            f"🔄 Ҳолат навсозӣ шуд: **{skipped}** трек-код"
        )
        if invalid_rows:
            result_msg += f"\n\n⚠️ Сатрҳои хато ({len(invalid_rows)}):\n" + "\n".join(invalid_rows[:10])
            if len(invalid_rows) > 10:
                result_msg += f"\n...ва {len(invalid_rows)-10} сатри дигар"

        await update.message.reply_text(result_msg, parse_mode='Markdown', reply_markup=get_admin_keyboard(update.effective_user))
        return MAIN_MENU

    except Exception as e:
        logging.error(f"Excel import error: {e}")
        await update.message.reply_text(
            f"❌ Хатогӣ ҳангоми коркарди файл: {e}\n\nФайли дурустро ирсол кунед.",
            reply_markup=ReplyKeyboardMarkup([["⬅️ Ба ақиб"]], resize_keyboard=True)
        )
        return IMPORT_TRACKING_EXCEL


async def set_price_kg_handler(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Handles the pricing menu for kg and cube, and updates prices."""
    text = update.message.text

    if "Ба ақиб" in text:
        await update.message.reply_text("Менюи асосӣ", reply_markup=get_admin_keyboard(update.effective_user))
        return MAIN_MENU

    if "Тағйири нархи Кг" in text:
        current = get_setting('price_per_kg', '?')
        await update.message.reply_text(
            f"⚖️ Нархи ҳозираи 1 кг: **{current} $**\n\nНархи нав (бо доллар) ворид кунед:",
            parse_mode='Markdown',
            reply_markup=ReplyKeyboardMarkup([["⬅️ Ба ақиб"]], resize_keyboard=True)
        )
        context.user_data['setting_price_type'] = 'kg'
        return SET_PRICE_CUBE  # use SET_PRICE_CUBE state for actual input

    if "Тағйири нархи Куб" in text:
        current = get_setting('price_per_cube', '?')
        await update.message.reply_text(
            f"📦 Нархи ҳозираи 1 м³ (Куб): **{current} $**\n\nНархи нав (бо доллар) ворид кунед:",
            parse_mode='Markdown',
            reply_markup=ReplyKeyboardMarkup([["⬅️ Ба ақиб"]], resize_keyboard=True)
        )
        context.user_data['setting_price_type'] = 'cube'
        return SET_PRICE_CUBE

    # Fallback - show current menu
    price_kg = get_setting('price_per_kg', '?')
    price_cube = get_setting('price_per_cube', '?')
    msg = (
        f"💰 **Нархномаи ҳозира:**\n\n"
        f"⚖️ Нархи 1 кг: **{price_kg} $**\n"
        f"📦 Нархи 1 м³ (Куб): **{price_cube} $**\n\n"
        f"Барои иваз кардан тугмаро зад кунед:"
    )
    keyboard = [["✏️ Тағйири нархи Кг", "✏️ Тағйири нархи Куб"], ["⬅️ Ба ақиб"]]
    await update.message.reply_text(msg, parse_mode='Markdown',
        reply_markup=ReplyKeyboardMarkup(keyboard, resize_keyboard=True))
    return SET_PRICE_KG

async def set_price_value_handler(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Receives the actual price number from admin and saves it."""
    text = update.message.text

    if "Ба ақиб" in text:
        price_kg = get_setting('price_per_kg', '?')
        price_cube = get_setting('price_per_cube', '?')
        msg = (
            f"💰 **Нархномаи ҳозира:**\n\n"
            f"⚖️ Нархи 1 кг: **{price_kg} $**\n"
            f"📦 Нархи 1 м³ (Куб): **{price_cube} $**\n\n"
            f"Барои иваз кардан тугмаро зад кунед:"
        )
        keyboard = [["✏️ Тағйири нархи Кг", "✏️ Тағйири нархи Куб"], ["⬅️ Ба ақиб"]]
        await update.message.reply_text(msg, parse_mode='Markdown',
            reply_markup=ReplyKeyboardMarkup(keyboard, resize_keyboard=True))
        return SET_PRICE_KG

    try:
        new_price = float(text.replace(',', '.'))
        if new_price <= 0:
            raise ValueError("Price must be positive")

        price_type = context.user_data.get('setting_price_type', 'kg')

        if price_type == 'kg':
            set_setting('price_per_kg', new_price)
            await update.message.reply_text(
                f"✅ Нархи 1 кг иваз шуд: **{new_price} $**",
                parse_mode='Markdown',
                reply_markup=get_admin_keyboard(update.effective_user)
            )
        else:
            set_setting('price_per_cube', new_price)
            await update.message.reply_text(
                f"✅ Нархи 1 м³ (Куб) иваз шуд: **{new_price} $**",
                parse_mode='Markdown',
                reply_markup=get_admin_keyboard(update.effective_user)
            )
        return MAIN_MENU

    except ValueError:
        await update.message.reply_text(
            "❌ Рақами нодуруст! Лутфан рақами мусбат ворид кунед (масалан: 3.5):"
        )
        return SET_PRICE_CUBE

async def broadcast_message_handler(update: Update, context: ContextTypes.DEFAULT_TYPE):

    if update.message.text and "Ба ақиб" in update.message.text:
        await update.message.reply_text("Менюи асосӣ", reply_markup=get_admin_keyboard(update.effective_user))
        return MAIN_MENU

    conn = get_db_connection()
    cursor = conn.cursor()
    cursor.execute("SELECT telegram_id, name, user_code FROM users")
    users = cursor.fetchall()
    conn.close()

    if not users:
        await update.message.reply_text(
            "⚠️ Базаи маълумот холӣ аст. Ягон муштарӣ сабти ном нашудааст.",
            reply_markup=get_admin_keyboard(update.effective_user)
        )
        return MAIN_MENU

    from .config import TELEGRAM_TOKEN
    from telegram import Bot, InputFile
    import io
    bot = Bot(token=TELEGRAM_TOKEN)

    caption = update.message.caption or ""
    announcement_prefix = "📢 ЭЪЛОН"

    # --- Download media ONCE from admin bot before the loop ---
    # file_ids are bot-specific, so we must download bytes and re-upload
    media_bytes = None
    media_type = None  # 'photo', 'video', 'document', 'text'

    if update.message.text:
        media_type = 'text'
    elif update.message.photo:
        media_type = 'photo'
        tg_file = await context.bot.get_file(update.message.photo[-1].file_id)
        media_bytes = await tg_file.download_as_bytearray()
    elif update.message.video:
        media_type = 'video'
        tg_file = await context.bot.get_file(update.message.video.file_id)
        media_bytes = await tg_file.download_as_bytearray()
    elif update.message.document:
        media_type = 'document'
        tg_file = await context.bot.get_file(update.message.document.file_id)
        media_bytes = await tg_file.download_as_bytearray()
    else:
        media_type = 'text'

    await update.message.reply_text(
        f"Рассылка оғоз шуд... ({len(users)} муштарӣ)\nИн метавонад чанд вақтро гирад."
    )

    sent_count = 0
    failed_count = 0
    successful_users = []

    for user in users:
        try:
            if media_type == 'text':
                announcement_text = f"{announcement_prefix}\n\n{update.message.text}"
                await bot.send_message(chat_id=user['telegram_id'], text=announcement_text)

            elif media_type == 'photo':
                caption_text = f"{announcement_prefix}\n\n{caption}" if caption else announcement_prefix
                await bot.send_photo(
                    chat_id=user['telegram_id'],
                    photo=io.BytesIO(media_bytes),
                    caption=caption_text
                )

            elif media_type == 'video':
                caption_text = f"{announcement_prefix}\n\n{caption}" if caption else announcement_prefix
                await bot.send_video(
                    chat_id=user['telegram_id'],
                    video=io.BytesIO(media_bytes),
                    caption=caption_text
                )

            elif media_type == 'document':
                caption_text = f"{announcement_prefix}\n\n{caption}" if caption else announcement_prefix
                await bot.send_document(
                    chat_id=user['telegram_id'],
                    document=io.BytesIO(media_bytes),
                    caption=caption_text
                )

            sent_count += 1
            successful_users.append({
                'name': user['name'] if user['name'] else 'Номаълум',
                'user_code': user['user_code'] if user['user_code'] else 'Бе код'
            })
        except Exception as e:
            failed_count += 1
            logging.error(f"Failed to send to {user['telegram_id']}: {e}")

    result_msg = f"✅ Рассылка ба анҷом расид!\n\nФиристода шуд: {sent_count} муштарӣ"
    if failed_count > 0:
        result_msg += f"\n❌ Нафиристода шуд: {failed_count} (шояд бот блок карда шудааст)"
    await update.message.reply_text(result_msg, reply_markup=get_admin_keyboard())

    
    if successful_users:
        import csv
        import io
        
        output = io.StringIO()
        writer = csv.writer(output, delimiter=';')
        writer.writerow(['Номи пурра', 'Коди Муштарӣ'])
        
        for su in successful_users:
            writer.writerow([su['name'], su['user_code']])
            
        csv_bytes = output.getvalue().encode('utf-8-sig')
        
async def manage_admins_handler(update: Update, context: ContextTypes.DEFAULT_TYPE):
    text = update.message.text
    user = update.effective_user

    if not is_superadmin(user):
        await update.message.reply_text("Шумо ҳуқуқи ин амалро надоред.")
        return MAIN_MENU

    if "Ба ақиб" in text:
        await update.message.reply_text("Менюи асосӣ", reply_markup=get_admin_keyboard(user))
        return MAIN_MENU

    if "Иловаи маъмур" in text:
        await update.message.reply_text(
            "Лутфан Telegram ID-и маъмури навро ворид кунед (ва ихтиёрӣ Юзернейм):\n\nФормат: `ID` ё `ID Username`",
            parse_mode='Markdown',
            reply_markup=ReplyKeyboardMarkup([["⬅️ Ба ақиб"]], resize_keyboard=True)
        )
        return ADD_ADMIN

    if text.startswith("❌ Ҳазфи"):
        import re
        match = re.search(r'\((\d+)\)', text)
        if match:
            admin_id = int(match.group(1))
            remove_admin(admin_id)
            await update.message.reply_text(f"✅ Маъмур (ID: {admin_id}) ҳазф шуд.")
            
            # Refresh menu
            admins = get_all_admins()
            msg = "🔐 **Маъмурият (Управление админами)**\n\nРӯйхати маъмурон:\n"
            keyboard = []
            for admin in admins:
                msg += f"• {admin['username']} ({admin['telegram_id']})\n"
                keyboard.append([f"❌ Ҳазфи {admin['username']} ({admin['telegram_id']})" if admin['username'] else f"❌ Ҳазфи ({admin['telegram_id']})"])
            
            keyboard.append(["➕ Иловаи маъмур"])
            keyboard.append(["⬅️ Ба ақиб"])
            
            await update.message.reply_text(
                msg,
                parse_mode='Markdown',
                reply_markup=ReplyKeyboardMarkup(keyboard, resize_keyboard=True)
            )
            return MANAGE_ADMINS

    return MANAGE_ADMINS

async def add_admin_handler(update: Update, context: ContextTypes.DEFAULT_TYPE):
    text = update.message.text
    user = update.effective_user

    if "Ба ақиб" in text:
        # Go back to manage admins menu
        admins = get_all_admins()
        msg = "🔐 **Маъмурият (Управление админами)**\n\nРӯйхати маъмурон:\n"
        keyboard = []
        for admin in admins:
            msg += f"• {admin['username']} ({admin['telegram_id']})\n"
            keyboard.append([f"❌ Ҳазфи {admin['username']} ({admin['telegram_id']})" if admin['username'] else f"❌ Ҳазфи ({admin['telegram_id']})"])
        
        keyboard.append(["➕ Иловаи маъмур"])
        keyboard.append(["⬅️ Ба ақиб"])
        
        await update.message.reply_text(
            msg,
            parse_mode='Markdown',
            reply_markup=ReplyKeyboardMarkup(keyboard, resize_keyboard=True)
        )
        return MANAGE_ADMINS

    parts = text.split()
    try:
        admin_id = int(parts[0])
        username = parts[1] if len(parts) > 1 else "NoUsername"
        
        add_admin(admin_id, username)
        await update.message.reply_text(f"✅ Маъмури нав илова шуд: {username} ({admin_id})")
        
        # Go back to manage admins menu
        admins = get_all_admins()
        msg = "🔐 **Маъмурият (Управление админами)**\n\nРӯйхати маъмурон:\n"
        keyboard = []
        for admin in admins:
            msg += f"• {admin['username']} ({admin['telegram_id']})\n"
            keyboard.append([f"❌ Ҳазфи {admin['username']} ({admin['telegram_id']})" if admin['username'] else f"❌ Ҳазфи ({admin['telegram_id']})"])
        
        keyboard.append(["➕ Иловаи маъмур"])
        keyboard.append(["⬅️ Ба ақиб"])
        
        await update.message.reply_text(
            msg,
            parse_mode='Markdown',
            reply_markup=ReplyKeyboardMarkup(keyboard, resize_keyboard=True)
        )
        return MANAGE_ADMINS
    except ValueError:
        await update.message.reply_text("❌ Хатогӣ: Лутфан ID-ро дуруст ворид кунед.")
        return ADD_ADMIN

async def manage_channels_handler(update: Update, context: ContextTypes.DEFAULT_TYPE):
    text = update.message.text
    user = update.effective_user

    if "Ба ақиб" in text:
        await update.message.reply_text("Менюи асосӣ", reply_markup=get_admin_keyboard(user))
        return MAIN_MENU

    if "➕ Иловаи канал" in text:
        await update.message.reply_text(
            "Лутфан ID-и каналро ворид кунед (масалан: -1001234567890):",
            reply_markup=ReplyKeyboardMarkup([["⬅️ Ба ақиб"]], resize_keyboard=True)
        )
        return ADD_CHANNEL_ID

    if text.startswith("❌ Ҳазфи канал"):
        channel_id = int(text.split()[-1])
        remove_mandatory_channel(channel_id)
        await update.message.reply_text(f"✅ Канал (ID: {channel_id}) ҳазф шуд.")
        
        # Refresh menu
        channels = get_mandatory_channels()
        msg = "📢 **Каналҳои ҳатмӣ барои обуна:**\n\n"
        keyboard = []
        if channels:
            for ch in channels:
                msg += f"• {ch['name']} (ID: {ch['channel_id']})\n🔗 {ch['invite_link']}\n\n"
                keyboard.append([f"❌ Ҳазфи канал {ch['channel_id']}"])
        else:
            msg += "Ягон канал илова нашудааст."
        
        keyboard.append(["➕ Иловаи канал"])
        keyboard.append(["⬅️ Ба ақиб"])
        
        await update.message.reply_text(msg, parse_mode='Markdown', reply_markup=ReplyKeyboardMarkup(keyboard, resize_keyboard=True))
        return MANAGE_CHANNELS

    return MANAGE_CHANNELS

async def add_channel_id_handler(update: Update, context: ContextTypes.DEFAULT_TYPE):
    text = update.message.text
    if "Ба ақиб" in text:
        return await manage_channels_handler(update, context)

    try:
        channel_id = int(text)
        context.user_data['new_channel_id'] = channel_id
        await update.message.reply_text("Лутфан номи каналро ворид кунед (барои нишон додан ба муштарӣ):")
        return ADD_CHANNEL_NAME
    except ValueError:
        await update.message.reply_text("❌ ID-и нодуруст. Лутфан танҳо рақам ворид кунед.")
        return ADD_CHANNEL_ID

async def add_channel_name_handler(update: Update, context: ContextTypes.DEFAULT_TYPE):
    text = update.message.text
    if "Ба ақиб" in text:
        return await manage_channels_handler(update, context)

    context.user_data['new_channel_name'] = text
    await update.message.reply_text("Лутфан истиноди (ссылка) даъватии каналро ворид кунед:")
    return ADD_CHANNEL_LINK

async def add_channel_link_handler(update: Update, context: ContextTypes.DEFAULT_TYPE):
    text = update.message.text
    if "Ба ақиб" in text:
        return await manage_channels_handler(update, context)

    channel_id = context.user_data.get('new_channel_id')
    name = context.user_data.get('new_channel_name')
    invite_link = text

    add_mandatory_channel(channel_id, name, invite_link)
    await update.message.reply_text(f"✅ Канали '{name}' бо муваффақият илова шуд.")
    
    # Return to manage channels menu
    return await manage_channels_handler(update, context)

async def manage_addresses_handler(update: Update, context: ContextTypes.DEFAULT_TYPE):
    text = update.message.text
    if "Ба ақиб" in text:
        await update.message.reply_text("Менюи асосӣ", reply_markup=get_admin_keyboard(update.effective_user))
        return MAIN_MENU
    
    if "➕ Иловаи суроға" in text:
        keyboard = [["Хитой", "Тоҷикистон"], ["⬅️ Ба ақиб"]]
        await update.message.reply_text("Лутфан кишварро интихоб кунед:", reply_markup=ReplyKeyboardMarkup(keyboard, resize_keyboard=True))
        return ADD_ADDRESS_COUNTRY
        
    if text.startswith("❌ Ҳазфи суроға"):
        try:
            addr_id = int(text.split()[-1])
            from .database import delete_address
            delete_address(addr_id)
            await update.message.reply_text(f"✅ Суроға ҳазф шуд.")
        except Exception:
            await update.message.reply_text("Хатогӣ ҳангоми ҳазф.")
        
        await update.message.reply_text("Менюи асосӣ", reply_markup=get_admin_keyboard(update.effective_user))
        return MAIN_MENU
        
    return MANAGE_ADDRESSES

async def add_address_country_handler(update: Update, context: ContextTypes.DEFAULT_TYPE):
    text = update.message.text
    if "Ба ақиб" in text:
        await update.message.reply_text("Менюи асосӣ", reply_markup=get_admin_keyboard(update.effective_user))
        return MAIN_MENU
        
    if text in ["Хитой", "Тоҷикистон"]:
        context.user_data['new_address_country'] = "Китай" if text == "Хитой" else "Таджикистан"
        await update.message.reply_text("Лутфан номи шаҳрро дохил кунед (масалан: Гуанчжоу ё Душанбе):", reply_markup=ReplyKeyboardMarkup([["⬅️ Ба ақиб"]], resize_keyboard=True))
        return ADD_ADDRESS_CITY
    else:
        await update.message.reply_text("Лутфан аз тугмаҳои зер истифода баред.")
        return ADD_ADDRESS_COUNTRY

async def add_address_city_handler(update: Update, context: ContextTypes.DEFAULT_TYPE):
    text = update.message.text
    if "Ба ақиб" in text:
        await update.message.reply_text("Менюи асосӣ", reply_markup=get_admin_keyboard(update.effective_user))
        return MAIN_MENU
        
    context.user_data['new_address_city'] = text
    await update.message.reply_text("Лутфан матни пурраи суроғаро дохил кунед:\n\nБарои Хитой:\n收货人: VATAN\n手机号:19730315384\n浙江省... \n\n(ID-и корбар ба таври автоматикӣ дар охир илова мешавад)")
    return ADD_ADDRESS_FULL

async def add_address_full_handler(update: Update, context: ContextTypes.DEFAULT_TYPE):
    text = update.message.text
    if "Ба ақиб" in text:
        await update.message.reply_text("Менюи асосӣ", reply_markup=get_admin_keyboard(update.effective_user))
        return MAIN_MENU
         
    country = context.user_data.get('new_address_country')
    city = context.user_data.get('new_address_city')
    full_address = text
    
    from .database import add_address
    add_address(country, city, full_address)
    
    await update.message.reply_text(f"✅ Суроға бо муваффақият илова шуд: {country}, {city}")
    await update.message.reply_text("Менюи асосӣ", reply_markup=get_admin_keyboard(update.effective_user))
    return MAIN_MENU


async def main():
    init_db()
    
    application = ApplicationBuilder().token(ADMIN_BOT_TOKEN).build()
    
    conv_handler = ConversationHandler(
        entry_points=[CommandHandler('start', start)],
        states={
            MAIN_MENU: [MessageHandler(filters.TEXT & ~filters.COMMAND, main_menu_handler)],
            SEARCH_CUSTOMER: [MessageHandler(filters.TEXT & ~filters.COMMAND, search_customer_handler)],
            EDIT_TRACKING: [MessageHandler(filters.TEXT & ~filters.COMMAND, edit_tracking_handler)],
            EDIT_TRACKING_STATUS: [MessageHandler(filters.TEXT & ~filters.COMMAND, set_tracking_status_handler)],
            BROADCAST_MESSAGE: [MessageHandler(filters.ALL & ~filters.COMMAND, broadcast_message_handler)],
            SET_PRICE_KG: [MessageHandler(filters.TEXT & ~filters.COMMAND, set_price_kg_handler)],
            SET_PRICE_CUBE: [MessageHandler(filters.TEXT & ~filters.COMMAND, set_price_value_handler)],
            IMPORT_TRACKING_EXCEL: [MessageHandler(filters.ALL & ~filters.COMMAND, import_tracking_excel_handler)],
            MANAGE_ADMINS: [MessageHandler(filters.TEXT & ~filters.COMMAND, manage_admins_handler)],
            ADD_ADMIN: [MessageHandler(filters.TEXT & ~filters.COMMAND, add_admin_handler)],
            MANAGE_CHANNELS: [MessageHandler(filters.TEXT & ~filters.COMMAND, manage_channels_handler)],
            ADD_CHANNEL_ID: [MessageHandler(filters.TEXT & ~filters.COMMAND, add_channel_id_handler)],
            ADD_CHANNEL_NAME: [MessageHandler(filters.TEXT & ~filters.COMMAND, add_channel_name_handler)],
            ADD_CHANNEL_LINK: [MessageHandler(filters.TEXT & ~filters.COMMAND, add_channel_link_handler)],
            MANAGE_ADDRESSES: [MessageHandler(filters.TEXT & ~filters.COMMAND, manage_addresses_handler)],
            ADD_ADDRESS_COUNTRY: [MessageHandler(filters.TEXT & ~filters.COMMAND, add_address_country_handler)],
            ADD_ADDRESS_CITY: [MessageHandler(filters.TEXT & ~filters.COMMAND, add_address_city_handler)],
            ADD_ADDRESS_FULL: [MessageHandler(filters.TEXT & ~filters.COMMAND, add_address_full_handler)],
        },
        fallbacks=[CommandHandler('start', start)],
    )
    
    application.add_handler(conv_handler)
    
    await application.initialize()
    await application.start()
    await application.updater.start_polling()
    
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

