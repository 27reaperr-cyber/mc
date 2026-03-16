# Minecraft Hosting Bot

Минималистичный Telegram-бот для управления Minecraft серверами на VPS.

## Установка зависимостей

Локально:

```bash
pip install -r requirements.txt
```

## Настройка .env

Создайте файл `.env` в корне проекта:

```env
BOT_TOKEN=PUT_TELEGRAM_TOKEN
MAX_SERVERS=5
SERVER_RAM_MIN=1G
SERVER_RAM_MAX=2G
```

## Запуск бота локально

```bash
python bot.py
```

## Docker

Сборка и запуск контейнера:

```bash
docker build -t mc-bot .
docker run -d --env-file .env mc-bot
```

## Примечания

- Серверы создаются и хранятся в `./servers/`.
- База пользователей хранится в `users.db`.
- Для Paper и Vanilla используется автоматическое скачивание последних версий.
- Для Spigot используется BuildTools. На хосте должны быть установлены Java и Git.
- Бот выводит IP через локальный сетевой интерфейс (может отличаться от публичного IP при NAT).
