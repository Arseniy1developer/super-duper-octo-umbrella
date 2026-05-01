# -*- coding: utf-8 -*-
import os
from dotenv import load_dotenv
from decimal import Decimal

load_dotenv()

def load_config():
    config = {
        "BOT_TOKEN": os.getenv("BOT_TOKEN"),
        "SELLER_WALLET_MNEMONIC": os.getenv("SELLER_WALLET_MNEMONIC"),
        "SELLER_WALLET_ADDRESS": os.getenv("SELLER_WALLET_ADDRESS"),
        "TONCENTER_API_KEY": os.getenv("TONCENTER_API_KEY"),
        "MIN_STARS": int(os.getenv("MIN_STARS", 50)),
        "MAX_STARS_WITHOUT_KYC": int(os.getenv("MAX_STARS_WITHOUT_KYC", 2500)),
        "STAR_PRICE_TON": Decimal(os.getenv("STAR_PRICE_TON", "0.01417")),
    }

    # Простая валидация наличия обязательных полей
    required = ["BOT_TOKEN", "SELLER_WALLET_MNEMONIC", "SELLER_WALLET_ADDRESS", "TONCENTER_API_KEY"]
    for key in required:
        if not config.get(key):
            raise ValueError(f"Отсутствует обязательная переменная окружения: {key}")

    return config