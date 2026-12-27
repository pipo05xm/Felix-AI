import json
import os

CHARACTERS = [
    "Итальянец",
    "Дагестанец",
    "Москвич",
    "Джарвис",
    "Абсолютный интеллигент",
]
REACTIONS = ["Спокойный", "Обычный", "Злой"]

DEFAULTS = {
    "character": "Джарвис",
    "reaction": "Обычный",
    "setup_done": False,
}

CHARACTER_LINES = {
    "Итальянец": "Mamma mia! Феликс на связи!",
    "Дагестанец": "Салам! Феликс на месте, порядок будет.",
    "Москвич": "Так, Феликс на связи. Давайте без лишних кругов.",
    "Джарвис": "Феликс готов. Все необходимые данные учтены.",
    "Абсолютный интеллигент": "Позвольте напомнить: у нас намечено одно важное дело.",
}


def style_text(character, kind="reminder"):
    return CHARACTER_LINES.get(character, CHARACTER_LINES["Джарвис"])


class SettingsStore:
    """Постоянные пользовательские настройки в JSON."""

    def __init__(self, path):
        self.path = path

    def _load(self):
        if not os.path.exists(self.path):
            return {}
        try:
            with open(self.path, "r", encoding="utf-8") as f:
                data = json.load(f)
            return data if isinstance(data, dict) else {}
        except (OSError, json.JSONDecodeError):
            return {}

    def _save(self, data):
        temp = self.path + ".tmp"
        with open(temp, "w", encoding="utf-8") as f:
            json.dump(data, f, ensure_ascii=False, indent=2)
        os.replace(temp, self.path)

    def get(self, user_id):
        data = self._load()
        settings = dict(DEFAULTS)
        settings.update(data.get(str(user_id), {}))
        return settings

    def update(self, user_id, **values):
        data = self._load()
        key = str(user_id)
        current = dict(DEFAULTS)
        current.update(data.get(key, {}))
        current.update(values)
        data[key] = current
        self._save(data)
        return current
