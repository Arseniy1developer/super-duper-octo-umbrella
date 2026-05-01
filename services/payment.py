# -*- coding: utf-8 -*-
import asyncio
import logging
from uuid import uuid4
from decimal import Decimal
import httpx
from config import load_config
from database import create_order, get_order, update_order_status, get_orders_by_status

logger = logging.getLogger(__name__)

config = load_config()
TONCENTER_URL = "https://toncenter.com/api/v2"

async def generate_payment(user_id: int, username: str, stars: int, recipient: str):
    """Создаёт платёжное задание и возвращает информацию для пользователя."""
    total_ton = (Decimal(stars) * config["STAR_PRICE_TON"]).quantize(Decimal("0.01"))
    order_id = str(uuid4())
    await create_order(order_id, user_id, username, stars, str(total_ton), recipient)
    nano_amount = int(total_ton * 1_000_000_000)  # 1 TON = 10^9 наноTOН
    deep_link = f"ton://transfer/{config['SELLER_WALLET_ADDRESS']}?amount={nano_amount}&text={order_id}"
    return {
        "order_id": order_id,
        "address": config["SELLER_WALLET_ADDRESS"],
        "amount_ton": str(total_ton),
        "comment": order_id,
        "deep_link": deep_link,
        "stars": stars,
        "recipient": recipient
    }

async def check_payment(order_id: str) -> bool:
    """Проверяет поступление платежа через TonCenter API."""
    order = await get_order(order_id)
    if not order or order["status"] != "Awaiting Payment":
        return False

    # Пагинация или ограничение по времени? Для простоты запрашиваем последние 10 транзакций
    params = {
        "address": config["SELLER_WALLET_ADDRESS"],
        "limit": 10,
        "api_key": config["TONCENTER_API_KEY"],
    }
    async with httpx.AsyncClient() as client:
        try:
            resp = await client.get(f"{TONCENTER_URL}/getTransactions", params=params, timeout=10)
            resp.raise_for_status()
            data = resp.json()
            if not data.get("ok"):
                return False
            for tx in data["result"]:
                # Ищем входящую транзакцию с нужным комментарием
                in_msg = tx.get("in_msg")
                if not in_msg or in_msg.get("destination") != config["SELLER_WALLET_ADDRESS"]:
                    continue
                comment = in_msg.get("message", "")
                if comment == order_id:
                    # Проверяем сумму (в нанотонах) с погрешностью ±0.01 TON
                    value_nano = int(in_msg["value"])
                    expected_nano = int(Decimal(order["total_ton"]) * 1_000_000_000)
                    delta = abs(value_nano - expected_nano)
                    if delta <= 10_000_000:  # 0.01 TON = 10^7 нанотонов
                        return True
            return False
        except Exception as e:
            logger.error(f"Ошибка при проверке платежа {order_id}: {e}")
            return False

async def payment_monitor_task():
    """Фоновый процесс мониторинга ожидающих платежей."""
    while True:
        try:
            pending = await get_orders_by_status("Awaiting Payment")
            for order in pending:
                if await check_payment(order["id"]):
                    await update_order_status(order["id"], "Paid")
                    logger.info(f"Платёж для заказа {order['id']} получен. Запуск доставки звёзд.")
                    # Уведомление пользователя и запуск доставки происходит в колбеке обработчика
        except Exception as e:
            logger.error(f"Ошибка в мониторинге платежей: {e}")
        await asyncio.sleep(10)

async def expire_old_orders():
    """Помечает просроченные заказы (1 час)."""
    from datetime import datetime, timedelta
    while True:
        try:
            pending = await get_orders_by_status("Awaiting Payment")
            now = datetime.utcnow()
            for order in pending:
                created = datetime.fromisoformat(order["created_at"])
                if now - created > timedelta(hours=1):
                    await update_order_status(order["id"], "Expired")
        except Exception as e:
            logger.error(f"Ошибка при обработке просроченных заказов: {e}")
        await asyncio.sleep(60)