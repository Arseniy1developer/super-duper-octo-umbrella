# -*- coding: utf-8 -*-
import aiosqlite
from pathlib import Path
from datetime import datetime

DB_PATH = Path(__file__).parent / "orders.db"

async def init_db():
    async with aiosqlite.connect(DB_PATH) as db:
        await db.execute("""
            CREATE TABLE IF NOT EXISTS orders (
                id TEXT PRIMARY KEY,
                user_id INTEGER NOT NULL,
                username TEXT,
                stars INTEGER NOT NULL,
                total_ton TEXT NOT NULL,
                recipient TEXT NOT NULL,
                status TEXT DEFAULT 'Awaiting Payment',
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                tx_hash TEXT,
                paid_at TIMESTAMP
            )
        """)
        await db.commit()

async def create_order(order_id: str, user_id: int, username: str, stars: int, total_ton: str, recipient: str):
    async with aiosqlite.connect(DB_PATH) as db:
        await db.execute(
            "INSERT INTO orders (id, user_id, username, stars, total_ton, recipient) VALUES (?, ?, ?, ?, ?, ?)",
            (order_id, user_id, username, stars, total_ton, recipient)
        )
        await db.commit()

async def get_order(order_id: str) -> dict | None:
    async with aiosqlite.connect(DB_PATH) as db:
        db.row_factory = aiosqlite.Row
        cursor = await db.execute("SELECT * FROM orders WHERE id = ?", (order_id,))
        row = await cursor.fetchone()
        return dict(row) if row else None

async def get_user_orders(user_id: int, limit: int = 3):
    async with aiosqlite.connect(DB_PATH) as db:
        db.row_factory = aiosqlite.Row
        cursor = await db.execute(
            "SELECT * FROM orders WHERE user_id = ? ORDER BY created_at DESC LIMIT ?",
            (user_id, limit)
        )
        return [dict(row) for row in await cursor.fetchall()]

async def update_order_status(order_id: str, status: str, tx_hash: str = None):
    async with aiosqlite.connect(DB_PATH) as db:
        if tx_hash:
            await db.execute(
                "UPDATE orders SET status = ?, tx_hash = ?, paid_at = ? WHERE id = ?",
                (status, tx_hash, datetime.utcnow(), order_id)
            )
        else:
            await db.execute("UPDATE orders SET status = ? WHERE id = ?", (status, order_id))
        await db.commit()

async def get_orders_by_status(status: str):
    async with aiosqlite.connect(DB_PATH) as db:
        db.row_factory = aiosqlite.Row
        cursor = await db.execute("SELECT * FROM orders WHERE status = ?", (status,))
        return [dict(row) for row in await cursor.fetchall()]

async def get_stats():
    async with aiosqlite.connect(DB_PATH) as db:
        db.row_factory = aiosqlite.Row
        cursor = await db.execute("SELECT COUNT(*) as cnt, SUM(stars) as total_stars, SUM(total_ton) as total_ton FROM orders WHERE status = 'Completed'")
        row = await cursor.fetchone()
        return dict(row) if row else {"cnt": 0, "total_stars": 0, "total_ton": 0}