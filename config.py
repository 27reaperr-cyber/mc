from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
import os

from dotenv import load_dotenv

BASE_DIR = Path(__file__).resolve().parent

load_dotenv(BASE_DIR / ".env")


@dataclass(frozen=True)
class Config:
    bot_token: str
    max_servers: int
    server_ram_min: str
    server_ram_max: str
    servers_dir: Path
    servers_json: Path
    users_db: Path


def load_config() -> Config:
    bot_token = os.getenv("BOT_TOKEN", "").strip()
    max_servers = int(os.getenv("MAX_SERVERS", "5"))
    server_ram_min = os.getenv("SERVER_RAM_MIN", "1G")
    server_ram_max = os.getenv("SERVER_RAM_MAX", "2G")

    return Config(
        bot_token=bot_token,
        max_servers=max_servers,
        server_ram_min=server_ram_min,
        server_ram_max=server_ram_max,
        servers_dir=BASE_DIR / "servers",
        servers_json=BASE_DIR / "servers.json",
        users_db=BASE_DIR / "users.db",
    )
