# -*- coding: utf-8 -*-
import logging
from fragment_api_lib.client import FragmentAPIClient
from config import load_config
from database import update_order_status, get_order

logger = logging.getLogger(__name__)

# Создаём клиент для работы с Fragment API
client = FragmentAPIClient()
config = load_config()

async def buy_stars_without_kyc(order_id: str) -> bool:
    """
    Прямая отправка звёзд без KYC.
    """
    order = await get_order(order_id)
    if not order or order["status"] != "Paid":
        logger.error(f"Заказ {order_id} не готов к доставке (статус: {order.get('status')})")
        return False

    stars = order["stars"]
    recipient = order["recipient"]

    try:
        # Вызываем библиотеку, которая сама всё делает
        response = client.buy_stars_without_kyc(
            username=recipient,
            amount=stars,
            seed=config["SELLER_WALLET_MNEMONIC"]
        )

        if response.get("success"):
            logger.info(f"Успех! Звёзды для {recipient} отправлены. ID заказа: {order_id}. Ответ: {response}")
            await update_order_status(order_id, "Completed")
            return True
        else:
            logger.error(f"Ошибка на стороне Fragment API для заказа {order_id}: {response}")
            await update_order_status(order_id, "Failed")
            return False

    except Exception as e:
        logger.critical(f"Критическая ошибка для заказа {order_id}: {e}", exc_info=True)
        await update_order_status(order_id, "Failed")
        return False