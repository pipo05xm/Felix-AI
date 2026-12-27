import json
import os
import uuid
from datetime import datetime, timezone


class NotesStore:
    """JSON-хранилище личных заметок. Каждая запись привязана к Telegram user_id."""

    def __init__(self, path):
        self.path = path

    def _load(self):
        if not os.path.exists(self.path):
            return []
        try:
            with open(self.path, "r", encoding="utf-8") as f:
                data = json.load(f)
            return data if isinstance(data, list) else []
        except (OSError, json.JSONDecodeError):
            return []

    def _save(self, notes):
        temp = self.path + ".tmp"
        with open(temp, "w", encoding="utf-8") as f:
            json.dump(notes, f, ensure_ascii=False, indent=2)
        os.replace(temp, self.path)

    def list_notes(self, user_id):
        return [n for n in self._load() if str(n.get("user_id")) == str(user_id)]

    def get(self, user_id, note_id):
        return next((n for n in self._load()
                     if n.get("id") == note_id and str(n.get("user_id")) == str(user_id)), None)

    def create(self, user_id, text):
        note = {
            "id": uuid.uuid4().hex[:10],
            "user_id": int(user_id),
            "text": text.strip(),
            "created_at": datetime.now(timezone.utc).isoformat(),
            "updated_at": datetime.now(timezone.utc).isoformat()
        }
        notes = self._load()
        notes.append(note)
        self._save(notes)
        return note

    def update(self, user_id, note_id, text):
        notes = self._load()
        for note in notes:
            if note.get("id") == note_id and str(note.get("user_id")) == str(user_id):
                note["text"] = text.strip()
                note["updated_at"] = datetime.now(timezone.utc).isoformat()
                self._save(notes)
                return note
        return None

    def delete(self, user_id, note_id):
        notes = self._load()
        filtered = [n for n in notes if not (
            n.get("id") == note_id and str(n.get("user_id")) == str(user_id)
        )]
        if len(filtered) == len(notes):
            return False
        self._save(filtered)
        return True
