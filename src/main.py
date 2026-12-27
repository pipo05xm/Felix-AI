import os
import json
import uuid
import calendar
from datetime import datetime, date, timedelta
from zoneinfo import ZoneInfo

from dotenv import load_dotenv
from telegram import (
    Update, ReplyKeyboardMarkup, InlineKeyboardButton, InlineKeyboardMarkup
)
from telegram.ext import (
    Application, CommandHandler, MessageHandler, CallbackQueryHandler,
    ContextTypes, filters
)

from .notes import NotesStore
from .settings import SettingsStore, CHARACTERS, REACTIONS, style_text

BASE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
load_dotenv(os.path.join(BASE_DIR, ".env"))

TOKEN = os.getenv("BOT_TOKEN")
OWNER_TELEGRAM_ID = os.getenv("OWNER_TELEGRAM_ID")
try:
    OWNER_TELEGRAM_ID = int(OWNER_TELEGRAM_ID) if OWNER_TELEGRAM_ID else None
except ValueError:
    OWNER_TELEGRAM_ID = None

TASKS_FILE = os.path.join(BASE_DIR, "tasks.json")
STATS_FILE = os.path.join(BASE_DIR, "stats.json")
# Система уведомлений об обновлениях
APP_VERSION = "1.1"
UPDATES_FILE = os.path.join(BASE_DIR, "updates.json")
UPDATE_COOLDOWN = timedelta(hours=24)

UPDATE_TEXT = (
    "🔄 Феликс обновился до версии 1.1!\n\n"
    "➕ Мы добавили:\n"
    "• Систему заметок.\n"
    "• Улучшенную систему напоминаний.\n"
    "• Настройку характера и стиля общения.\n"
    "• Возможность прикреплять дополнительную информацию к задачам.\n\n"
    "➖ Мы убрали:\n"
    "• Анекдоты.\n"
    "• Ненужный контент.\n\n"
    "Феликс стал полезнее, удобнее и немного умнее. 😎"
)
MOSCOW = ZoneInfo("Europe/Moscow")

notes_store = NotesStore(os.path.join(BASE_DIR, "notes.json"))
settings_store = SettingsStore(os.path.join(BASE_DIR, "settings.json"))

MENU = [
    ["➕ Новая задача", "✏️ Изменить задачу"],
    ["🗑 Удалить задачу", "📋 Мои задачи"],
    ["📝 Заметки", "⚙️ Настройка Феликса"],
    ["📊 Статистика"],
]
WEEKDAYS = ["Пн", "Вт", "Ср", "Чт", "Пт", "Сб", "Вс"]
MONTHS = ["января", "февраля", "марта", "апреля", "мая", "июня",
          "июля", "августа", "сентября", "октября", "ноября", "декабря"]
GREETINGS = ["Хеллоу!", "Бонжур!", "Салам алейкум!", "Намасте!", "Конничива!", "Ола!"]


# -------------------- Общие утилиты --------------------

def now():
    return datetime.now(MOSCOW)

def localize_dt(value):
    """Старые даты без часового пояса считаем московским временем."""
    parsed = datetime.fromisoformat(value)
    if parsed.tzinfo is None:
        return parsed.replace(tzinfo=MOSCOW)
    return parsed.astimezone(MOSCOW)

def fmt_dt(value):
    if isinstance(value, str):
        value = localize_dt(value)
    return f"{value.day} {MONTHS[value.month - 1]} {value.year} в {value:%H:%M}"

def private_chat(update):
    return bool(update.effective_chat and update.effective_chat.type == "private")

async def require_private(update):
    if private_chat(update):
        return True
    if update.effective_message:
        await update.effective_message.reply_text(
            "Феликс 1.1 работает только в личных чатах. Групповой режим появится в версии 1.2."
        )
    return False

def main_keyboard():
    return ReplyKeyboardMarkup(MENU, resize_keyboard=True)

def clear_action(context):
    # Не очищаем user_data целиком: это могло бы затронуть другие пользовательские данные.
    for key in (
        "flow", "task_id", "task_text", "chat_id", "user_id", "action",
        "selected_date", "selected_hour", "selected_minute",
        "picker_stage", "calendar_month", "minute_page",
        "note_action", "note_id", "setup_stage"
    ):
        context.user_data.pop(key, None)

def load_json(path, default):
    if not os.path.exists(path):
        return default
    try:
        with open(path, "r", encoding="utf-8") as f:
            return json.load(f)
    except (OSError, json.JSONDecodeError):
        return default

def save_json(path, data):
    temp = path + ".tmp"
    with open(temp, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)
    os.replace(temp, path)
async def check_update(update, context):
    user_id = str(update.effective_user.id)
    data = load_json(UPDATES_FILE, {})

    if not isinstance(data, dict):
        data = {}

    users = data.setdefault("users", {})
    user_data = users.get(user_id, {})

    if user_data.get("version") == APP_VERSION:
        return

    last_sent = user_data.get("last_sent")

    if last_sent:
        try:
            last_time = localize_dt(last_sent)
            if now() - last_time < UPDATE_COOLDOWN:
                return
        except (ValueError, TypeError):
            pass

    await update.effective_message.reply_text(UPDATE_TEXT)

    users[user_id] = {
        "version": APP_VERSION,
        "last_sent": now().isoformat()
    }

    save_json(UPDATES_FILE, data)
def load_tasks():
    tasks = load_json(TASKS_FILE, [])
    if not isinstance(tasks, list):
        return []
    changed = False
    for task in tasks:
        if not isinstance(task, dict):
            continue
        if "user_id" not in task and OWNER_TELEGRAM_ID is not None:
            task["user_id"] = OWNER_TELEGRAM_ID
            changed = True
        task.setdefault("completed", False)
        task.setdefault("postpone_count", 0)
        task.setdefault("created_at", now().isoformat())
        task.setdefault("note_id", None)
    if changed:
        save_tasks(tasks)
    return tasks

def save_tasks(tasks):
    save_json(TASKS_FILE, tasks)

def belongs_to_user(task, user_id):
    return str(task.get("user_id", "")) == str(user_id)

def get_user_tasks(user_id, include_completed=False):
    return [
        t for t in load_tasks()
        if belongs_to_user(t, user_id) and (include_completed or not t.get("completed"))
    ]

def find_task(task_id, user_id):
    return next((t for t in load_tasks()
                 if t.get("id") == task_id and belongs_to_user(t, user_id)), None)

def update_stats(user_id, field, amount=1):
    data = load_json(STATS_FILE, {})
    key = str(user_id)
    data.setdefault(key, {"created": 0, "completed": 0, "postponed": 0, "deleted": 0})
    data[key][field] = int(data[key].get(field, 0)) + amount
    save_json(STATS_FILE, data)

def get_stats(user_id):
    data = load_json(STATS_FILE, {})
    return data.get(str(user_id), {"created": 0, "completed": 0, "postponed": 0, "deleted": 0})

def remove_task_job(application, task_id):
    if application.job_queue:
        for job in application.job_queue.get_jobs_by_name(task_id):
            job.schedule_removal()


# -------------------- Календарь --------------------

def calendar_keyboard(month_date):
    year, month = month_date.year, month_date.month
    today = now().date()
    rows = [[InlineKeyboardButton(
        f"{MONTHS[month - 1].capitalize()} {year}", callback_data="picker:noop"
    )]]
    rows.append([InlineKeyboardButton(d, callback_data="picker:noop") for d in WEEKDAYS])
    for week in calendar.monthcalendar(year, month):
        row = []
        for n in week:
            if n == 0:
                row.append(InlineKeyboardButton(" ", callback_data="picker:noop"))
            else:
                selected = date(year, month, n)
                label = str(n) if selected >= today else "·"
                callback = f"cal:day:{selected.isoformat()}" if selected >= today else "picker:noop"
                row.append(InlineKeyboardButton(label, callback_data=callback))
        rows.append(row)
    rows.append([
        InlineKeyboardButton("◀️", callback_data="cal:prev"),
        InlineKeyboardButton("Отмена", callback_data="picker:cancel"),
        InlineKeyboardButton("▶️", callback_data="cal:next"),
    ])
    return InlineKeyboardMarkup(rows)

def hour_keyboard():
    rows = []
    for start in range(0, 24, 4):
        rows.append([InlineKeyboardButton(f"{h:02d}", callback_data=f"hour:{h:02d}")
                     for h in range(start, start + 4)])
    rows.append([
        InlineKeyboardButton("◀️ Назад", callback_data="picker:back_date"),
        InlineKeyboardButton("Отмена", callback_data="picker:cancel")
    ])
    return InlineKeyboardMarkup(rows)

def minute_keyboard(page=0):
    start, end = page * 20, min(page * 20 + 20, 60)
    rows = []
    for row_start in range(start, end, 4):
        rows.append([InlineKeyboardButton(f"{m:02d}", callback_data=f"minute:{m:02d}")
                     for m in range(row_start, min(row_start + 4, end))])
    nav = []
    if page:
        nav.append(InlineKeyboardButton("◀️", callback_data=f"minpage:{page - 1}"))
    nav.append(InlineKeyboardButton(f"{page + 1}/3", callback_data="picker:noop"))
    if page < 2:
        nav.append(InlineKeyboardButton("▶️", callback_data=f"minpage:{page + 1}"))
    rows.append(nav)
    rows.append([
        InlineKeyboardButton("◀️ Назад", callback_data="picker:back_hour"),
        InlineKeyboardButton("Отмена", callback_data="picker:cancel")
    ])
    return InlineKeyboardMarkup(rows)

def confirm_keyboard():
    return InlineKeyboardMarkup([
        [InlineKeyboardButton("✅ Подтвердить", callback_data="picker:confirm")],
        [InlineKeyboardButton("◀️ Назад", callback_data="picker:back_minute"),
         InlineKeyboardButton("Отмена", callback_data="picker:cancel")]
    ])

def selected_datetime(context):
    d = date.fromisoformat(context.user_data["selected_date"])
    t = datetime.strptime(
        f"{context.user_data['selected_hour']}:{context.user_data['selected_minute']}",
        "%H:%M"
    ).time()
    return datetime.combine(d, t).replace(tzinfo=MOSCOW)

async def show_calendar_message(update, context, text="📅 Выбери дату:"):
    context.user_data["picker_stage"] = "date"
    context.user_data["calendar_month"] = now().date().replace(day=1)
    await update.effective_message.reply_text(
        text, reply_markup=calendar_keyboard(context.user_data["calendar_month"])
    )

async def show_calendar_query(query, context, text="📅 Выбери дату:"):
    context.user_data["picker_stage"] = "date"
    context.user_data.setdefault("calendar_month", now().date().replace(day=1))
    await query.edit_message_text(text, reply_markup=calendar_keyboard(context.user_data["calendar_month"]))

async def show_hours(query, context):
    context.user_data["picker_stage"] = "hour"
    d = date.fromisoformat(context.user_data["selected_date"])
    await query.edit_message_text(
        f"📅 Дата: {d:%d.%m.%Y}\n\n🕒 Выбери час:",
        reply_markup=hour_keyboard()
    )

async def show_minutes(query, context, page=0):
    context.user_data["picker_stage"] = "minute"
    context.user_data["minute_page"] = page
    await query.edit_message_text(
        f"📅 {date.fromisoformat(context.user_data['selected_date']):%d.%m.%Y}\n"
        f"🕒 Час: {context.user_data['selected_hour']:02d}\n\nВыбери минуты:",
        reply_markup=minute_keyboard(page)
    )

async def show_confirmation(query, context):
    context.user_data["picker_stage"] = "confirm"
    await query.edit_message_text(
        "Проверь дату и время:\n\n"
        f"📅 {fmt_dt(selected_datetime(context))}\n\nВсё правильно?",
        reply_markup=confirm_keyboard()
    )

async def begin_picker(update, context, flow, task_id=None):
    context.user_data["flow"] = flow
    context.user_data["task_id"] = task_id
    for k in ("selected_date", "selected_hour", "selected_minute"):
        context.user_data.pop(k, None)
    await show_calendar_message(update, context)


# -------------------- Напоминания --------------------

def schedule_reminder(application, task):
    if not application.job_queue or task.get("completed"):
        return
    task_id = task.get("id")
    if not task_id:
        return
    remove_task_job(application, task_id)
    try:
        reminder_time = localize_dt(task["time"])
    except (KeyError, TypeError, ValueError):
        print(f"Некорректное время задачи {task_id}")
        return
    seconds = (reminder_time - now()).total_seconds()
    if seconds > 0:
        application.job_queue.run_once(send_reminder, when=seconds, data=task_id, name=task_id)

def restore_reminders(application):
    for task in load_tasks():
        if not task.get("completed"):
            schedule_reminder(application, task)
    print("Напоминания восстановлены")

def reaction_line(user_id, count):
    mode = settings_store.get(user_id).get("reaction", "Обычный")
    if mode == "Спокойный":
        return "Напоминаю о задаче. Всё получится."
    if mode == "Злой":
        lines = [
            "План опять пережил перенос. Впечатляющая стойкость.",
            "Задача уже начинает думать, что её тут поселили.",
            "Ещё перенос — и задаче понадобится отдельный календарь."
        ]
    else:
        lines = [
            "Ну что, выполняем или опять откладываем? 😏",
            "Задача всё ещё ждёт. Терпение у неё железное.",
            "Кажется, вы с этой задачей давно знакомы."
        ]
    return lines[min(max(count - 1, 0), len(lines) - 1)]

async def send_reminder(context):
    task_id = context.job.data
    task = next((t for t in load_tasks() if t.get("id") == task_id), None)
    if not task or task.get("completed"):
        return
    user_id = task.get("user_id")
    count = int(task.get("postpone_count", 0))
    buttons = [
        [InlineKeyboardButton("✅ Сделано", callback_data=f"done:{task_id}"),
         InlineKeyboardButton("🔄 В процессе", callback_data=f"progress:{task_id}")],
        [InlineKeyboardButton("⏰ Отложить", callback_data=f"postpone:{task_id}")]
    ]
    if count >= 3:
        buttons.append([InlineKeyboardButton("🗑 Удалить задачу", callback_data=f"delete_reminder:{task_id}")])
    intro = style_text(settings_store.get(user_id).get("character", "Джарвис"), "reminder")
    await context.bot.send_message(
        chat_id=task["chat_id"],
        text=f"{intro}\n\n⏰ Пора заняться задачей:\n{task['text']}\n\n{reaction_line(user_id, count)}",
        reply_markup=InlineKeyboardMarkup(buttons)
    )

async def reschedule_relative(application, task, delay):
    task["time"] = (now() + delay).isoformat()
    tasks = load_tasks()
    for item in tasks:
        if item.get("id") == task["id"] and belongs_to_user(item, task.get("user_id")):
            item.update(task)
            break
    save_tasks(tasks)
    schedule_reminder(application, task)


# -------------------- Работа с задачами --------------------

async def new_task(update, context):
    clear_action(context)
    context.user_data["action"] = "new_text"
    await update.effective_message.reply_text(
        "📝 Напиши, что нужно сделать.\nНапример: Сходить на тренировку.\nДля отмены напиши «Отмена».",
        reply_markup=main_keyboard()
    )

async def edit_task(update, context):
    tasks = get_user_tasks(update.effective_user.id)
    if not tasks:
        await update.effective_message.reply_text("У тебя пока нет активных задач.")
        return
    keyboard = [[InlineKeyboardButton("✏️ " + t.get("text", "Без названия")[:35],
                                      callback_data="edit_" + t["id"])] for t in tasks]
    await update.effective_message.reply_text("Какую задачу изменить?",
                                               reply_markup=InlineKeyboardMarkup(keyboard))

async def delete_task(update, context):
    tasks = get_user_tasks(update.effective_user.id)
    if not tasks:
        await update.effective_message.reply_text("Удалять пока нечего.")
        return
    keyboard = [[InlineKeyboardButton("🗑 " + t.get("text", "Без названия")[:35],
                                      callback_data="delete_" + t["id"])] for t in tasks]
    await update.effective_message.reply_text("Какую задачу удалить?",
                                               reply_markup=InlineKeyboardMarkup(keyboard))

async def show_tasks(update, context):
    tasks = get_user_tasks(update.effective_user.id)
    if not tasks:
        await update.effective_message.reply_text("📭 У тебя пока нет задач.")
        return
    lines = ["📋 ТВОИ ЗАДАЧИ:\n"]
    for i, task in enumerate(tasks, 1):
        try:
            when = localize_dt(task["time"]).strftime("%d.%m.%Y в %H:%M")
        except (KeyError, TypeError, ValueError):
            when = "дата неизвестна"
        lines.append(f"{i}. {task.get('text', 'Без названия')}\n📅 {when}")
        if task.get("note_id"):
            lines.append("📝 Есть прикреплённая заметка")
        lines.append("")
    await update.effective_message.reply_text("\n".join(lines))

async def finish_picker(query, context):
    flow = context.user_data.get("flow")
    chosen = selected_datetime(context)
    if chosen <= now():
        context.user_data["picker_stage"] = "hour"
        await query.edit_message_text("Это время уже прошло. Выбери другое.\n\n🕒 Выбери час:",
                                      reply_markup=hour_keyboard())
        return
    tasks = load_tasks()
    user_id = query.from_user.id
    if flow == "new":
        task = {
            "id": uuid.uuid4().hex[:10], "text": context.user_data["task_text"],
            "time": chosen.isoformat(), "chat_id": context.user_data["chat_id"],
            "user_id": user_id, "completed": False, "created_at": now().isoformat(),
            "postpone_count": 0, "note_id": None
        }
        tasks.append(task)
        save_tasks(tasks)
        update_stats(user_id, "created")
        schedule_reminder(context.application, task)
        clear_action(context)
        await query.edit_message_text(
            f"✅ Задача сохранена!\n\n📝 {task['text']}\n📅 {fmt_dt(chosen)}\n\nФеликс напомнит вовремя."
        )
        return
    task_id = context.user_data.get("task_id")
    task = next((t for t in tasks if t.get("id") == task_id and belongs_to_user(t, user_id)), None)
    if task is None:
        clear_action(context)
        await query.edit_message_text("Задача не найдена или недоступна.")
        return
    task["time"] = chosen.isoformat()
    if flow == "postpone":
        task["postpone_count"] = int(task.get("postpone_count", 0)) + 1
        update_stats(user_id, "postponed")
    if flow == "edit":
        task["text"] = context.user_data.get("task_text", task.get("text", ""))
    save_tasks(tasks)
    schedule_reminder(context.application, task)
    clear_action(context)
    if flow == "postpone":
        response = f"⏰ Перенёс. Новое время: {fmt_dt(chosen)}"
    else:
        response = f"✅ Задача изменена.\n\n📝 {task['text']}\n📅 {fmt_dt(chosen)}"
    await query.edit_message_text(response)


# -------------------- Заметки --------------------

async def show_notes(update, context):
    user_id = update.effective_user.id
    notes = notes_store.list_notes(user_id)
    keyboard = [[InlineKeyboardButton("➕ Создать заметку", callback_data="note:new")]]
    for note in notes[:30]:
        keyboard.append([InlineKeyboardButton("📝 " + note["text"][:40],
                                              callback_data="note:open:" + note["id"])])
    await update.effective_message.reply_text(
        "📝 Твои заметки:" if notes else "📝 Пока заметок нет. Создай первую.",
        reply_markup=InlineKeyboardMarkup(keyboard)
    )

async def create_note_prompt(update, context):
    clear_action(context)
    context.user_data["note_action"] = "create"
    await update.effective_message.reply_text("Напиши текст заметки. Для отмены — «Отмена».")

async def open_note(query, user_id, note_id):
    note = notes_store.get(user_id, note_id)
    if not note:
        await query.edit_message_text("Заметка не найдена.")
        return
    keyboard = InlineKeyboardMarkup([
        [InlineKeyboardButton("✏️ Изменить", callback_data=f"note:edit:{note_id}"),
         InlineKeyboardButton("🗑 Удалить", callback_data=f"note:delete:{note_id}")],
        [InlineKeyboardButton("🔗 Прикрепить к задаче", callback_data=f"note:attach:{note_id}")],
        [InlineKeyboardButton("◀️ К заметкам", callback_data="note:list")]
    ])
    await query.edit_message_text("📝 ЗАМЕТКА\n\n" + note["text"], reply_markup=keyboard)

async def attach_note_prompt(query, user_id, note_id):
    tasks = get_user_tasks(user_id)
    if not tasks:
        await query.edit_message_text("Нет активных задач, к которым можно прикрепить заметку.")
        return
    keyboard = [[InlineKeyboardButton(t.get("text", "Без названия")[:35],
                                      callback_data=f"note:attachto:{note_id}:{t['id']}")]
                for t in tasks]
    keyboard.append([InlineKeyboardButton("Отмена", callback_data=f"note:open:{note_id}")])
    await query.edit_message_text("К какой задаче прикрепить заметку?",
                                  reply_markup=InlineKeyboardMarkup(keyboard))


# -------------------- Настройки --------------------

async def settings_menu(update, context):
    s = settings_store.get(update.effective_user.id)
    keyboard = [
        [InlineKeyboardButton("🎭 Выбрать характер", callback_data="settings:character")],
        [InlineKeyboardButton("⚡ Режим реакции", callback_data="settings:reaction")]
    ]
    await update.effective_message.reply_text(
        f"⚙️ НАСТРОЙКИ ФЕЛИКСА\n\nХарактер: {s['character']}\nРеакция: {s['reaction']}",
        reply_markup=InlineKeyboardMarkup(keyboard)
    )

async def show_character_picker(query, setup=False):
    rows = [[InlineKeyboardButton(name, callback_data=f"setchar:{name}")]
            for name in CHARACTERS]
    rows.append([InlineKeyboardButton("Пропустить" if setup else "Назад",
                                      callback_data="setup:skip" if setup else "settings:back")])
    await query.edit_message_text("Выбери характер Феликса:",
                                  reply_markup=InlineKeyboardMarkup(rows))

async def show_reaction_picker(query, setup=False):
    rows = [[InlineKeyboardButton(name, callback_data=f"setreaction:{name}")]
            for name in REACTIONS]
    rows.append([InlineKeyboardButton("Пропустить" if setup else "Назад",
                                      callback_data="setup:skip" if setup else "settings:back")])
    await query.edit_message_text("Выбери режим реакции:",
                                  reply_markup=InlineKeyboardMarkup(rows))

async def start(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not await require_private(update):
        return
    clear_action(context)
    await check_update(update, context)
    user_id = update.effective_user.id
    s = settings_store.get(user_id)
    if not s.get("setup_done"):
        keyboard = InlineKeyboardMarkup([[
            InlineKeyboardButton("Да, настроить", callback_data="setup:yes"),
            InlineKeyboardButton("Нет, позже", callback_data="setup:no")
        ]])
        await update.effective_message.reply_text(
            f"{__import__('random').choice(GREETINGS)} Я Феликс.\n"
            "Твои задачи под моим контролем 😎\n\nХочешь сразу выбрать мой характер?",
            reply_markup=keyboard
        )
        return
    await update.effective_message.reply_text(
        "С возвращением! Что будем делать?",
        reply_markup=main_keyboard()
    )


# -------------------- Статистика --------------------

async def show_stats(update, context):
    s = get_stats(update.effective_user.id)
    await update.effective_message.reply_text(
        "📊 ТВОЯ СТАТИСТИКА\n\n"
        f"🆕 Создано задач: {s['created']}\n"
        f"✅ Выполнено: {s['completed']}\n"
        f"⏰ Переносов: {s['postponed']}\n"
        f"🗑 Удалено: {s['deleted']}",
        reply_markup=main_keyboard()
    )


# -------------------- Команды и текстовые сообщения --------------------

async def note_command(update, context):
    if not await require_private(update):
        return
    text = " ".join(context.args).strip()
    if not text:
        context.user_data["note_action"] = "create"
        await update.effective_message.reply_text("Напиши текст заметки следующим сообщением.")
        return
    note = notes_store.create(update.effective_user.id, text)
    await update.effective_message.reply_text(f"📝 Заметка сохранена:\n\n{note['text']}")

async def menu(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not await require_private(update):
        return
    message = (update.effective_message.text or "").strip()
    user_id = update.effective_user.id

    if message.lower() == "отмена":
        clear_action(context)
        await update.effective_message.reply_text("Действие отменено.", reply_markup=main_keyboard())
        return

    if message == "➕ Новая задача":
        await new_task(update, context); return
    if message == "✏️ Изменить задачу":
        clear_action(context); await edit_task(update, context); return
    if message == "🗑 Удалить задачу":
        clear_action(context); await delete_task(update, context); return
    if message == "📋 Мои задачи":
        clear_action(context); await show_tasks(update, context); return
    if message == "📝 Заметки":
        clear_action(context); await show_notes(update, context); return
    if message == "⚙️ Настройка Феликса":
        clear_action(context); await settings_menu(update, context); return
    if message == "📊 Статистика":
        clear_action(context); await show_stats(update, context); return

    note_action = context.user_data.get("note_action")
    if note_action in ("create", "edit"):
        if not message:
            await update.effective_message.reply_text("Заметка не может быть пустой.")
            return
        if note_action == "create":
            notes_store.create(user_id, message)
            response = "📝 Заметка сохранена."
        else:
            notes_store.update(user_id, context.user_data.get("note_id"), message)
            response = "✅ Заметка обновлена."
        context.user_data.pop("note_action", None)
        context.user_data.pop("note_id", None)
        await update.effective_message.reply_text(response, reply_markup=main_keyboard())
        return

    action = context.user_data.get("action")
    if action in ("new_text", "edit_text"):
        if not message:
            await update.effective_message.reply_text("Название задачи не может быть пустым.")
            return
        context.user_data["task_text"] = message
        if action == "new_text":
            context.user_data["chat_id"] = update.effective_chat.id
            context.user_data["user_id"] = user_id
            await begin_picker(update, context, "new")
        else:
            context.user_data["action"] = None
            await begin_picker(update, context, "edit", context.user_data.get("task_id"))
        return

    await update.effective_message.reply_text("Выбери действие в меню.", reply_markup=main_keyboard())


# -------------------- Inline-кнопки --------------------

async def button_handler(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    if query.message and query.message.chat.type != "private":
        await query.answer("Групповой режим появится в Felix 1.2.", show_alert=True)
        return
    data = query.data or ""
    user_id = query.from_user.id
    await query.answer()

    if data == "picker:noop":
        return
    if data == "picker:cancel":
        clear_action(context)
        await query.edit_message_text("Действие отменено.")
        return

    if data in ("cal:prev", "cal:next"):
        current = context.user_data.get("calendar_month", now().date().replace(day=1))
        month = current.month + (-1 if data == "cal:prev" else 1)
        year = current.year
        if month == 0:
            month, year = 12, year - 1
        elif month == 13:
            month, year = 1, year + 1
        context.user_data["calendar_month"] = date(year, month, 1)
        await query.edit_message_reply_markup(reply_markup=calendar_keyboard(context.user_data["calendar_month"]))
        return

    if data.startswith("cal:day:"):
        chosen_date = date.fromisoformat(data.split(":", 2)[2])
        if chosen_date < now().date():
            await query.edit_message_text(
                "Эта дата уже прошла. Выбери дату ещё раз.",
                reply_markup=calendar_keyboard(context.user_data.get(
                    "calendar_month", now().date().replace(day=1)
                ))
            )
            return
        context.user_data["selected_date"] = chosen_date.isoformat()
        await show_hours(query, context); return
    if data.startswith("hour:"):
        context.user_data["selected_hour"] = int(data.split(":")[1])
        await show_minutes(query, context, 0); return
    if data.startswith("minpage:"):
        await show_minutes(query, context, int(data.split(":")[1])); return
    if data.startswith("minute:"):
        context.user_data["selected_minute"] = int(data.split(":")[1])
        await show_confirmation(query, context); return
    if data == "picker:back_date":
        await show_calendar_query(query, context); return
    if data == "picker:back_hour":
        await show_hours(query, context); return
    if data == "picker:back_minute":
        await show_minutes(query, context, context.user_data.get("minute_page", 0)); return
    if data == "picker:confirm":
        await finish_picker(query, context); return

    if data.startswith("done:"):
        task_id = data.split(":", 1)[1]
        task = find_task(task_id, user_id)
        if not task or task.get("completed"):
            await query.edit_message_text("Эта задача уже завершена или недоступна."); return
        tasks = load_tasks()
        for item in tasks:
            if item.get("id") == task_id and belongs_to_user(item, user_id):
                item["completed"] = True
                break
        save_tasks(tasks)
        update_stats(user_id, "completed")
        remove_task_job(context.application, task_id)
        await query.edit_message_text("✅ Выполнено! Можно вычеркнуть это из списка."); return

    if data.startswith("progress:"):
        task = find_task(data.split(":", 1)[1], user_id)
        if not task or task.get("completed"):
            await query.edit_message_text("Задача не найдена или уже завершена."); return
        await reschedule_relative(context.application, task, timedelta(hours=1))
        await query.edit_message_text("🔄 Хорошо. Считаю, что ты в процессе. Напомню через час."); return

    if data.startswith("postpone:"):
        task = find_task(data.split(":", 1)[1], user_id)
        if not task or task.get("completed"):
            await query.edit_message_text("Задача не найдена или уже завершена."); return
        keyboard = InlineKeyboardMarkup([
            [InlineKeyboardButton("30 минут", callback_data=f"delay:30:{task['id']}"),
             InlineKeyboardButton("1 час", callback_data=f"delay:60:{task['id']}")],
            [InlineKeyboardButton("2 часа", callback_data=f"delay:120:{task['id']}")]
        ])
        await query.edit_message_text("На сколько отложить?", reply_markup=keyboard); return

    if data.startswith("delay:"):
        _, minutes, task_id = data.split(":", 2)
        task = find_task(task_id, user_id)
        if not task or task.get("completed"):
            await query.edit_message_text("Задача не найдена или уже завершена."); return
        task["postpone_count"] = int(task.get("postpone_count", 0)) + 1
        tasks = load_tasks()
        for item in tasks:
            if item.get("id") == task_id and belongs_to_user(item, user_id):
                item.update(task); break
        save_tasks(tasks)
        update_stats(user_id, "postponed")
        await reschedule_relative(context.application, task, timedelta(minutes=int(minutes)))
        await query.edit_message_text(f"⏰ Перенёс на {minutes} минут. Не потеряй задачу из виду."); return

    if data.startswith("delete_reminder:"):
        task_id = data.split(":", 1)[1]
        task = find_task(task_id, user_id)
        if not task:
            await query.edit_message_text("Задача не найдена."); return
        save_tasks([t for t in load_tasks() if not (t.get("id") == task_id and belongs_to_user(t, user_id))])
        update_stats(user_id, "deleted")
        remove_task_job(context.application, task_id)
        await query.edit_message_text("🗑 Задача удалена."); return

    if data.startswith("delete_"):
        task_id = data[7:]
        task = find_task(task_id, user_id)
        if not task:
            await query.edit_message_text("Задача не найдена или недоступна."); return
        save_tasks([t for t in load_tasks() if not (t.get("id") == task_id and belongs_to_user(t, user_id))])
        update_stats(user_id, "deleted")
        remove_task_job(context.application, task_id)
        await query.edit_message_text("🗑 Задача удалена."); return

    if data.startswith("edit_"):
        task_id = data[5:]
        task = find_task(task_id, user_id)
        if not task:
            await query.edit_message_text("Задача не найдена или недоступна."); return
        clear_action(context)
        context.user_data["action"] = "edit_text"
        context.user_data["task_id"] = task_id
        await query.edit_message_text("✏️ Напиши новый текст задачи.\n\nСейчас: " + task.get("text", "Без названия")); return

    # Заметки
    if data == "note:new":
        clear_action(context)
        context.user_data["note_action"] = "create"
        await query.edit_message_text("Напиши текст новой заметки:"); return
    if data == "note:list":
        notes = notes_store.list_notes(user_id)
        rows = [[InlineKeyboardButton("➕ Создать заметку", callback_data="note:new")]]
        rows += [[InlineKeyboardButton("📝 " + n["text"][:40], callback_data=f"note:open:{n['id']}")]
                 for n in notes[:30]]
        await query.edit_message_text("📝 Твои заметки:", reply_markup=InlineKeyboardMarkup(rows)); return
    if data.startswith("note:open:"):
        await open_note(query, user_id, data.split(":", 2)[2]); return
    if data.startswith("note:edit:"):
        note_id = data.split(":", 2)[2]
        if not notes_store.get(user_id, note_id):
            await query.edit_message_text("Заметка не найдена."); return
        context.user_data["note_action"] = "edit"
        context.user_data["note_id"] = note_id
        await query.edit_message_text("Напиши новый текст заметки:"); return
    if data.startswith("note:delete:"):
        note_id = data.split(":", 2)[2]
        if not notes_store.delete(user_id, note_id):
            await query.edit_message_text("Заметка не найдена."); return
        # Убираем ссылку на удалённую заметку из задач этого пользователя.
        tasks = load_tasks()
        for t in tasks:
            if belongs_to_user(t, user_id) and t.get("note_id") == note_id:
                t["note_id"] = None
        save_tasks(tasks)
        await query.edit_message_text("🗑 Заметка удалена."); return
    if data.startswith("note:attach:"):
        note_id = data.split(":", 2)[2]
        await attach_note_prompt(query, user_id, note_id); return
    if data.startswith("note:attachto:"):
        _, _, note_id, task_id = data.split(":", 3)
        if not notes_store.get(user_id, note_id):
            await query.edit_message_text("Заметка не найдена."); return
        task = find_task(task_id, user_id)
        if not task:
            await query.edit_message_text("Задача не найдена."); return
        task["note_id"] = note_id
        tasks = load_tasks()
        for t in tasks:
            if t.get("id") == task_id and belongs_to_user(t, user_id):
                t["note_id"] = note_id
        save_tasks(tasks)
        await query.edit_message_text("🔗 Заметка прикреплена к задаче."); return

    # Настройки / первое знакомство
    if data == "setup:yes":
        context.user_data["first_setup"] = True
        await show_character_picker(query, setup=True); return
    if data == "setup:no" or data == "setup:skip":
        settings_store.update(user_id, setup_done=True)
        await query.edit_message_text("Хорошо, настройки можно изменить в меню «Настройка Феликса».")
        await query.message.reply_text("Выбирай, что будем делать:", reply_markup=main_keyboard()); return
    if data.startswith("setchar:"):
        name = data.split(":", 1)[1]
        if name not in CHARACTERS:
            await query.edit_message_text("Неизвестный характер."); return
        settings_store.update(user_id, character=name)
        if context.user_data.get("setup_stage") == "character":
            context.user_data["setup_stage"] = "reaction"
            await show_reaction_picker(query, setup=True)
        elif context.user_data.get("first_setup"):
            context.user_data["first_setup"] = False
            await show_reaction_picker(query, setup=True)
        else:
            await query.edit_message_text(f"🎭 Характер изменён: {name}")
        return
    if data.startswith("setreaction:"):
        mode = data.split(":", 1)[1]
        if mode not in REACTIONS:
            await query.edit_message_text("Неизвестный режим."); return
        settings_store.update(user_id, reaction=mode, setup_done=True)
        context.user_data.pop("first_setup", None)
        await query.edit_message_text(f"⚡ Режим реакции: {mode}")
        await query.message.reply_text("Настройки сохранены. Выбирай действие:", reply_markup=main_keyboard()); return
    if data == "settings:character":
        await show_character_picker(query); return
    if data == "settings:reaction":
        await show_reaction_picker(query); return
    if data == "settings:back":
        s = settings_store.get(user_id)
        await query.edit_message_text(
            f"⚙️ НАСТРОЙКИ ФЕЛИКСА\n\nХарактер: {s['character']}\nРеакция: {s['reaction']}",
            reply_markup=InlineKeyboardMarkup([
                [InlineKeyboardButton("🎭 Выбрать характер", callback_data="settings:character")],
                [InlineKeyboardButton("⚡ Режим реакции", callback_data="settings:reaction")]
            ])
        ); return

    # Неизвестные callback_data уже получили обычный query.answer() выше.
    await query.edit_message_text("Эта кнопка больше не поддерживается. Открой меню заново.")


def main():
    if not TOKEN:
        print("Ошибка: не найден BOT_TOKEN в файле .env")
        return
    if OWNER_TELEGRAM_ID is None:
        print("Предупреждение: OWNER_TELEGRAM_ID не указан. Старые задачи без user_id не будут перенесены автоматически.")
    application = Application.builder().token(TOKEN).build()
    private_filter = filters.ChatType.PRIVATE
    application.add_handler(CommandHandler("start", start, filters=private_filter))
    application.add_handler(CommandHandler("note", note_command, filters=private_filter))
    application.add_handler(CallbackQueryHandler(button_handler))
    application.add_handler(MessageHandler(private_filter & filters.TEXT & ~filters.COMMAND, menu))
    restore_reminders(application)
    print("Феликс 1.1 запущен!")
    application.run_polling()


if __name__ == "__main__":
    main()
