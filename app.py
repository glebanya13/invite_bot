import asyncio
import json
import logging
import os
import random
import sys
from datetime import datetime
from pathlib import Path
from typing import Optional

import pandas as pd
from telethon import TelegramClient, utils
from telethon.tl import functions, types
from telethon.tl.functions.channels import InviteToChannelRequest
from telethon.tl.functions.messages import AddChatUserRequest
from telethon.tl.functions.channels import GetParticipantRequest
from telethon.tl.types import Channel, Chat, InputPeerUser
from telethon.errors import (
    ChatAdminRequiredError,
    ChatWriteForbiddenError,
    ChannelPrivateError,
    FloodWaitError,
    InputUserDeactivatedError,
    PeerFloodError,
    SessionPasswordNeededError,
    UserAlreadyParticipantError,
    UserBannedInChannelError,
    UserNotMutualContactError,
    UserNotParticipantError,
    UserPrivacyRestrictedError,
    UsernameInvalidError,
    UsernameNotOccupiedError,
)

# ─────────────────────── Цвета ──────────────────────────────────
try:
    from colorama import Fore, Style, init as _cinit
    _cinit(autoreset=True)
    CY = Fore.CYAN
    GR = Fore.GREEN
    YL = Fore.YELLOW
    RD = Fore.RED
    WH = Fore.WHITE
    RS = Style.RESET_ALL
    BR = Style.BRIGHT
except ImportError:
    CY = GR = YL = RD = WH = RS = BR = ""

# ─────────────────────── Пути ────────────────────────────────────
SESSIONS_DIR  = Path("sessions")
LOGS_DIR      = Path("logs")
PROGRESS_DIR  = Path("progress")
CONFIG_FILE   = Path("config.json")

SESSIONS_DIR.mkdir(exist_ok=True)
LOGS_DIR.mkdir(exist_ok=True)
PROGRESS_DIR.mkdir(exist_ok=True)

# ─────────────────────── Конфиг ─────────────────────────────────

def load_config() -> dict:
    if CONFIG_FILE.exists():
        try:
            return json.loads(CONFIG_FILE.read_text(encoding="utf-8"))
        except Exception:
            pass
    return {}


def save_config(cfg: dict) -> None:
    CONFIG_FILE.write_text(json.dumps(cfg, indent=2, ensure_ascii=False), encoding="utf-8")


def get_privacy_mode() -> bool:
    """GDPR-режим: минимизация персональных данных в выгрузках."""
    cfg = load_config()
    # По умолчанию включен: безопаснее для новых запусков.
    return bool(cfg.get("gdpr_mode", True))


def set_privacy_mode(enabled: bool) -> None:
    cfg = load_config()
    cfg["gdpr_mode"] = enabled
    save_config(cfg)


def get_api_creds() -> tuple[int, str]:
    """Возвращает (api_id, api_hash). Спрашивает один раз и сохраняет."""
    cfg = load_config()
    if "api_id" in cfg and "api_hash" in cfg:
        return int(cfg["api_id"]), cfg["api_hash"]

    print(f"\n{YL}Первый запуск — введите API-ключи (получить на my.telegram.org){RS}")
    api_id_s = input("  api_id  : ").strip()
    api_hash = input("  api_hash: ").strip()

    try:
        api_id = int(api_id_s)
    except ValueError:
        print(f"{RD}api_id должен быть числом.{RS}")
        sys.exit(1)

    cfg["api_id"]   = api_id
    cfg["api_hash"] = api_hash
    save_config(cfg)
    print(f"{GR}✓ Ключи сохранены в config.json{RS}")
    return api_id, api_hash

# ─────────────────────── Логирование ────────────────────────────

def make_logger(name: str) -> logging.Logger:
    ts  = datetime.now().strftime("%Y%m%d_%H%M%S")
    fmt = logging.Formatter("%(asctime)s | %(levelname)-8s | %(message)s", "%H:%M:%S")

    fh = logging.FileHandler(LOGS_DIR / f"{name}_{ts}.log", encoding="utf-8")
    fh.setFormatter(fmt)
    ch = logging.StreamHandler(sys.stdout)
    ch.setFormatter(fmt)

    log = logging.getLogger(f"{name}_{ts}")
    log.setLevel(logging.INFO)
    log.addHandler(fh)
    log.addHandler(ch)
    logging.getLogger("telethon").setLevel(logging.WARNING)
    return log

# ─────────────────────── UI helpers ─────────────────────────────

def clear_screen() -> None:
    os.system("cls" if os.name == "nt" else "clear")


def banner() -> None:
    sessions = list(SESSIONS_DIR.glob("*.session"))
    cfg      = load_config()
    api_str  = str(cfg.get("api_id", "не задан"))
    gdpr_str = "ON" if bool(cfg.get("gdpr_mode", True)) else "OFF"

    print(f"{CY}{BR}")
    print("╔══════════════════════════════════════════════════╗")
    print("║        TELEGRAM INVITE ASSISTANT  v2.0           ║")
    print(f"║  api_id: {api_str:<10s}  сессий: {len(sessions):<3d}  GDPR: {gdpr_str:<3s}      ║")
    print("╚══════════════════════════════════════════════════╝")
    print(RS)


def section(title: str) -> None:
    pad = "─" * (48 - len(title) - 4)
    print(f"{CY}──●{GR}{BR}{title}{RS}{CY}{pad}─{RS}")


def opt(num: str, label: str) -> None:
    print(f"    {CY}[{num}]{RS} {label}")


def show_menu() -> None:
    clear_screen()
    banner()

    section("LOGIN MENU")
    opt("1", "Авторизоваться (добавить сессию)")
    opt("2", "Список сессий")
    opt("3", "Удалить сессию")
    print()

    section("SCRAPER MENU")
    opt("4", "Скрапинг участников группы / канала  →  Excel")
    print()

    section("ADDER MENU")
    opt("5", "Добавить участников в группу / канал (Excel, ротация сессий)")
    opt("9", "Добавить из Excel в групповой чат (invite / @группы)")
    print()

    section("CHECKER MENU")
    opt("6", "Проверить активность всех сессий")
    print()

    section("SETTINGS")
    opt("7", "Сменить api_id / api_hash")
    opt("8", "GDPR режим (минимизация данных): вкл/выкл")
    opt("0", "Выход")
    print()

# ─────────────────────── Сессии ─────────────────────────────────

def list_sessions() -> list[Path]:
    return sorted(SESSIONS_DIR.glob("*.session"))


def pick_session(prompt: str = "Выберите сессию") -> Optional[Path]:
    sessions = list_sessions()
    if not sessions:
        print(f"\n{YL}Нет сохранённых сессий. Сначала авторизуйтесь [1].{RS}")
        return None

    print(f"\n{CY}Доступные сессии:{RS}")
    for i, s in enumerate(sessions, 1):
        print(f"  {CY}[{i}]{RS} {s.stem}")

    raw = input(f"\n{prompt} (номер): ").strip()
    try:
        idx = int(raw) - 1
        if 0 <= idx < len(sessions):
            return sessions[idx]
    except ValueError:
        pass

    print(f"{RD}Неверный выбор.{RS}")
    return None


def session_client(session_path: Path, api_id: int, api_hash: str) -> TelegramClient:
    return TelegramClient(str(session_path.with_suffix("")), api_id, api_hash)


def pick_sessions_multi(prompt: str = "Выберите сессии") -> list[Path]:
    """Выбор нескольких сессий для ротации."""
    sessions = list_sessions()
    if not sessions:
        print(f"\n{YL}Нет сохранённых сессий. Сначала авторизуйтесь [1].{RS}")
        return []

    print(f"\n{CY}Доступные сессии:{RS}")
    for i, s in enumerate(sessions, 1):
        print(f"  {CY}[{i}]{RS} {s.stem}")
    print(f"  {CY}[*]{RS} Все сессии")

    raw = input(f"\n{prompt} (номера через запятую или *): ").strip()
    if raw == "*":
        return sessions

    selected: list[Path] = []
    for part in raw.split(","):
        part = part.strip()
        try:
            idx = int(part) - 1
            if 0 <= idx < len(sessions) and sessions[idx] not in selected:
                selected.append(sessions[idx])
        except ValueError:
            pass

    if not selected:
        print(f"{RD}Неверный выбор.{RS}")
    return selected


# ─────────────────────── Прогресс ────────────────────────────────

def _progress_path(target: str) -> Path:
    safe = "".join(c if c.isalnum() else "_" for c in target)
    return PROGRESS_DIR / f"{safe}.json"


def _load_progress(target: str) -> set[str]:
    p = _progress_path(target)
    if p.exists():
        try:
            data = json.loads(p.read_text(encoding="utf-8"))
            return set(data.get("processed", []))
        except Exception:
            pass
    return set()


def _save_progress(target: str, processed: set[str]) -> None:
    _progress_path(target).write_text(
        json.dumps({"processed": sorted(processed)}, ensure_ascii=False),
        encoding="utf-8",
    )


# ─────────────────────── [1] Авторизация ────────────────────────

async def action_login() -> None:
    api_id, api_hash = get_api_creds()

    print(f"\n{CY}═══ Авторизация новой сессии ═══{RS}")
    phone = input("Номер телефона (+7...): ").strip()

    safe   = "".join(filter(str.isdigit, phone))
    path   = SESSIONS_DIR / f"session_{safe}"
    client = TelegramClient(str(path), api_id, api_hash)

    await client.connect()

    if await client.is_user_authorized():
        me = await client.get_me()
        print(f"{GR}✓ Сессия уже активна: @{me.username or me.first_name} (id={me.id}){RS}")
        await client.disconnect()
        return

    # Запрос кода: явно разрешаем доставку в приложение Telegram (allow_app_hash, current_number)
    phone_code_hash = None
    pkey = utils.parse_phone(phone) or phone
    try:
        sent = await client(functions.auth.SendCodeRequest(
            phone,
            client.api_id,
            client.api_hash,
            types.CodeSettings(allow_app_hash=True, current_number=True),
        ))
    except Exception as exc:
        print(f"{RD}Ошибка запроса кода: {exc}{RS}")
        await client.disconnect()
        return

    if isinstance(sent, types.auth.SentCodeSuccess):
        print(f"{RD}Неожиданный ответ (уже вошли?). Попробуйте снова.{RS}")
        await client.disconnect()
        return
    if sent.phone_code_hash:
        phone_code_hash = sent.phone_code_hash
        client._phone = pkey
        client._phone_code_hash[pkey] = phone_code_hash

    code = None
    while not code:
        raw = input("Код из Telegram: ").strip()
        if raw:
            code = raw
            break
        if not phone_code_hash:
            print(f"{RD}Нет hash для повторной отправки. Введите номер заново.{RS}")
            await client.disconnect()
            return
        try:
            sent = await client(functions.auth.ResendCodeRequest(pkey, phone_code_hash))
            if getattr(sent, "phone_code_hash", None):
                phone_code_hash = sent.phone_code_hash
                client._phone_code_hash[pkey] = phone_code_hash
            print(f"{CY}Код отправлен повторно.{RS}")
        except Exception as exc:
            print(f"{RD}Повторная отправка: {exc}{RS}")

    try:
        await client.sign_in(phone, code=code, phone_code_hash=phone_code_hash)
    except SessionPasswordNeededError:
        pwd = input("Облачный пароль (двухфакторная защита): ").strip()
        try:
            await client.sign_in(password=pwd)
        except Exception as exc:
            print(f"{RD}Ошибка входа (неверный пароль?): {exc}{RS}")
            await client.disconnect()
            return
    except Exception as exc:
        print(f"{RD}Ошибка: {exc}{RS}")
        await client.disconnect()
        return

    me = await client.get_me()
    if me is None:
        print(f"{RD}Не удалось получить данные аккаунта. Попробуйте войти снова.{RS}")
        await client.disconnect()
        return
    print(f"{GR}✓ Авторизован: @{me.username or me.first_name} (id={me.id}){RS}")
    print(f"{GR}  Сессия: {path}.session{RS}")
    await client.disconnect()

# ─────────────────────── [2] Список сессий ──────────────────────

async def action_list() -> None:
    sessions = list_sessions()
    if not sessions:
        print(f"\n{YL}Сессий нет.{RS}")
        return

    print(f"\n{CY}Сохранённые сессии ({len(sessions)}):{RS}")
    for s in sessions:
        print(f"  • {s.stem}")

# ─────────────────────── [3] Удалить сессию ─────────────────────

async def action_remove() -> None:
    s = pick_session("Выберите сессию для удаления")
    if not s:
        return

    confirm = input(f"Удалить '{s.stem}'? (да/нет): ").strip().lower()
    if confirm in ("да", "y", "yes"):
        s.unlink(missing_ok=True)
        journal = s.with_suffix(".session-journal")
        if journal.exists():
            journal.unlink()
        print(f"{GR}✓ Сессия удалена.{RS}")
    else:
        print("Отмена.")

# ─────────────────────── [4] Скрапинг ───────────────────────────

async def action_scrape() -> None:
    s = pick_session()
    if not s:
        return

    api_id, api_hash = get_api_creds()
    target = input("Ссылка на группу / канал: ").strip()
    limit_s = input("Лимит участников (Enter = все): ").strip()
    limit   = int(limit_s) if limit_s.isdigit() else None

    client = session_client(s, api_id, api_hash)
    await client.connect()

    if not await client.is_user_authorized():
        print(f"{RD}Сессия не авторизована.{RS}")
        await client.disconnect()
        return

    try:
        entity = await client.get_entity(target)
    except ChannelPrivateError:
        print(f"{RD}Канал / группа приватные или вы не участник.{RS}")
        await client.disconnect()
        return
    except Exception as exc:
        print(f"{RD}Ошибка: {exc}{RS}")
        await client.disconnect()
        return

    title = getattr(entity, "title", target)
    print(f"\n{CY}Скрапинг: «{title}» — пожалуйста, подождите...{RS}")
    gdpr_mode = get_privacy_mode()
    if gdpr_mode:
        print(f"{YL}GDPR режим включен: phone не сохраняется в Excel.{RS}")

    members: list[dict] = []
    try:
        async for user in client.iter_participants(entity, limit=limit):
            # user_id как строка, чтобы Excel не испортил длинное число (научная нотация, потеря точности)
            row = {
                "usernames":   user.username or "",
                "user_id":     str(getattr(user, "id", "")),
                "access_hash": str(getattr(user, "access_hash", "") or ""),
                "first_name":  user.first_name or "",
                "last_name":   user.last_name  or "",
            }
            if not gdpr_mode:
                row["phone"] = user.phone or ""
            members.append(row)
            if len(members) % 100 == 0:
                print(f"  Собрано: {len(members)}", end="\r", flush=True)
    except Exception as exc:
        print(f"\n{RD}Ошибка при скрапинге: {exc}{RS}")

    await client.disconnect()

    if not members:
        print(f"{YL}Участники не найдены или нет доступа.{RS}")
        return

    ts       = datetime.now().strftime("%Y%m%d_%H%M%S")
    out_path = f"members_{ts}.xlsx"
    df_out   = pd.DataFrame(members)
    # колонку user_id записываем как текст, чтобы в Excel не терялась точность
    if "user_id" in df_out.columns:
        df_out["user_id"] = df_out["user_id"].astype(str)
    df_out.to_excel(out_path, index=False)

    with_username = sum(1 for m in members if m["usernames"])
    print(f"\n{GR}✓ Скрапинг завершён.{RS}")
    print(f"  Всего участников:       {len(members)}")
    print(f"  Из них с @username:     {with_username}")
    print(f"  Файл сохранён:          {out_path}")

# ─────────────────────── [5] Добавление ─────────────────────────

async def _add_one(client: TelegramClient, group_entity, user_entity) -> None:
    if isinstance(group_entity, Channel):
        await client(InviteToChannelRequest(channel=group_entity, users=[user_entity]))
    elif isinstance(group_entity, Chat):
        await client(AddChatUserRequest(chat_id=group_entity.id, user_id=user_entity, fwd_limit=50))
    else:
        await client(InviteToChannelRequest(channel=group_entity, users=[user_entity]))


async def _is_member_after_invite(client: TelegramClient, group_entity, user_entity) -> bool:
    """
    Проверка, что пользователь реально состоит в чате после invite.
    Для Channel/Supergroup используем GetParticipantRequest.
    Для обычного Chat надежной быстрой проверки нет — считаем успехом.
    """
    if isinstance(group_entity, Channel):
        # Telegram может обновлять состав участников не мгновенно.
        # Делаем несколько проверок с короткими паузами.
        for pause_s in (0, 2, 5):
            if pause_s:
                await asyncio.sleep(pause_s)
            try:
                await client(GetParticipantRequest(channel=group_entity, participant=user_entity))
                return True
            except UserNotParticipantError:
                continue
            except Exception:
                # Не блокируем работу из-за редких временных ошибок проверки.
                return True
        return False
    return True


FLOOD_WAIT_THRESHOLD = 3600  # > 1 часа = сессия сожжена, не ждём
# Не засыпать на полное время, если Telegram просит слишком долго (инвайты / get_entity).
FLOOD_WAIT_NO_BLOCK = 180


async def _resolve_user(client: TelegramClient, label: str, username: str,
                        uid: str, uhash: str, stats: dict, log) -> Optional[object]:
    """
    Резолвит пользователя для КОНКРЕТНОЙ сессии.
    access_hash привязан к сессии — хеш из Excel другой сессии не подходит.

    Приоритет:
      1) get_entity(username) — актуальный access_hash для этой сессии
      2) user_id: кэш Telethon, затем get_entity(id)
      3) InputPeerUser(id, hash) из Excel — last resort (та же сессия, что скрапила)

    Возвращает entity, None (пропустить) или строку "REMOVE_SESSION".
    """

    # 1) По @username — в приоритете (если в Excel указан)
    if username:
        for attempt in range(1, 4):
            try:
                ent = await client.get_entity(username)
                log.info("  → по @username")
                return ent
            except FloodWaitError as exc:
                if exc.seconds > FLOOD_WAIT_THRESHOLD:
                    log.error("  ⚠ FloodWait %ds (>1ч) — сессия сожжена!", exc.seconds)
                    stats["flood"] += 1
                    return "REMOVE_SESSION"
                if exc.seconds > FLOOD_WAIT_NO_BLOCK:
                    log.warning(
                        "  ⚠ FloodWait %ds — не ждём (> %d с), пробуем по id / дальше",
                        exc.seconds,
                        FLOOD_WAIT_NO_BLOCK,
                    )
                    stats["flood"] += 1
                    break
                log.warning("  FloodWait %ds (попытка %d/3)", exc.seconds, attempt)
                stats["flood"] += 1
                await asyncio.sleep(exc.seconds + 5)
            except (UsernameNotOccupiedError, UsernameInvalidError):
                log.warning("  ⚠ %s — @username не найден, пробуем по id", label)
                break
            except InputUserDeactivatedError:
                log.warning("  ✗ %s — деактивирован", label)
                stats["deactivated"] += 1
                return None
            except Exception as exc:
                log.error("  ✗ %s — ошибка поиска по @username: %s", label, exc)
                stats["error"] += 1
                break

    # 2) По user_id: кэш, затем API
    if uid:
        try:
            entity = await client.get_input_entity(int(uid))
            log.info("  → из кэша сессии (по ID)")
            try:
                await client(functions.users.GetFullUserRequest(entity))
                return entity
            except Exception:
                log.warning("  ⚠ Кэшный entity невалиден — fallback по API")
        except (ValueError, TypeError):
            pass

        for attempt in range(1, 4):
            try:
                ent = await client.get_entity(int(uid))
                log.info("  → по user_id (API)")
                return ent
            except FloodWaitError as exc:
                if exc.seconds > FLOOD_WAIT_THRESHOLD:
                    log.error("  ⚠ FloodWait %ds (>1ч) — сессия сожжена!", exc.seconds)
                    stats["flood"] += 1
                    return "REMOVE_SESSION"
                if exc.seconds > FLOOD_WAIT_NO_BLOCK:
                    log.warning(
                        "  ⚠ FloodWait %ds — не ждём (> %d с), пробуем InputPeer из Excel",
                        exc.seconds,
                        FLOOD_WAIT_NO_BLOCK,
                    )
                    stats["flood"] += 1
                    break
                log.warning("  FloodWait %ds (попытка %d/3)", exc.seconds, attempt)
                stats["flood"] += 1
                await asyncio.sleep(exc.seconds + 5)
            except InputUserDeactivatedError:
                log.warning("  ✗ %s — деактивирован", label)
                stats["deactivated"] += 1
                return None
            except Exception as exc:
                log.error("  ✗ %s — ошибка поиска по id: %s", label, exc)
                stats["error"] += 1
                break

    # 3) InputPeerUser из Excel (работает только для той же сессии, что скрапила)
    if uid and uhash:
        try:
            log.info("  → InputPeerUser из Excel (без гарантии)")
            return InputPeerUser(int(uid), int(uhash))
        except (ValueError, TypeError):
            pass

    stats["not_found"] += 1
    return None


async def _check_already_member(client: TelegramClient, group_entity,
                                user_entity) -> bool:
    """Быстрая проверка: пользователь уже в группе?"""
    if not isinstance(group_entity, Channel):
        return False
    try:
        await client(GetParticipantRequest(channel=group_entity,
                                           participant=user_entity))
        return True
    except UserNotParticipantError:
        return False
    except Exception:
        return False  # не блокируем, просто пробуем добавить


async def add_members_from_excel(*, menu_chat: bool = False) -> None:
    # ── Выбор сессий (ротация) ─────────────────────────────────
    sess_paths = pick_sessions_multi("Выберите сессии для добавления")
    if not sess_paths:
        return

    api_id, api_hash = get_api_creds()

    if menu_chat:
        print(f"\n{CY}Групповой чат:{RS} ссылка-приглашение (t.me/+…, joinchat), @username группы "
              f"или числовой id.\n"
              f"  {YL}Обычная группа до 200 участников и супергруппа поддерживаются.{RS}")
        target = input("Ссылка / invite на чат: ").strip()
    else:
        target = input("Ссылка на группу / канал: ").strip()
    excel_path = input("Путь к Excel файлу (.xlsx): ").strip()

    print(f"\n{CY}─── Настройки безопасности ───{RS}")
    delay_s      = input(f"  Мин. задержка между добавлениями (сек, рек. 35-60) [{CY}45{RS}]: ").strip()
    batch_size_s = input(f"  Добавлений до длинной паузы (рек. 25-30) [{CY}28{RS}]: ").strip()
    long_break_s = input(f"  Длинная пауза (минуты, рек. 15-30)      [{CY}20{RS}]: ").strip()

    try:
        delay = float(delay_s) if delay_s else 45.0
    except ValueError:
        delay = 45.0
    try:
        batch_size = int(batch_size_s) if batch_size_s else 28
    except ValueError:
        batch_size = 28
    try:
        long_break_min = float(long_break_s) if long_break_s else 20.0
    except ValueError:
        long_break_min = 20.0

    if not os.path.isfile(excel_path):
        print(f"{RD}Файл не найден: {excel_path}{RS}")
        return

    try:
        df = pd.read_excel(excel_path, engine="openpyxl")
    except Exception as exc:
        print(f"{RD}Ошибка чтения Excel: {exc}{RS}")
        return

    if "usernames" not in df.columns and "user_id" not in df.columns:
        print(f"{RD}Нужна колонка 'usernames' или 'user_id'.{RS}")
        print(f"  Доступные колонки: {list(df.columns)}")
        return

    has_id   = "user_id"     in df.columns
    has_hash = "access_hash" in df.columns

    # ── Сбор записей ────────────────────────────────────────────
    records: list[tuple[str, str, str, str]] = []
    for _, row in df.iterrows():
        uname = str(row.get("usernames", "") or "").strip().lstrip("@")
        if uname == "nan":
            uname = ""
        uid   = str(row.get("user_id", "") or "").strip() if has_id   else ""
        uhash = str(row.get("access_hash", "") or "").strip() if has_hash else ""
        if uid   == "nan": uid   = ""
        if uhash == "nan": uhash = ""

        if not uname and not uid:
            continue
        label = f"@{uname}" if uname else f"id={uid}"
        records.append((label, uname, uid, uhash))

    # Дедупликация
    seen: set[str] = set()
    deduped: list[tuple[str, str, str, str]] = []
    for rec in records:
        key = rec[2] if rec[2] else rec[1]
        if key not in seen:
            seen.add(key)
            deduped.append(rec)
    records = deduped

    if not records:
        print(f"{YL}Список пользователей пуст.{RS}")
        return

    # ── Загрузка прогресса — пропуск уже обработанных ───────────
    processed_keys = _load_progress(target)
    if processed_keys:
        before = len(records)
        records = [r for r in records if (r[2] or r[1]) not in processed_keys]
        skipped = before - len(records)
        if skipped:
            print(f"{GR}Прогресс загружен: пропущено {skipped} уже обработанных.{RS}")

    total_all = len(records)
    if total_all == 0:
        print(f"{GR}Все пользователи уже обработаны!{RS}")
        return

    by_id_count = sum(1 for r in records if r[2])
    print(f"\n{CY}К добавлению: {total_all} пользователей "
          f"(по ID: {by_id_count}, по username: {total_all - by_id_count}){RS}")
    print(f"{CY}Сессий: {len(sess_paths)}  |  Задержка: {delay:.0f}с (±30%)  |  "
          f"Батч: {batch_size} → пауза {long_break_min:.0f} мин{RS}")

    log = make_logger("adder_chat" if menu_chat else "adder")

    # ── Подключение всех сессий ─────────────────────────────────
    clients: list[TelegramClient] = []
    group_entities: dict[int, object] = {}  # client_id → group entity

    for sp in sess_paths:
        c = session_client(sp, api_id, api_hash)
        await c.connect()
        if not await c.is_user_authorized():
            log.warning("Сессия %s — не авторизована, пропуск", sp.stem)
            await c.disconnect()
            continue
        try:
            ge = await c.get_entity(target)
            clients.append(c)
            group_entities[id(c)] = ge
            me = await c.get_me()
            log.info("Сессия %s — OK (@%s)", sp.stem, me.username or me.first_name)
        except Exception as exc:
            log.warning("Сессия %s — не удалось получить группу: %s", sp.stem, exc)
            await c.disconnect()

    if not clients:
        print(f"{RD}Нет активных сессий для добавления.{RS}")
        return

    ge0 = group_entities[id(clients[0])]
    if menu_chat:
        if isinstance(ge0, Chat):
            print(f"{GR}Цель — обычная группа (чат), добавление через AddChatUser.{RS}")
        elif isinstance(ge0, Channel):
            if getattr(ge0, "megagroup", False):
                print(f"{YL}Цель — супергруппа (как большой «чат»), используется InviteToChannel.{RS}")
            else:
                print(f"{YL}Цель — канал (broadcast). Убедитесь, что нужен именно канал, не чат.{RS}")

    title = getattr(ge0, "title", target)
    log.info("")
    log.info("Цель: «%s»  |  Сессий: %d  |  Участников: %d", title, len(clients), total_all)
    log.info("Задержка: %.0f с (±30%%)  |  Батч: %d → пауза %d мин",
             delay, batch_size, long_break_min)
    log.info("")

    # ── Основной цикл ──────────────────────────────────────────
    stats = {
        "success": 0, "already": 0, "privacy": 0,
        "not_found": 0, "deactivated": 0, "banned": 0,
        "flood": 0, "error": 0, "not_joined": 0,
        "chat_member_add_failed": 0,
    }
    failed_records: list[dict] = []  # все неудачные попытки → Excel-отчёт
    active_clients = list(clients)
    client_idx       = 0
    adds_in_batch    = 0
    consecutive_errs = 0

    for i, (label, username, uid, uhash) in enumerate(records, 1):
        if not active_clients:
            log.error("Нет активных сессий (осталось в очереди: %d). Остановка.",
                      total_all - i + 1)
            break

        user_finished = False
        while not user_finished:
            if not active_clients:
                log.error("Нет активных сессий (осталось в очереди: %d). Остановка.",
                          total_all - i + 1)
                break

            client = active_clients[client_idx % len(active_clients)]
            group_entity = group_entities[id(client)]

            log.info("[%d/%d] %s  (сессия %d/%d)", i, total_all, label,
                     (client_idx % len(active_clients)) + 1, len(active_clients))

            user_entity = await _resolve_user(client, label, username, uid, uhash, stats, log)

            if user_entity == "REMOVE_SESSION":
                log.error("  ⚠ Убираем сессию из ротации (FloodWait > 1ч)")
                active_clients.remove(client)
                await client.disconnect()
                client_idx += 1
                continue

            if user_entity is None:
                failed_records.append({"user": label, "username": username,
                                       "user_id": uid, "reason": "не удалось найти"})
                processed_keys.add(uid or username)
                _save_progress(target, processed_keys)
                if i < total_all:
                    await asyncio.sleep(random.uniform(2, 5))
                user_finished = True
                break

            if await _check_already_member(client, group_entity, user_entity):
                log.info("  ℹ %s — уже участник (пропуск)", label)
                stats["already"] += 1
                processed_keys.add(uid or username)
                _save_progress(target, processed_keys)
                consecutive_errs = 0
                client_idx += 1
                if i < total_all:
                    await asyncio.sleep(random.uniform(1, 3))
                user_finished = True
                break

            added = False
            peer_flood = False
            fail_reason: Optional[str] = None
            retry_other_session = False

            for attempt in range(1, 4):
                try:
                    await _add_one(client, group_entity, user_entity)
                    is_member = await _is_member_after_invite(client, group_entity, user_entity)
                    if is_member:
                        log.info("  ✓ %s — добавлен и виден в канале", label)
                        stats["success"] += 1
                    else:
                        log.warning("  ✗ %s — invite OK, но не появился в чате", label)
                        stats["not_joined"] += 1
                        fail_reason = "invite OK, не появился в чате"
                    added = True
                    consecutive_errs = 0
                    break

                except UserAlreadyParticipantError:
                    log.info("  ℹ %s — уже участник", label)
                    stats["already"] += 1
                    consecutive_errs = 0
                    break

                except (UserPrivacyRestrictedError, UserNotMutualContactError):
                    log.warning("  ✗ %s — приватные настройки", label)
                    stats["privacy"] += 1
                    fail_reason = "приватные настройки"
                    consecutive_errs += 1
                    break

                except UserBannedInChannelError:
                    log.warning("  ✗ %s — заблокирован в канале", label)
                    stats["banned"] += 1
                    fail_reason = "заблокирован в канале"
                    consecutive_errs += 1
                    break

                except InputUserDeactivatedError:
                    log.warning("  ✗ %s — деактивирован", label)
                    stats["deactivated"] += 1
                    fail_reason = "аккаунт деактивирован"
                    consecutive_errs += 1
                    break

                except (ChatAdminRequiredError, ChatWriteForbiddenError) as exc:
                    log.error("  ✗ Нет прав: %s — убираем сессию", exc)
                    stats["error"] += 1
                    fail_reason = f"нет прав: {exc}"
                    active_clients.remove(client)
                    await client.disconnect()
                    break

                except PeerFloodError:
                    stats["flood"] += 1
                    if len(active_clients) > 1:
                        log.error("  ⚠ PeerFlood — убираем сессию из ротации")
                        active_clients.remove(client)
                        await client.disconnect()
                        client_idx += 1
                        peer_flood = True
                        log.info("  ↳ Пробуем следующую сессию для %s", label)
                        retry_other_session = True
                        break
                    log.warning(
                        "  ⚠ PeerFlood — единственная сессия: пропуск (в прогресс), "
                        "длинная пауза перед следующим"
                    )
                    fail_reason = "PeerFlood"
                    consecutive_errs += 1
                    await asyncio.sleep(random.uniform(90, 180))
                    break

                except FloodWaitError as exc:
                    stats["flood"] += 1
                    if exc.seconds > FLOOD_WAIT_THRESHOLD:
                        log.error("  ⚠ FloodWait %ds (>1ч) — убираем сессию", exc.seconds)
                        active_clients.remove(client)
                        await client.disconnect()
                        client_idx += 1
                        peer_flood = True
                        if active_clients:
                            log.info("  ↳ Пробуем следующую сессию для %s", label)
                            retry_other_session = True
                        break
                    if exc.seconds > FLOOD_WAIT_NO_BLOCK:
                        log.warning(
                            "  ⚠ FloodWait %ds — не ждём (> %d с), пропуск добавления",
                            exc.seconds,
                            FLOOD_WAIT_NO_BLOCK,
                        )
                        stats["error"] += 1
                        fail_reason = f"FloodWait {exc.seconds}s"
                        consecutive_errs += 1
                        break
                    log.warning("  ⚠ FloodWait %ds (попытка %d/3)", exc.seconds, attempt)
                    await asyncio.sleep(exc.seconds + 5)
                    if attempt == 3:
                        stats["error"] += 1
                        fail_reason = f"FloodWait x3"
                        consecutive_errs += 1

                except Exception as exc:
                    err_text = str(exc).upper()
                    is_retryable = ("CHAT_MEMBER_ADD_FAILED" in err_text
                                    or "INVALID" in err_text)

                    if is_retryable and attempt == 1 and username:
                        log.warning("  ⚠ %s — ре-резолв по @%s", err_text.split("(")[0].strip(), username)
                        try:
                            user_entity = await client.get_entity(username)
                            continue
                        except Exception as re_exc:
                            log.warning("  ✗ Ре-резолв не удался: %s", re_exc)

                    if "CHAT_MEMBER_ADD_FAILED" in err_text:
                        log.warning("  ✗ %s — CHAT_MEMBER_ADD_FAILED", label)
                        stats["chat_member_add_failed"] += 1
                        fail_reason = "CHAT_MEMBER_ADD_FAILED"
                    else:
                        log.error("  ✗ %s — %s", label, exc)
                        stats["error"] += 1
                        fail_reason = str(exc)
                    consecutive_errs += 1
                    break

            if retry_other_session:
                continue

            if peer_flood and not added:
                fail_reason = fail_reason or "PeerFlood"

            if fail_reason:
                failed_records.append({
                    "user": label, "username": username,
                    "user_id": uid, "reason": fail_reason,
                })

            if not (peer_flood and not added):
                processed_keys.add(uid or username)
                _save_progress(target, processed_keys)
            else:
                log.info("  ℹ %s — PeerFlood на всех сессиях, не в прогрессе", label)

            if consecutive_errs >= 5:
                pause = random.uniform(60, 120)
                log.warning("  ⚠ %d ошибок подряд — авто-пауза %.0f сек", consecutive_errs, pause)
                await asyncio.sleep(pause)
                consecutive_errs = 0

            if added:
                adds_in_batch += 1
                if adds_in_batch >= batch_size:
                    jittered_break = long_break_min * random.uniform(0.8, 1.2)
                    log.info("  ⏸ Батч %d/%d завершён — пауза %.1f мин...",
                             adds_in_batch, batch_size, jittered_break)
                    await asyncio.sleep(jittered_break * 60)
                    adds_in_batch = 0

            if i < total_all and active_clients:
                jittered = delay * random.uniform(0.7, 1.3)
                await asyncio.sleep(jittered)

            client_idx += 1
            user_finished = True

        if not active_clients:
            break

    # ── Отключение ─────────────────────────────────────────────
    for c in clients:
        try:
            await c.disconnect()
        except Exception:
            pass

    # ── Итоги ──────────────────────────────────────────────────
    total_processed = sum(stats.values())

    # Сохранить отчёт о неудачах
    failed_path = None
    if failed_records:
        failed_path = f"failed_{datetime.now().strftime('%Y%m%d_%H%M%S')}.xlsx"
        pd.DataFrame(failed_records).to_excel(failed_path, index=False)

    print(f"\n{CY}{'═' * 48}{RS}")
    print(f"{CY}  ИТОГИ  {RS}")
    print(f"{CY}{'─' * 48}{RS}")
    print(f"  Всего в списке:              {total_all}")
    print(f"  Обработано:                  {total_processed}")
    print(f"  {GR}✓ Успешно добавлено:         {stats['success']}{RS}")
    print(f"    ℹ Уже в группе:              {stats['already']}")
    print(f"  {YL}✗ Приватные настройки:       {stats['privacy']}{RS}")
    print(f"  {YL}✗ Не найдены:                {stats['not_found']}{RS}")
    print(f"  {YL}✗ Деактивированы:            {stats['deactivated']}{RS}")
    print(f"  {YL}✗ Забанены в канале:         {stats['banned']}{RS}")
    print(f"  {RD}⚠ Flood / PeerFlood:        {stats['flood']}{RS}")
    print(f"  {YL}✗ Не вступили после invite:  {stats['not_joined']}{RS}")
    print(f"  {YL}✗ CHAT_MEMBER_ADD_FAILED:    {stats['chat_member_add_failed']}{RS}")
    print(f"  {RD}✗ Прочие ошибки:             {stats['error']}{RS}")
    print(f"{CY}{'═' * 48}{RS}")
    print(f"  Прогресс: {_progress_path(target)}")
    if failed_path:
        print(f"  {RD}Неудачи ({len(failed_records)} шт): {failed_path}{RS}")
    print(f"  Лог: {LOGS_DIR}/")

# ─────────────────────── [6] Проверка сессий ────────────────────

async def action_check() -> None:
    sessions = list_sessions()
    if not sessions:
        print(f"\n{YL}Нет сохранённых сессий.{RS}")
        return

    api_id, api_hash = get_api_creds()
    print(f"\n{CY}Проверка {len(sessions)} сессий...{RS}\n")

    ok = bad = 0
    for sess in sessions:
        client = session_client(sess, api_id, api_hash)
        try:
            await client.connect()
            if await client.is_user_authorized():
                me   = await client.get_me()
                name = me.username or f"{me.first_name or ''} {me.last_name or ''}".strip()
                print(f"  {GR}✓ {sess.stem:<35s}  @{name:<20s}  id={me.id}{RS}")
                ok += 1
            else:
                print(f"  {RD}✗ {sess.stem:<35s}  НЕ АВТОРИЗОВАНА{RS}")
                bad += 1
        except Exception as exc:
            print(f"  {RD}✗ {sess.stem:<35s}  ОШИБКА: {exc}{RS}")
            bad += 1
        finally:
            await client.disconnect()

    print(f"\n  {GR}Активных: {ok}{RS}  |  {RD}Неактивных: {bad}{RS}")

# ─────────────────────── [7] Сменить ключи ──────────────────────

async def action_reset_keys() -> None:
    cfg = load_config()
    print(f"\nТекущий api_id: {cfg.get('api_id', 'не задан')}")
    confirm = input("Сменить api_id / api_hash? (да/нет): ").strip().lower()
    if confirm not in ("да", "y", "yes"):
        print("Отмена.")
        return

    api_id_s = input("Новый api_id:   ").strip()
    api_hash = input("Новый api_hash: ").strip()

    try:
        api_id = int(api_id_s)
    except ValueError:
        print(f"{RD}api_id должен быть числом.{RS}")
        return

    cfg["api_id"]   = api_id
    cfg["api_hash"] = api_hash
    save_config(cfg)
    print(f"{GR}✓ Ключи обновлены.{RS}")


async def action_toggle_gdpr() -> None:
    current = get_privacy_mode()
    print(f"\nТекущий GDPR режим: {'включен' if current else 'выключен'}")
    raw = input("Переключить? (да/нет): ").strip().lower()
    if raw not in ("да", "y", "yes"):
        print("Отмена.")
        return
    set_privacy_mode(not current)
    print(f"{GR}✓ GDPR режим теперь: {'включен' if not current else 'выключен'}{RS}")

# ─────────────────────── Main loop ──────────────────────────────

async def action_add() -> None:
    await add_members_from_excel(menu_chat=False)


async def action_add_chat() -> None:
    await add_members_from_excel(menu_chat=True)


ACTIONS = {
    "1": action_login,
    "2": action_list,
    "3": action_remove,
    "4": action_scrape,
    "5": action_add,
    "6": action_check,
    "7": action_reset_keys,
    "8": action_toggle_gdpr,
    "9": action_add_chat,
}


async def main() -> None:
    while True:
        show_menu()
        choice = input(f"{CY}Choose an Option: {RS}").strip()

        if choice == "0":
            print(f"\n{CY}До свидания!{RS}")
            break

        action = ACTIONS.get(choice)
        if action is None:
            print(f"{YL}Неверный выбор.{RS}")
        else:
            print()
            try:
                await action()
            except KeyboardInterrupt:
                print(f"\n{YL}Прервано пользователем.{RS}")
            except Exception as exc:
                print(f"\n{RD}Критическая ошибка: {exc}{RS}")
                logging.exception("Unhandled error in action %s", choice)

        input(f"\n{CY}Нажмите Enter для продолжения...{RS}")


if __name__ == "__main__":
    asyncio.run(main())
