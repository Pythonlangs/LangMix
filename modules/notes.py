"""LangMix module "notes": remember things between runs.  get module "notes"

Notes are kept in notes.json, next to langmix.py.
"""
import json
import os

FILE = os.path.join(os.path.dirname(os.path.abspath(lm.__file__)), "notes.json")


def load():
    if not os.path.exists(FILE):
        return {}
    try:
        with open(FILE, encoding="utf-8") as f:
            notes = json.load(f)
        if not isinstance(notes, dict):
            raise ValueError("not a notes file")
        return notes
    except (OSError, ValueError) as err:       # never overwrite a broken file
        raise lm.LangError(0x04, "FILE_ERROR", f"cannot read {FILE}: {err}")


def store(notes):
    if len(json.dumps(notes)) > lm.MAX_TEXT:
        raise lm.full_ram()
    try:
        with open(FILE + ".tmp", "w", encoding="utf-8") as f:
            json.dump(notes, f, ensure_ascii=False, indent=2)
        os.replace(FILE + ".tmp", FILE)        # old notes survive a crash
    except OSError as err:
        raise lm.LangError(0x04, "FILE_ERROR", str(err))


def existing(notes, name):
    if str(name) not in notes:
        raise lm.bad_value(f"there is no note called {name}")
    return str(name)


def save(name, text):
    """Create a note, or replace it."""
    notes = load()
    notes[str(name)] = str(text)
    store(notes)


def add(name, text):
    """Add a line to a note (creates it if needed)."""
    notes = load()
    name = str(name)
    notes[name] = f"{notes[name]}\n{text}" if name in notes else str(text)
    store(notes)


def read(name):
    notes = load()
    return notes[existing(notes, name)]


def delete(name):
    notes = load()
    del notes[existing(notes, name)]
    store(notes)


def names():
    return sorted(load())


def search(word):
    """Names of the notes that mention a word."""
    word = str(word).lower()
    return sorted(name for name, text in load().items()
                  if word in name.lower() or word in text.lower())


def has(name):
    return 1 if str(name) in load() else 0


COMMANDS = {"save": save, "add": add, "read": read, "delete": delete,
            "names": names, "search": search, "has": has}
