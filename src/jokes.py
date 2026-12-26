
import os
import json
import hashlib
from datetime import date

BASE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

HISTORY_FILE = os.path.join(BASE_DIR, "joke_history.json")
DAY_FILE = os.path.join(BASE_DIR, "joke_day.json")


JOKES = [
    "— Феликс, ты можешь решить любую проблему?\n— Конечно.\n— Тогда реши, почему я опять ничего не сделал.\n— Это уже не проблема. Это твой стиль жизни.",
    "Компьютер спросил пользователя:\n— Ты уверен, что хочешь удалить этот файл?\n— Да.\n— А ты уверен, что уверен?\n— Да!\n— Ладно. Я просто хотел убедиться, что сегодня ты принимаешь решения самостоятельно.",
    "— Почему ты опоздал?\n— Я вышел заранее.\n— И где задержался?\n— В мыслях о том, как хорошо было бы остаться дома.",
    "— Феликс, напомни мне завтра заняться делами.\n— Записал.\n— А если забуду?\n— Тогда напомню, что ты забыл заняться делами.",
    "— У меня всё под контролем!\n— А почему задача просрочена?\n— Она вышла из-под контроля.",
    "Программист решил отдохнуть от компьютера.\nЧерез пять минут он открыл браузер, чтобы посмотреть, сколько прошло времени.",
    "— Ты почему не отвечал?\n— Был занят.\n— Чем?\n— Думал, что ответить.\n— И придумал?\n— Нет.",
    "— Я решил начать новую жизнь с понедельника.\n— Какого?\n— Пока выбираю.",
    "— Феликс, у меня плохая память.\n— Я заметил.\n— Откуда?\n— Ты уже третий раз спрашиваешь, почему я это заметил.",
    "Начальник спрашивает сотрудника:\n— Почему задача не выполнена?\n— Я ждал вдохновения.\n— И?\n— Оно тоже не пришло.",
    "— Ты сделал домашнее задание?\n— Почти.\n— Это как?\n— Я почти начал.",
    "— У меня есть план!\n— Отлично. Какой?\n— Сначала придумаю план.",
    "Телефон спрашивает зарядку:\n— Ты опять на 1%?\n— Я просто люблю жить на грани.",
    "— Почему ты сидишь перед пустым экраном?\n— Жду, пока компьютер сам поймёт, что мне нужно.",
    "— Феликс, сколько у меня задач?\n— Много.\n— Точное число?\n— Не хочу портить тебе настроение.",
    "— Ты обещал всё сделать сегодня.\n— Я и собирался.\n— А что помешало?\n— Сегодня.",
    "Встречаются два друга:\n— Как дела?\n— Отлично, всё по плану.\n— Какому?\n— Пока секретному. Даже от меня.",
    "— Я не ленивый.\n— А какой?\n— Энергосберегающий.",
    "— Почему ты не спишь?\n— Думаю о будущем.\n— И что надумал?\n— Завтра подумаю ещё.",
    "— Феликс, ты умный?\n— Да.\n— Тогда почему не можешь сделать всё за меня?\n— Я умный, а не волшебник.",
    "— Я сегодня продуктивный!\n— Что сделал?\n— Составил список дел.\n— А дальше?\n— Не будем торопить успех.",
    "— У тебя есть запасной план?\n— Конечно.\n— Какой?\n— Сделать вид, что первый план и был запасным.",
    "— Почему задача называется срочной?\n— Потому что её надо было сделать вчера.",
    "— Ты где?\n— В процессе.\n— Каком?\n— В процессе откладывания.",
    "— Феликс, напомни мне не тратить время впустую.\n— Хорошо. Начну с этого напоминания.",
    "— Я всё рассчитал!\n— И что получилось?\n— Что надо было начинать раньше.",
    "— Почему ты не записываешь важные вещи?\n— Я запоминаю.\n— И как успехи?\n— Какие вещи?",
    "— У меня железная дисциплина.\n— Почему тогда ничего не сделано?\n— Железо ржавеет.",
    "— Ты уже закончил?\n— Да.\n— Что именно?\n— Отвечать на вопросы.",
    "— Феликс, у меня проблема.\n— Слушаю.\n— Я не знаю, с чего начать.\n— Начни с того, чтобы перестать объяснять, почему не начал."
]


def load_json(path, default):
    try:
        with open(path, "r", encoding="utf-8") as file:
            return json.load(file)
    except (FileNotFoundError, json.JSONDecodeError):
        return default


def save_json(path, data):
    with open(path, "w", encoding="utf-8") as file:
        json.dump(data, file, ensure_ascii=False, indent=4)


def joke_id(text):
    return hashlib.sha256(text.encode("utf-8")).hexdigest()[:16]


def get_history():
    return load_json(HISTORY_FILE, {})


def save_history(history):
    save_json(HISTORY_FILE, history)



def get_daily_joke():
    today = date.today().isoformat()
    data = load_json(DAY_FILE, {})

    if (
        data.get("date") == today
        and data.get("text")
        and data.get("id")
    ):
        return data

    index = date.today().toordinal() % len(JOKES)
    text = JOKES[index]

    data = {
        "date": today,
        "id": joke_id(text),
        "text": text
    }

    save_json(DAY_FILE, data)
    return data


def get_joke_of_day(user_id=None):
    joke = get_daily_joke()

    if user_id is not None:
        history = get_history()
        user_key = str(user_id)

        if user_key not in history:
            history[user_key] = []

        if joke["id"] not in history[user_key]:
            history[user_key].append(joke["id"])

        save_history(history)

    return joke["text"]


def get_next_joke(user_id):
    history = get_history()
    user_key = str(user_id)

    if user_key not in history:
        history[user_key] = []

    daily = get_daily_joke()
    seen = set(history[user_key])
    seen.add(daily["id"])

    available = [
        joke for joke in JOKES
        if joke_id(joke) not in seen
    ]

    # Если всё просмотрено — начинаем новый круг.
    if not available:
        history[user_key] = [daily["id"]]
        seen = {daily["id"]}

        available = [
            joke for joke in JOKES
            if joke_id(joke) not in seen
        ]

    if not available:
        return None

    text = available[0]
    identifier = joke_id(text)

    history[user_key].append(identifier)
    save_history(history)

    return {
        "id": identifier,
        "text": text
    }
