from zoneinfo import ZoneInfo
import os
import json
import uuid
import calendar
import inspect
from datetime import datetime, date
MOSCOW_TZ = ZoneInfo("Europe/Moscow")

from dotenv import load_dotenv
from telegram import (
    Update,
    ReplyKeyboardMarkup,
    InlineKeyboardButton,
    InlineKeyboardMarkup,
)
from telegram.ext import (
    Application,
    CommandHandler,
    MessageHandler,
    CallbackQueryHandler,
    ContextTypes,
    filters,
)

from jokes import get_joke_of_day, get_next_joke


# --------------------------------------------------
# Настройки
# --------------------------------------------------

BASE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
load_dotenv(os.path.join(BASE_DIR, ".env"))

TOKEN = os.getenv("BOT_TOKEN")
OWNER_TELEGRAM_ID = os.getenv("OWNER_TELEGRAM_ID")

try:
    OWNER_TELEGRAM_ID = int(OWNER_TELEGRAM_ID) if OWNER_TELEGRAM_ID else None
except ValueError:
    OWNER_TELEGRAM_ID = None
    print("Предупреждение: OWNER_TELEGRAM_ID должен быть числом.")

TASKS_FILE = os.path.join(BASE_DIR, "tasks.json")

MENU = [
    ["➕ Новая задача", "✏️ Изменить задачу"],
    ["🗑 Удалить задачу", "📋 Мои задачи"],
    ["😂 Анекдот дня", "🤣 Посмотреть ещё один"],
]

WEEKDAYS = ["Пн", "Вт", "Ср", "Чт", "Пт", "Сб", "Вс"]
MONTHS = [
    "января", "февраля", "марта", "апреля", "мая", "июня",
    "июля", "августа", "сентября", "октября", "ноября", "декабря",
]


# --------------------------------------------------
# Работа с задачами
# --------------------------------------------------

def load_tasks():
    if not os.path.exists(TASKS_FILE):
        return []

    try:
        with open(TASKS_FILE, "r", encoding="utf-8") as file:
            tasks = json.load(file)

        if not isinstance(tasks, list):
            return []

        # Старые задачи без user_id можно перенести владельцу,
        # если OWNER_TELEGRAM_ID указан в .env.
        changed = False
        if OWNER_TELEGRAM_ID is not None:
            for task in tasks:
                if isinstance(task, dict) and "user_id" not in task:
                    task["user_id"] = OWNER_TELEGRAM_ID
                    changed = True

        if changed:
            save_tasks(tasks)

        return tasks

    except (json.JSONDecodeError, OSError):
        return []


def save_tasks(tasks):
    with open(TASKS_FILE, "w", encoding="utf-8") as file:
        json.dump(tasks, file, ensure_ascii=False, indent=4)


def belongs_to_user(task, user_id):
    return str(task.get("user_id", "")) == str(user_id)


def get_user_tasks(user_id):
    return [
        task for task in load_tasks()
        if belongs_to_user(task, user_id) and not task.get("completed", False)
    ]


def find_task(task_id, user_id=None):
    for task in load_tasks():
        if task.get("id") != task_id:
            continue
        if user_id is None or belongs_to_user(task, user_id):
            return task
    return None


def main_keyboard():
    return ReplyKeyboardMarkup(MENU, resize_keyboard=True)


def clear_action(context):
    context.user_data.clear()


def remove_task_job(application, task_id):
    if application.job_queue is None:
        return

    for job in application.job_queue.get_jobs_by_name(task_id):
        job.schedule_removal()


# --------------------------------------------------
# Календарь и выбор времени
# --------------------------------------------------

def calendar_keyboard(month_date):
    year = month_date.year
    month = month_date.month
    today = date.today()

    rows = [[
        InlineKeyboardButton(
            f"{MONTHS[month - 1].capitalize()} {year}",
            callback_data="picker:noop",
        )
    ]]
    rows.append([
        InlineKeyboardButton(day, callback_data="picker:noop")
        for day in WEEKDAYS
    ])

    for week in calendar.monthcalendar(year, month):
        row = []
        for day_number in week:
            if day_number == 0:
                row.append(InlineKeyboardButton(" ", callback_data="picker:noop"))
                continue

            selected = date(year, month, day_number)
            if selected < today:
                row.append(InlineKeyboardButton("·", callback_data="picker:noop"))
            else:
                row.append(
                    InlineKeyboardButton(
                        str(day_number),
                        callback_data=f"cal:day:{selected.isoformat()}",
                    )
                )
        rows.append(row)

    previous_month = month - 1
    previous_year = year
    if previous_month == 0:
        previous_month = 12
        previous_year -= 1

    next_month = month + 1
    next_year = year
    if next_month == 13:
        next_month = 1
        next_year += 1

    rows.append([
        InlineKeyboardButton("◀️", callback_data="cal:prev"),
        InlineKeyboardButton("Отмена", callback_data="picker:cancel"),
        InlineKeyboardButton("▶️", callback_data="cal:next"),
    ])

    return InlineKeyboardMarkup(rows)


def hour_keyboard():
    rows = []
    for start in range(0, 24, 4):
        rows.append([
            InlineKeyboardButton(
                f"{hour:02d}",
                callback_data=f"hour:{hour:02d}",
            )
            for hour in range(start, start + 4)
        ])

    rows.append([
        InlineKeyboardButton("◀️ Назад", callback_data="picker:back_date"),
        InlineKeyboardButton("Отмена", callback_data="picker:cancel"),
    ])
    return InlineKeyboardMarkup(rows)


def minute_keyboard(page=0):
    page_size = 20
    start = page * page_size
    end = min(start + page_size, 60)

    rows = []
    for row_start in range(start, end, 4):
        rows.append([
            InlineKeyboardButton(
                f"{minute:02d}",
                callback_data=f"minute:{minute:02d}",
            )
            for minute in range(row_start, min(row_start + 4, end))
        ])

    navigation = []
    if page > 0:
        navigation.append(
            InlineKeyboardButton("◀️", callback_data=f"minpage:{page - 1}")
        )
    navigation.append(
        InlineKeyboardButton(f"{page + 1}/3", callback_data="picker:noop")
    )
    if page < 2:
        navigation.append(
            InlineKeyboardButton("▶️", callback_data=f"minpage:{page + 1}")
        )
    rows.append(navigation)
    rows.append([
        InlineKeyboardButton("◀️ Назад", callback_data="picker:back_hour"),
        InlineKeyboardButton("Отмена", callback_data="picker:cancel"),
    ])

    return InlineKeyboardMarkup(rows)


def confirm_keyboard():
    return InlineKeyboardMarkup([
        [InlineKeyboardButton("✅ Подтвердить", callback_data="picker:confirm")],
        [
            InlineKeyboardButton("◀️ Назад", callback_data="picker:back_minute"),
            InlineKeyboardButton("Отмена", callback_data="picker:cancel"),
        ],
    ])


def selected_datetime(context):
    selected_date = context.user_data["selected_date"]
    hour = context.user_data["selected_hour"]
    minute = context.user_data["selected_minute"]

    return datetime.combine(
        date.fromisoformat(selected_date),
        datetime.strptime(f"{hour}:{minute}", "%H:%M").time(),
    )


def format_datetime(value):
    return f"{value.day} {MONTHS[value.month - 1]} {value.year} в {value:%H:%M}"


async def show_calendar_message(update, context, text="📅 Выбери дату:"):
    context.user_data["picker_stage"] = "date"
    context.user_data["calendar_month"] = date.today().replace(day=1)
    await update.message.reply_text(
        text,
        reply_markup=calendar_keyboard(context.user_data["calendar_month"]),
    )


async def show_calendar_query(query, context, text="📅 Выбери дату:"):
    context.user_data["picker_stage"] = "date"
    if "calendar_month" not in context.user_data:
        context.user_data["calendar_month"] = date.today().replace(day=1)

    await query.edit_message_text(
        text,
        reply_markup=calendar_keyboard(context.user_data["calendar_month"]),
    )


async def show_hours(query, context):
    context.user_data["picker_stage"] = "hour"
    selected_date = date.fromisoformat(context.user_data["selected_date"])
    await query.edit_message_text(
        f"📅 Дата: {selected_date:%d.%m.%Y}\n\n🕒 Выбери час:",
        reply_markup=hour_keyboard(),
    )


async def show_minutes(query, context, page=0):
    context.user_data["picker_stage"] = "minute"
    context.user_data["minute_page"] = page
    await query.edit_message_text(
        f"📅 {date.fromisoformat(context.user_data['selected_date']):%d.%m.%Y}\n"
        f"🕒 Час: {context.user_data['selected_hour']:02d}\n\n"
        "Выбери минуты:",
        reply_markup=minute_keyboard(page),
    )


async def show_confirmation(query, context):
    context.user_data["picker_stage"] = "confirm"
    chosen = selected_datetime(context)
    await query.edit_message_text(
        "Проверь дату и время:\n\n"
        f"📅 {format_datetime(chosen)}\n\n"
        "Всё правильно?",
        reply_markup=confirm_keyboard(),
    )


async def begin_picker_from_message(update, context, flow, task_id=None):
    context.user_data["flow"] = flow
    context.user_data["task_id"] = task_id
    context.user_data.pop("selected_date", None)
    context.user_data.pop("selected_hour", None)
    context.user_data.pop("selected_minute", None)
    await show_calendar_message(update, context)


# --------------------------------------------------
# Напоминания
# --------------------------------------------------



def schedule_reminder(application, task):
    job_queue = application.job_queue

    if job_queue is None:
        print("ОШИБКА: JobQueue отсутствует")
        return

    task_id = task.get("id")
    if not task_id or task.get("completed", False):
        return

    remove_task_job(application, task_id)

    try:
        reminder_time = datetime.fromisoformat(task["time"])

        if reminder_time.tzinfo is None:
            reminder_time = reminder_time.replace(tzinfo=MOSCOW_TZ)
        else:
            reminder_time = reminder_time.astimezone(MOSCOW_TZ)

    except (KeyError, TypeError, ValueError) as e:
        print(f"ОШИБКА времени задачи {task_id}: {e}")
        return

    seconds = (
        reminder_time - datetime.now(MOSCOW_TZ)
    ).total_seconds()

    print(f"DEBUG: задача {task_id}, до напоминания {seconds:.1f} сек.")

    if seconds > 0:
        job_queue.run_once(
            send_reminder,
            when=seconds,
            data=task_id,
            name=task_id,
        )
        print(f"DEBUG: напоминание {task_id} запланировано")
    else:
        print(f"DEBUG: время задачи {task_id} уже прошло")


async def send_reminder(context):
    task_id = context.job.data
    task = find_task(task_id)

    if task is None or task.get("completed", False):
        return

    keyboard = InlineKeyboardMarkup([
        [
            InlineKeyboardButton("✅ Сделано", callback_data=f"done:{task_id}"),
            InlineKeyboardButton("⏰ Отложить", callback_data=f"postpone:{task_id}"),
        ]
    ])

    await context.bot.send_message(
        chat_id=task["chat_id"],
        text=(
            "⏰ ЭЙ, ПОРА!\n\n"
            f"Твоя задача: {task['text']}\n\n"
            "Ну что, выполняем или опять откладываем? 😏"
        ),
        reply_markup=keyboard,
    )


def restore_reminders(application):
    for task in load_tasks():
        if not task.get("completed", False):
            schedule_reminder(application, task)
    print("Напоминания восстановлены")


# --------------------------------------------------
# Главное меню и команды
# --------------------------------------------------

async def start(update: Update, context: ContextTypes.DEFAULT_TYPE):
    clear_action(context)
    await update.message.reply_text(
        "Привет! Я Феликс.\n"
        "Твои задачи под моим контролем 😎\n\n"
        "Выбирай, что будем делать:",
        reply_markup=main_keyboard(),
    )


async def new_task(update, context):
    clear_action(context)
    context.user_data["flow"] = "new"
    context.user_data["action"] = "new_text"
    await update.message.reply_text(
        "📝 Напиши, что нужно сделать.\n\n"
        "Например: Сходить на тренировку.\n"
        "Для отмены нажми «Отмена».",
        reply_markup=main_keyboard(),
    )


async def edit_task(update, context):
    tasks = get_user_tasks(update.effective_user.id)

    if not tasks:
        await update.message.reply_text("У тебя пока нет задач.")
        return

    keyboard = [
        [InlineKeyboardButton(
            "✏️ " + task.get("text", "Без названия")[:35],
            callback_data="edit_" + task["id"],
        )]
        for task in tasks
    ]

    await update.message.reply_text(
        "Какую задачу изменить?",
        reply_markup=InlineKeyboardMarkup(keyboard),
    )


async def delete_task(update, context):
    tasks = get_user_tasks(update.effective_user.id)

    if not tasks:
        await update.message.reply_text("Удалять пока нечего.")
        return

    keyboard = [
        [InlineKeyboardButton(
            "🗑 " + task.get("text", "Без названия")[:35],
            callback_data="delete_" + task["id"],
        )]
        for task in tasks
    ]

    await update.message.reply_text(
        "Какую задачу удалить?",
        reply_markup=InlineKeyboardMarkup(keyboard),
    )


async def show_tasks(update, context):
    tasks = get_user_tasks(update.effective_user.id)

    if not tasks:
        await update.message.reply_text("📭 У тебя пока нет задач.")
        return

    lines = ["📋 ТВОИ ЗАДАЧИ:\n"]
    for number, task in enumerate(tasks, start=1):
        try:
            reminder_time = datetime.fromisoformat(task["time"])
            date_line = reminder_time.strftime("%d.%m.%Y")
            time_line = reminder_time.strftime("%H:%M")
        except (KeyError, TypeError, ValueError):
            date_line = "дата неизвестна"
            time_line = "--:--"

        lines.append(
            f"{number}. {task.get('text', 'Без названия')}\n"
            f"📅 {date_line}\n"
            f"⏰ {time_line}\n"
        )

    await update.message.reply_text("\n".join(lines))


# --------------------------------------------------
# Подтверждение выбора даты и времени
# --------------------------------------------------

async def finish_picker(query, context):
    flow = context.user_data.get("flow")
    chosen = selected_datetime(context)

    if chosen <= datetime.now():
        context.user_data["picker_stage"] = "hour"
        await query.edit_message_text(
            "Это время уже прошло. Выбери другое.\n\n🕒 Выбери час:",
            reply_markup=hour_keyboard(),
        )
        return

    tasks = load_tasks()

    if flow == "new":
        task = {
            "id": uuid.uuid4().hex[:10],
            "text": context.user_data["task_text"],
            "time": chosen.isoformat(),
            "chat_id": context.user_data["chat_id"],
            "user_id": context.user_data["user_id"],
            "completed": False,
        }
        tasks.append(task)
        save_tasks(tasks)
        schedule_reminder(context.application, task)
        clear_action(context)

        await query.edit_message_text(
            "✅ Задача сохранена!\n\n"
            f"📝 {task['text']}\n"
            f"📅 {format_datetime(chosen)}\n\n"
            "Феликс напомнит тебе вовремя.",
        )
        return

    task_id = context.user_data.get("task_id")
    user_id = query.from_user.id
    task = None

    for item in tasks:
        if item.get("id") == task_id and belongs_to_user(item, user_id):
            task = item
            break

    if task is None:
        clear_action(context)
        await query.edit_message_text("Задача не найдена или она тебе не принадлежит.")
        return

    task["time"] = chosen.isoformat()

    if flow == "postpone":
        task["completed"] = False
        save_tasks(tasks)
        schedule_reminder(context.application, task)
        clear_action(context)
        await query.edit_message_text(
            "⏰ Переносим. Великолепно. Ещё одно стратегическое отступление.\n\n"
            f"Новое время: {format_datetime(chosen)}",
        )
        return

    if flow == "edit":
        task["text"] = context.user_data.get("task_text", task.get("text", ""))
        save_tasks(tasks)
        schedule_reminder(context.application, task)
        clear_action(context)
        await query.edit_message_text(
            "✅ Задача изменена. Напоминание обновлено.\n\n"
            f"📝 {task['text']}\n"
            f"📅 {format_datetime(chosen)}",
        )
        return

    clear_action(context)
    await query.edit_message_text("Не удалось определить действие. Начни заново через меню.")


# --------------------------------------------------
# Обработка текстовых кнопок меню и текста задачи
# --------------------------------------------------

async def menu(update: Update, context: ContextTypes.DEFAULT_TYPE):
    message = update.message.text
    user_id = update.effective_user.id

    if message == "😂 Анекдот дня":
        clear_action(context)
        joke = get_joke_of_day(user_id)
        if inspect.isawaitable(joke):
            joke = await joke
        await update.message.reply_text(
            "😂 АНЕКДОТ ДНЯ\n\n" + joke,
            reply_markup=main_keyboard(),
        )
        return

    if message == "🤣 Посмотреть ещё один":
        clear_action(context)
        joke = get_next_joke(user_id)
        if inspect.isawaitable(joke):
            joke = await joke

        if joke is None:
            await update.message.reply_text(
                "😐 Подходящие анекдоты закончились. "
                "Похоже, даже у юмора есть выходной.",
                reply_markup=main_keyboard(),
            )
        else:
            await update.message.reply_text(
                "🤣 ЕЩЁ ОДИН АНЕКДОТ\n\n" + joke["text"],
                reply_markup=main_keyboard(),
            )
        return

    if message == "Отмена":
        clear_action(context)
        await update.message.reply_text(
            "Действие отменено.",
            reply_markup=main_keyboard(),
        )
        return

    if message == "➕ Новая задача":
        await new_task(update, context)
        return

    if message == "✏️ Изменить задачу":
        clear_action(context)
        await edit_task(update, context)
        return

    if message == "🗑 Удалить задачу":
        clear_action(context)
        await delete_task(update, context)
        return

    if message == "📋 Мои задачи":
        clear_action(context)
        await show_tasks(update, context)
        return

    action = context.user_data.get("action")

    if action == "new_text":
        if not message.strip():
            await update.message.reply_text("Название задачи не может быть пустым.")
            return

        context.user_data["task_text"] = message.strip()
        context.user_data["chat_id"] = update.effective_chat.id
        context.user_data["user_id"] = user_id
        await begin_picker_from_message(update, context, "new")
        return

    if action == "edit_text":
        if not message.strip():
            await update.message.reply_text("Название задачи не может быть пустым.")
            return

        context.user_data["task_text"] = message.strip()
        context.user_data["action"] = None
        await begin_picker_from_message(
            update,
            context,
            "edit",
            context.user_data.get("task_id"),
        )
        return

    await update.message.reply_text(
        "Выбери действие в меню.",
        reply_markup=main_keyboard(),
    )


# --------------------------------------------------
# Обработка inline-кнопок
# --------------------------------------------------

async def button_handler(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    data = query.data or ""
    user_id = query.from_user.id

    if data == "picker:noop":
        await query.answer()
        return

    if data == "picker:cancel":
        await query.answer()
        clear_action(context)
        await query.edit_message_text("Действие отменено.")
        return

    if data == "cal:prev" or data == "cal:next":
        await query.answer()
        current = context.user_data.get("calendar_month", date.today().replace(day=1))
        month = current.month + (-1 if data == "cal:prev" else 1)
        year = current.year

        if month == 0:
            month = 12
            year -= 1
        elif month == 13:
            month = 1
            year += 1

        context.user_data["calendar_month"] = date(year, month, 1)
        await query.edit_message_reply_markup(
            reply_markup=calendar_keyboard(context.user_data["calendar_month"]),
        )
        return

    if data.startswith("cal:day:"):
        await query.answer()
        chosen_date = date.fromisoformat(data.split(":", 2)[2])
        if chosen_date < date.today():
            await query.answer("Эта дата уже прошла.", show_alert=True)
            return

        context.user_data["selected_date"] = chosen_date.isoformat()
        await show_hours(query, context)
        return

    if data.startswith("hour:"):
        await query.answer()
        context.user_data["selected_hour"] = int(data.split(":")[1])
        await show_minutes(query, context, 0)
        return

    if data.startswith("minpage:"):
        await query.answer()
        page = int(data.split(":")[1])
        await show_minutes(query, context, page)
        return

    if data.startswith("minute:"):
        await query.answer()
        context.user_data["selected_minute"] = int(data.split(":")[1])
        await show_confirmation(query, context)
        return

    if data == "picker:back_date":
        await query.answer()
        await show_calendar_query(query, context)
        return

    if data == "picker:back_hour":
        await query.answer()
        await show_hours(query, context)
        return

    if data == "picker:back_minute":
        await query.answer()
        await show_minutes(
            query,
            context,
            context.user_data.get("minute_page", 0),
        )
        return

    if data == "picker:confirm":
        await query.answer()
        await finish_picker(query, context)
        return

    if data.startswith("done:"):
        await query.answer()
        task_id = data.split(":", 1)[1]
        task = find_task(task_id, user_id)

        if task is None or task.get("completed", False):
            await query.edit_message_text("Эта задача уже завершена или недоступна.")
            return

        task["completed"] = True
        tasks = load_tasks()
        for item in tasks:
            if item.get("id") == task_id and belongs_to_user(item, user_id):
                item["completed"] = True
                break
        save_tasks(tasks)
        remove_task_job(context.application, task_id)

        await query.edit_message_text(
            "✅ О, результат! Запишите дату. Это историческое событие."
        )
        return

    if data.startswith("postpone:"):
        await query.answer()
        task_id = data.split(":", 1)[1]
        task = find_task(task_id, user_id)

        if task is None or task.get("completed", False):
            await query.edit_message_text("Задача не найдена или уже завершена.")
            return

        clear_action(context)
        context.user_data["flow"] = "postpone"
        context.user_data["task_id"] = task_id
        context.user_data["user_id"] = user_id
        await show_calendar_query(query, context, "⏰ На какую дату перенести напоминание?")
        return

    if data.startswith("delete_"):
        await query.answer()
        task_id = data[7:]
        task = find_task(task_id, user_id)

        if task is None:
            await query.edit_message_text("Задача не найдена или она тебе не принадлежит.")
            return

        tasks = [
            item for item in load_tasks()
            if not (
                item.get("id") == task_id
                and belongs_to_user(item, user_id)
            )
        ]
        save_tasks(tasks)
        remove_task_job(context.application, task_id)
        await query.edit_message_text("🗑 Задача удалена.")
        return

    if data.startswith("edit_"):
        await query.answer()
        task_id = data[5:]
        task = find_task(task_id, user_id)

        if task is None:
            await query.edit_message_text("Задача не найдена или она тебе не принадлежит.")
            return

        clear_action(context)
        context.user_data["action"] = "edit_text"
        context.user_data["task_id"] = task_id
        context.user_data["flow"] = "edit"
        await query.edit_message_text(
            "✏️ Напиши новый текст задачи.\n\n"
            f"Сейчас: {task.get('text', 'Без названия')}"
        )
        return

    await query.answer("Неизвестная кнопка.", show_alert=True)


# --------------------------------------------------
# Запуск бота
# --------------------------------------------------

def main():
    if not TOKEN:
        print("Ошибка: не найден BOT_TOKEN в файле .env")
        return

    if OWNER_TELEGRAM_ID is None:
        print(
            "Предупреждение: OWNER_TELEGRAM_ID не указан. "
            "Старые задачи без user_id не будут автоматически перенесены."
        )

    application = Application.builder().token(TOKEN).build()

    application.add_handler(CommandHandler("start", start))
    application.add_handler(CallbackQueryHandler(button_handler))
    application.add_handler(
        MessageHandler(filters.TEXT & ~filters.COMMAND, menu)
    )

    restore_reminders(application)
    print("Феликс запущен!")
    application.run_polling()


if __name__ == "__main__":
    main()
