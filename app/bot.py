import logging
import os
from PIL import Image
from aiogram import Bot, Dispatcher, types, F
from aiogram.filters import Command
from aiogram.fsm.context import FSMContext
from aiogram.fsm.state import State, StatesGroup
from aiogram.types import (
    ReplyKeyboardMarkup, KeyboardButton, FSInputFile
)
from aiogram.exceptions import TelegramMigrateToChat
from aiogram.utils.keyboard import InlineKeyboardBuilder
from sqlalchemy import select, or_, and_

from app.config import settings
from app.db import SessionLocal
from app.models import Merchant, Receipt, Requisite, Order, CurrencyPair, BaseRate

logger = logging.getLogger(__name__)
bot = Bot(token=settings.telegram_bot_token)
dp = Dispatcher()

class AddReqState(StatesGroup):
    currency = State()
    amount = State()
    req_type = State()
    bank_name = State()
    details = State()
    limit = State()

def get_main_menu():
    kb = [
        [KeyboardButton(text="➕ Добавить реквизит")],
        [KeyboardButton(text="📋 Мои реквизиты")]
    ]
    return ReplyKeyboardMarkup(keyboard=kb, resize_keyboard=True)

async def get_merchant_by_tg(tg_id: int):
    async with SessionLocal() as db:
        return (await db.execute(select(Merchant).where(Merchant.telegram_id == tg_id))).scalar_one_or_none()

@dp.message(Command("start"))
async def cmd_start(message: types.Message, state: FSMContext):
    await state.clear()
    merchant = await get_merchant_by_tg(message.from_user.id)
    if not merchant:
        return await message.answer("⛔ Ваш Telegram ID не привязан к аккаунту мерчанта на сайте.")
    
    async with SessionLocal() as db:
        db_merchant = await db.get(Merchant, merchant.id)
        
        if message.chat.type == 'private':
            await message.answer(
                f"✅ Привет, <b>{merchant.name}</b>!\n"
                f"Вы в личных сообщениях. Здесь вы можете добавлять реквизиты.\n\n"
                f"Чтобы чеки приходили в общий чат, добавьте меня в группу и напишите /start там.",
                reply_markup=get_main_menu(),
                parse_mode="HTML"
            )
        else:
            db_merchant.telegram_chat_id = message.chat.id
            await db.commit()
            await message.answer(
                f"✅ Этот групповой чат успешно привязан к мерчанту <b>{merchant.name}</b>.\n"
                f"Сюда будут приходить все чеки от трейдеров!",
                parse_mode="HTML"
            )

@dp.message(F.text == "➕ Добавить реквизит")
async def start_add_req(message: types.Message, state: FSMContext):
    merchant = await get_merchant_by_tg(message.from_user.id)
    if not merchant:
        return await message.answer("⛔ Вы не авторизованы.")
    
    await state.set_state(AddReqState.currency)
    kb = ReplyKeyboardMarkup(keyboard=[[KeyboardButton(text="RUB")]], resize_keyboard=True)
    await message.answer("Шаг 1/6. Выберите валюту:", reply_markup=kb)

@dp.message(AddReqState.currency)
async def process_currency(message: types.Message, state: FSMContext):
    await state.update_data(currency=message.text.upper())
    await state.set_state(AddReqState.amount)
    await message.answer(
        "Шаг 2/6. Введите <b>сумму в рублях</b>, которую нужно залить (например: 50000):",
        parse_mode="HTML", reply_markup=types.ReplyKeyboardRemove()
    )

@dp.message(AddReqState.amount)
async def process_amount(message: types.Message, state: FSMContext):
    try:
        amount = float(message.text.replace(" ", "").replace(",", "."))
        if amount <= 0: raise ValueError
    except ValueError:
        return await message.answer("❌ Введите корректное число (например: 50000).")
    
    await state.update_data(amount=amount)
    await state.set_state(AddReqState.req_type)
    kb = ReplyKeyboardMarkup(keyboard=[[KeyboardButton(text="Карта")], [KeyboardButton(text="СБП")]], resize_keyboard=True)
    await message.answer("Шаг 3/6. Выберите тип реквизита:", reply_markup=kb)

@dp.message(AddReqState.req_type)
async def process_req_type(message: types.Message, state: FSMContext):
    req_type = message.text.lower()
    if req_type not in ["карта", "сбп"]:
        return await message.answer("❌ Выберите 'Карта' или 'СБП' с помощью кнопок.")
    
    await state.update_data(requisite_type=req_type)
    await state.set_state(AddReqState.bank_name)
    await message.answer(
        "Шаг 4/6. Введите <b>наименование банка</b> (например: Сбербанк):",
        parse_mode="HTML", reply_markup=types.ReplyKeyboardRemove()
    )

@dp.message(AddReqState.bank_name)
async def process_bank_name(message: types.Message, state: FSMContext):
    await state.update_data(bank_name=message.text)
    await state.set_state(AddReqState.details)
    data = await state.get_data()
    prompt = "Шаг 5/6. Введите <b>номер карты</b>:" if data['requisite_type'] == "карта" else "Шаг 5/6. Введите <b>номер телефона</b> для СБП:"
    await message.answer(prompt, parse_mode="HTML")

@dp.message(AddReqState.details)
async def process_details(message: types.Message, state: FSMContext):
    await state.update_data(details=message.text)
    await state.set_state(AddReqState.limit)
    await message.answer("Шаг 6/6. Введите лимит чеков (число, например: 5):")

@dp.message(AddReqState.limit)
async def process_limit(message: types.Message, state: FSMContext):
    if not message.text.isdigit():
        return await message.answer("❌ Пожалуйста, введите число (например: 5).")
    
    data = await state.get_data()
    merchant = await get_merchant_by_tg(message.from_user.id)
    
    async with SessionLocal() as db:
        # Проверка курса
        pair = (await db.execute(select(CurrencyPair).where(
            or_(
                and_(CurrencyPair.base == 'RUB', CurrencyPair.quote == 'USDT'),
                and_(CurrencyPair.base == 'USDT', CurrencyPair.quote == 'RUB')
            )
        ))).scalars().first()
        
        if not pair:
            await state.clear()
            return await message.answer("❌ Валютная пара RUB/USDT не найдена в системе.")
            
        base_rate = await db.get(BaseRate, pair.id)
        if not base_rate or not base_rate.rate:
            await state.clear()
            return await message.answer("❌ Курс RUB/USDT не настроен. Администратор должен задать курс.")

        rate = float(base_rate.rate)
        base_usdt = data['amount'] / rate if pair.base == 'USDT' else data['amount'] * rate

        # --- ПОЛУЧАЕМ МАРКАП МЕРЧАНТА ИЗ БАЗЫ ---
        from app.models import UserMarkup
        merchant_markup = (await db.execute(
            select(UserMarkup).where(
                UserMarkup.user_id == merchant.id,
                UserMarkup.user_type == 'merchant',
                UserMarkup.pair_id == pair.id
            )
        )).scalars().first()
        merchant_bps = merchant_markup.markup_bps if merchant_markup else 0
        
        # Применяем маркап: мерчант платит БОЛЬШЕ, если bps > 0
        amount_usdt = base_usdt * (1 + merchant_bps / 10000)

        # --- ФИНАНСОВАЯ ЛОГИКА ---
        # Проверяем баланс мерчанта
        required_minor = int(amount_usdt * 100)
        
        # Обновляем мерчанта из БД, чтобы взять актуальный баланс
        db_merchant = await db.get(Merchant, merchant.id)
        
        if db_merchant.balance_minor < required_minor:
            await state.clear()
            return await message.answer(
                f"❌ <b>Недостаточно средств на балансе!</b>\n\n"
                f"Требуется: {amount_usdt:.2f} USDT\n"
                f"У вас: {db_merchant.balance_minor / 100:.2f} USDT\n\n"
                f"Пополните баланс в кабинете мерчанта.",
                parse_mode="HTML"
            )
            
        # Замораживаем средства (списываем с баланса, добавляем в заморозку)
        db_merchant.balance_minor -= required_minor
        db_merchant.frozen_balance_minor += required_minor
        # -------------------------

        # Создаем реквизит
        req = Requisite(
            merchant_id=merchant.id,
            currency=data['currency'],
            amount_rub=data['amount'],
            requisite_type=data['requisite_type'],
            bank_name=data['bank_name'],
            details=data['details'],
            check_limit=int(message.text)
        )
        db.add(req)
        await db.flush()

        # Создаем заявку
        order = Order(
            merchant_id=merchant.id,
            requisite_id=req.id,
            amount_rub=data['amount'],
            amount_usdt=amount_usdt,
            merchant_markup_bps=merchant_bps,
            pair_id=pair.id,
            checks_total=int(message.text),
            status='in_pool'
        )
        db.add(order)
        await db.commit()
    
    await state.clear()
    type_name = "Карта" if data['requisite_type'] == 'карта' else "СБП"
    await message.answer(
        f"✅ Реквизит и заявка созданы!\n\n"
        f"Сумма: {data['amount']} RUB\n"
        f"Тип: {type_name} ({data['bank_name']})\n"
        f"Реквизит: {data['details']}\n"
        f"Лимит чеков: {message.text}\n\n"
        f"Трейдеры видят заявку в пуле!",
        reply_markup=get_main_menu()
    )

@dp.message(F.text == "📋 Мои реквизиты")
async def my_reqs(message: types.Message):
    merchant = await get_merchant_by_tg(message.from_user.id)
    if not merchant:
        return await message.answer("⛔ Вы не авторизованы.")
    
    async with SessionLocal() as db:
        reqs = (await db.execute(select(Requisite).where(Requisite.merchant_id == merchant.id))).scalars().all()
    
    if not reqs:
        return await message.answer("У вас пока нет реквизитов.", reply_markup=get_main_menu())
    
    text = "📋 <b>Ваши реквизиты:</b>\n\n"
    for r in reqs:
        type_name = "Карта" if getattr(r, 'requisite_type', 'card') == 'карта' else "СБП"
        bank = getattr(r, 'bank_name', '—')
        amount = getattr(r, 'amount_rub', 0)
        text += f"ID: <code>{r.id}</code> | {amount} ₽ | {type_name} | {bank} | {r.details}\n"
    
    await message.answer(text, parse_mode="HTML", reply_markup=get_main_menu())

# ═══ ФУНКЦИЯ ОТПРАВКИ ЗАКРЫТОЙ ЗАЯВКИ ═══
async def send_closed_order_to_group(order_id: int):
    async with SessionLocal() as db:
        order = await db.get(Order, order_id)
        if not order: return
        
        merchant = await db.get(Merchant, order.merchant_id)
        if not merchant or not merchant.telegram_chat_id:
            logger.error(f"Нет привязки чата для мерчанта {order.merchant_id}")
            return
            
        chat_id = merchant.telegram_chat_id

        req = await db.get(Requisite, order.requisite_id) if order.requisite_id else None
        bank = req.bank_name if req else "Не указан"
        details = req.details if req else "Не указан"
        req_type = "Карта" if req and getattr(req, 'requisite_type', '') == "карта" else "СБП"

        receipts = (await db.execute(select(Receipt).where(Receipt.order_id == order.id))).scalars().all()
        
        caption = (
            f"🏁 <b>Заявка #{order.id} полностью закрыта!</b>\n\n"
            f"💰 Сумма: {order.amount_rub} ₽\n"
            f"🏦 Реквизит: {req_type} | {bank}\n"
            f"💳 Номер: <code>{details}</code>\n"
            f"📄 Чеков: {order.checks_closed} / {order.checks_total}\n\n"
            f"<i>Все чеки прикреплены ниже в формате PDF.</i>"
        )

        try:
            await bot.send_message(chat_id=chat_id, text=caption, parse_mode="HTML")
        except TelegramMigrateToChat as e:
            chat_id = e.migrate_to_chat_id
            merchant.telegram_chat_id = chat_id
            await db.commit()
            await bot.send_message(chat_id=chat_id, text=caption, parse_mode="HTML")

        for r in receipts:
            if not r.file_path or not os.path.exists(r.file_path):
                continue

            pdf_filename = f"Чек{r.id}_{r.amount_rub}.pdf"
            temp_pdf_path = f"app/static/receipts/temp_{r.id}.pdf"
            send_path = r.file_path

            if r.file_path.lower().endswith(('.png', '.jpg', '.jpeg')):
                try:
                    img = Image.open(r.file_path)
                    if img.mode == "RGBA":
                        img = img.convert("RGB")
                    img.save(temp_pdf_path, "PDF", resolution=100.0)
                    send_path = temp_pdf_path
                except Exception as e:
                    logger.error(f"Ошибка конвертации в PDF: {e}")
                    continue

            try:
                document = FSInputFile(send_path, filename=pdf_filename)
                await bot.send_document(
                    chat_id=chat_id,
                    document=document,
                    caption=f"Чек #{r.id} на сумму {r.amount_rub} ₽"
                )
            except Exception as e:
                logger.error(f"Ошибка отправки PDF: {e}")
            
            if os.path.exists(temp_pdf_path):
                os.remove(temp_pdf_path)
