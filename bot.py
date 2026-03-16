from __future__ import annotations

import asyncio
import sqlite3
from datetime import datetime
from typing import List

from telegram import InlineKeyboardButton, InlineKeyboardMarkup, Update
from telegram.ext import (
    ApplicationBuilder,
    CallbackQueryHandler,
    CommandHandler,
    ContextTypes,
)

from config import load_config
from server_manager import ServerManager
from utils import get_local_ip, setup_logging

config = load_config()
manager = ServerManager()


def init_db() -> None:
    config.users_db.parent.mkdir(parents=True, exist_ok=True)
    with sqlite3.connect(config.users_db) as conn:
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS users (
                user_id INTEGER PRIMARY KEY,
                username TEXT,
                registered_at TEXT,
                role TEXT
            )
            """
        )
        conn.commit()


def register_user(user_id: int, username: str) -> None:
    with sqlite3.connect(config.users_db) as conn:
        cur = conn.cursor()
        cur.execute("SELECT user_id FROM users WHERE user_id = ?", (user_id,))
        if cur.fetchone() is None:
            cur.execute(
                "INSERT INTO users (user_id, username, registered_at, role) VALUES (?, ?, ?, ?)",
                (user_id, username, datetime.utcnow().isoformat(), "user"),
            )
            conn.commit()


def main_menu_text() -> str:
    servers = manager.list_servers()
    total = len(servers)
    running = sum(1 for s in servers if s.get("status") == "running")
    return (
        "Minecraft Server Manager\n\n"
        f"Servers: {total}\n"
        f"Running: {running}"
    )


def main_menu_keyboard() -> InlineKeyboardMarkup:
    buttons = [
        [InlineKeyboardButton("Servers", callback_data="menu_servers")],
        [InlineKeyboardButton("Create Server", callback_data="menu_create")],
    ]
    return InlineKeyboardMarkup(buttons)


def servers_menu_text() -> str:
    servers = manager.list_servers()
    lines = ["Servers", ""]
    if not servers:
        lines.append("No servers")
    else:
        for s in servers:
            lines.append(f"{s['name']} — {s['status']}")
    return "\n".join(lines)


def servers_menu_keyboard() -> InlineKeyboardMarkup:
    servers = manager.list_servers()
    buttons: List[List[InlineKeyboardButton]] = []
    for s in servers:
        buttons.append([InlineKeyboardButton(s["name"], callback_data=f"server:{s['name']}")])
    buttons.append([InlineKeyboardButton("Back", callback_data="menu_main")])
    return InlineKeyboardMarkup(buttons)


def create_menu_text() -> str:
    return "Create Server\n\nChoose type"


def create_menu_keyboard() -> InlineKeyboardMarkup:
    buttons = [
        [InlineKeyboardButton("Paper", callback_data="create:paper")],
        [InlineKeyboardButton("Vanilla", callback_data="create:vanilla")],
        [InlineKeyboardButton("Spigot", callback_data="create:spigot")],
        [InlineKeyboardButton("Back", callback_data="menu_main")],
    ]
    return InlineKeyboardMarkup(buttons)


def server_menu_text(name: str) -> str:
    server = manager.get_server(name)
    if not server:
        return "Server not found"
    return (
        f"Server: {server['name']}\n"
        f"Status: {server['status']}"
    )


def server_menu_keyboard(name: str) -> InlineKeyboardMarkup:
    buttons = [
        [InlineKeyboardButton("Start", callback_data=f"action:start:{name}")],
        [InlineKeyboardButton("Stop", callback_data=f"action:stop:{name}")],
        [InlineKeyboardButton("Restart", callback_data=f"action:restart:{name}")],
        [InlineKeyboardButton("Logs", callback_data=f"action:logs:{name}")],
        [InlineKeyboardButton("Delete", callback_data=f"action:delete:{name}")],
        [InlineKeyboardButton("Back", callback_data="menu_servers")],
    ]
    return InlineKeyboardMarkup(buttons)


async def cmd_start(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    init_db()
    user = update.effective_user
    if user:
        register_user(user.id, user.username or "")
    await update.message.reply_text(main_menu_text(), reply_markup=main_menu_keyboard())


async def on_callback(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    query = update.callback_query
    if not query:
        return
    await query.answer()

    data = query.data or ""
    if data == "menu_main":
        await query.edit_message_text(main_menu_text(), reply_markup=main_menu_keyboard())
        return
    if data == "menu_servers":
        await query.edit_message_text(servers_menu_text(), reply_markup=servers_menu_keyboard())
        return
    if data == "menu_create":
        await query.edit_message_text(create_menu_text(), reply_markup=create_menu_keyboard())
        return
    if data.startswith("create:"):
        server_type = data.split(":", 1)[1]
        try:
            server = manager.create_server(server_type)
            ip = get_local_ip()
            text = (
                f"Server created: {server['name']}\n"
                f"Type: {server.get('type', server_type)}\n"
                f"Status: {server['status']}\n"
                f"IP: {ip}\n"
                f"Port: {server['port']}"
            )
            await query.edit_message_text(text, reply_markup=server_menu_keyboard(server["name"]))
        except Exception as exc:
            await query.edit_message_text(
                f"Error: {exc}", reply_markup=create_menu_keyboard()
            )
        return
    if data.startswith("server:"):
        name = data.split(":", 1)[1]
        await query.edit_message_text(server_menu_text(name), reply_markup=server_menu_keyboard(name))
        return
    if data.startswith("action:"):
        _, action, name = data.split(":", 2)
        try:
            if action == "start":
                server = manager.start_server(name)
                ip = get_local_ip()
                text = (
                    f"Server: {server['name']}\n"
                    f"Status: {server['status']}\n\n"
                    f"IP: {ip}\n"
                    f"Port: {server['port']}"
                )
                await query.edit_message_text(text, reply_markup=server_menu_keyboard(name))
                return
            if action == "stop":
                server = manager.stop_server(name)
                await query.edit_message_text(
                    f"Server: {server['name']}\nStatus: {server['status']}",
                    reply_markup=server_menu_keyboard(name),
                )
                return
            if action == "restart":
                server = manager.restart_server(name)
                ip = get_local_ip()
                text = (
                    f"Server: {server['name']}\n"
                    f"Status: {server['status']}\n\n"
                    f"IP: {ip}\n"
                    f"Port: {server['port']}"
                )
                await query.edit_message_text(text, reply_markup=server_menu_keyboard(name))
                return
            if action == "logs":
                logs = manager.get_logs(name) or "No logs"
                if len(logs) > 3500:
                    logs = logs[-3500:]
                text = f"Logs (last 20 lines)\n\n{logs}"
                await query.edit_message_text(text, reply_markup=server_menu_keyboard(name))
                return
            if action == "delete":
                manager.delete_server(name)
                await query.edit_message_text(
                    servers_menu_text(), reply_markup=servers_menu_keyboard()
                )
                return
        except Exception as exc:
            await query.edit_message_text(
                f"Error: {exc}", reply_markup=server_menu_keyboard(name)
            )


def run() -> None:
    setup_logging()
    if not config.bot_token:
        raise RuntimeError("BOT_TOKEN is not set")
    application = ApplicationBuilder().token(config.bot_token).build()
    application.add_handler(CommandHandler("start", cmd_start))
    application.add_handler(CallbackQueryHandler(on_callback))
    application.run_polling()


if __name__ == "__main__":
    run()
