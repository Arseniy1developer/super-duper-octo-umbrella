# -*- coding: utf-8 -*-
import asyncio
import logging
from decimal import Decimal
from keep_alive import keep_alive
from aiogram import Bot, Dispatcher, types
from aiogram.filters import Command
from aiogram.types import InlineKeyboardMarkup, InlineKeyboardButton
from aiogram.utils.keyboard import InlineKeyboardBuilder
from aiogram.types import FSInputFile
from config import load_config
from database import init_db, get_user_orders, get_stats, update_order_status, get_order, get_orders_by_status
from services.payment import generate_payment, payment_monitor_task, expire_old_orders
from services.fragment import buy_stars_without_kyc

logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(name)s: %(message)s")
logger = logging.getLogger(__name__)

config = load_config()
ADMIN_USER_ID = 123456789

user_states = {}
dp = Dispatcher()

# Пути к фото
PIC1_PATH = "pic1.jpg"
PIC2_PATH = "pic2.jpg"

def main_menu_keyboard():
    kb = InlineKeyboardBuilder()
    for val in [50, 100, 150, 200, 250, 500, 1000]:
        kb.button(text=f"{val} ⭐", callback_data=f"stars_{val}")
    kb.button(text="📝 Другое количество", callback_data="stars_custom")
    kb.adjust(3, 3, 2)
    return kb.as_markup()

# Вспомогательная функция для отправки сообщения с фото pic2
async def send_with_pic2(message: types.Message, text: str, **kwargs):
    photo = FSInputFile(PIC2_PATH)
    await message.answer_photo(photo, caption=text, **kwargs)

@dp.message(Command("start"))
async def cmd_start(message: types.Message):
    text = (
        "🌟 Добро пожаловать в Paicyxe Stars!\n\n"
        "Здесь вы можете быстро и анонимно купить Telegram Stars за криптовалюту TON.\n"
        "Минимальная сумма — 50 звёзд, максимальная за одну транзакцию без KYC — 2500 звёзд.\n\n"
        "Выберите количество звёзд:"
    )
    photo = FSInputFile(PIC1_PATH)
    await message.answer_photo(photo, caption=text, reply_markup=main_menu_keyboard())
    user_states.pop(message.from_user.id, None)

@dp.message(Command("status"))
async def cmd_status(message: types.Message):
    orders = await get_user_orders(message.from_user.id, limit=3)
    if not orders:
        await send_with_pic2(message, "У вас пока нет заказов.")
        return
    status_map = {
        "Awaiting Payment": "⏳ Ожидает оплаты",
        "Paid": "✅ Оплачен, доставляется",
        "Processing": "⚙️ В обработке",
        "Completed": "✨ Доставлен",
        "Failed": "❌ Ошибка",
        "Expired": "⌛ Просрочен"
    }
    text = "📋 Ваши последние заказы:\n\n"
    for o in orders:
        text += (
            f"🔹 ID: {o['id'][:8]}...\n"
            f"   Звёзд: {o['stars']} → @{o['recipient']}\n"
            f"   Сумма: {o['total_ton']} TON\n"
            f"   Статус: {status_map.get(o['status'], o['status'])}\n\n"
        )
    await send_with_pic2(message, text, parse_mode="HTML")

@dp.message(Command("stats"))
async def cmd_stats(message: types.Message):
    if message.from_user.id != ADMIN_USER_ID:
        await send_with_pic2(message, "⛔ Доступ запрещён.")
        return
    stats = await get_stats()
    balance_str = "неизвестно"
    try:
        import httpx
        async with httpx.AsyncClient() as client:
            resp = await client.get(
                "https://toncenter.com/api/v2/getAddressInformation",
                params={"address": config["SELLER_WALLET_ADDRESS"], "api_key": config["TONCENTER_API_KEY"]}
            )
            data = resp.json()
            if data.get("ok"):
                balance_ton = int(data["result"]["balance"]) / 1e9
                balance_str = f"{balance_ton:.3f} TON"
    except Exception:
        pass
    text = (
        "📊 Статистика продавца:\n"
        f"• Выполнено заказов: {stats['cnt']}\n"
        f"• Продано звёзд: {stats['total_stars']}\n"
        f"• Общая сумма TON: {stats['total_ton']}\n"
        f"• Текущий баланс кошелька: {balance_str}"
    )
    await send_with_pic2(message, text)

@dp.callback_query(lambda c: c.data and c.data.startswith("stars_"))
async def process_stars_selection(callback: types.CallbackQuery):
    data = callback.data
    if data == "stars_custom":
        user_states[callback.from_user.id] = {"state": "awaiting_custom_stars"}
        await callback.message.delete()
        photo = FSInputFile(PIC2_PATH)
        await callback.message.answer_photo(photo, caption="Введите желаемое количество звёзд (от 50 до 2500):")
        await callback.answer()
        return

    stars = int(data.split("_")[1])
    user_states[callback.from_user.id] = {"state": "awaiting_recipient", "stars": stars}
    await callback.message.delete()
    photo = FSInputFile(PIC2_PATH)
    await callback.message.answer_photo(
        photo,
        caption=f"Вы выбрали {stars} ⭐.\n\nВведите Telegram @username получателя (без @, только латиница, цифры и _):"
    )
    await callback.answer()

@dp.message(lambda msg: msg.from_user.id in user_states and user_states[msg.from_user.id].get("state") == "awaiting_custom_stars")
async def custom_stars_input(message: types.Message):
    try:
        stars = int(message.text.strip())
    except ValueError:
        await send_with_pic2(message, "Пожалуйста, введите целое число.")
        return
    if stars < config["MIN_STARS"]:
        await send_with_pic2(message, f"Минимальное количество звёзд — {config['MIN_STARS']}. Попробуйте ещё раз.")
        return
    if stars > config["MAX_STARS_WITHOUT_KYC"]:
        await send_with_pic2(
            message,
            f"Максимальное количество без KYC — {config['MAX_STARS_WITHOUT_KYC']}.\nПожалуйста, разбейте заказ на несколько частей."
        )
        return
    user_states[message.from_user.id] = {"state": "awaiting_recipient", "stars": stars}
    await send_with_pic2(message, "Теперь введите Telegram @username получателя (без @, только латиница, цифры и _):")

@dp.message(lambda msg: msg.from_user.id in user_states and user_states[msg.from_user.id].get("state") == "awaiting_recipient")
async def recipient_input(message: types.Message):
    state = user_states[message.from_user.id]
    stars = state["stars"]
    raw = message.text.strip().lstrip("@")
    import re
    if not re.fullmatch(r"[a-zA-Z0-9_]{5,}", raw):
        await send_with_pic2(message, "Некорректный формат username. Используйте только латиницу, цифры и _. Минимум 5 символов.")
        return

    total_ton = (Decimal(stars) * config["STAR_PRICE_TON"]).quantize(Decimal("0.01"))
    user_states[message.from_user.id].update({
        "state": "confirming",
        "recipient": raw,
        "total_ton": str(total_ton)
    })
    text = (
        f"📦 Сводка заказа:\n"
        f"• Звёзды: {stars} ⭐\n"
        f"• Получатель: @{raw}\n"
        f"• Сумма к оплате: {total_ton} TON\n\n"
        f"Подтвердите создание счёта:"
    )
    kb = InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text="✅ Подтвердить", callback_data="confirm_order")],
        [InlineKeyboardButton(text="❌ Отменить", callback_data="cancel_order")]
    ])
    photo = FSInputFile(PIC2_PATH)
    await message.answer_photo(photo, caption=text, reply_markup=kb)

@dp.callback_query(lambda c: c.data == "confirm_order")
async def confirm_order(callback: types.CallbackQuery):
    state = user_states.pop(callback.from_user.id, None)
    if not state or state["state"] != "confirming":
        await callback.answer("Время сессии истекло. Начните заново /start", show_alert=True)
        return

    stars = state["stars"]
    recipient = state["recipient"]
    try:
        payment_info = await generate_payment(
            user_id=callback.from_user.id,
            username=callback.from_user.username or "unknown",
            stars=stars,
            recipient=recipient
        )
    except Exception as e:
        logger.error(f"Ошибка создания платежа: {e}")
        await callback.message.delete()
        photo = FSInputFile(PIC2_PATH)
        await callback.message.answer_photo(photo, caption="Произошла ошибка при создании счёта. Попробуйте позже.")
        await callback.answer()
        return

    text = (
        f"🧾 Счёт создан!\n\n"
        f"📤 Адрес: <code>{payment_info['address']}</code>\n"
        f"💰 Сумма: {payment_info['amount_ton']} TON\n"
        f"📝 Комментарий (memo): <code>{payment_info['comment']}</code>\n\n"
        f"🔗 <a href='{payment_info['deep_link']}'>Оплатить одним нажатием (Tonkeeper/Tonhub)</a>\n\n"
        f"Ожидаем поступление средств. Статус можно проверить командой /status"
    )
    await callback.message.delete()
    photo = FSInputFile(PIC2_PATH)
    await callback.message.answer_photo(photo, caption=text, parse_mode="HTML")
    await callback.answer()

@dp.callback_query(lambda c: c.data == "cancel_order")
async def cancel_order(callback: types.CallbackQuery):
    user_states.pop(callback.from_user.id, None)
    await callback.message.delete()
    photo = FSInputFile(PIC2_PATH)
    await callback.message.answer_photo(photo, caption="Заказ отменён. Начните заново: /start")
    await callback.answer()

async def delivery_dispatcher():
    while True:
        paid_orders = await get_orders_by_status("Paid")
        for order in paid_orders:
            await update_order_status(order["id"], "Processing")
            success = await buy_stars_without_kyc(order["id"])
            if success:
                try:
                    await bot.send_message(
                        order["user_id"],
                        f"✨ Звёзды успешно отправлены на @{order['recipient']}!\nID заказа: {order['id'][:8]}"
                    )
                except Exception as e:
                    logger.error(f"Не удалось уведомить пользователя {order['user_id']}: {e}")
            else:
                try:
                    await bot.send_message(
                        order["user_id"],
                        f"❌ Ошибка доставки звёзд. ID заказа: {order['id'][:8]}"
                    )
                except Exception as e:
                    logger.error(f"Не удалось уведомить об ошибке {order['user_id']}: {e}")
        await asyncio.sleep(15)

async def main():
    global bot
    await init_db()
    keep_alive()
    bot = Bot(token=config["BOT_TOKEN"])

    asyncio.create_task(payment_monitor_task())
    asyncio.create_task(expire_old_orders())
    asyncio.create_task(delivery_dispatcher())

    await dp.start_polling(bot)

if __name__ == "__main__":
    asyncio.run(main())