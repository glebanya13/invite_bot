# invite-bot

Telegram-бот для приглашения участников в группы/каналы через Telethon.

## Установка

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
```

## Настройка

1. Скопируйте `config.example.json` в `config.json`.
2. Укажите `api_id` и `api_hash` с [my.telegram.org](https://my.telegram.org).
3. Запустите `python app.py` и авторизуйте сессию.

## Запуск

```bash
python app.py
```

Сессии сохраняются в `sessions/`, логи — в `logs/`, прогресс — в `progress/`.
