"""LangMix module "toolbox": handy things.  get module "toolbox" """
import secrets
import string
import time

started = [time.monotonic()]


def upper(text):
    return str(text).upper()


def lower(text):
    return str(text).lower()


def reverse(text):
    return str(text)[::-1]


def length(text):
    return len(text) if isinstance(text, list) else len(str(text))


def replace(text, old, new):
    text, old, new = str(text), str(old), str(new)
    if not old:
        raise lm.bad_value("what should be replaced?")
    if len(text) + text.count(old) * (len(new) - len(old)) > lm.MAX_TEXT:
        raise lm.full_ram()
    return text.replace(old, new)


def split(text):
    """Words of a text, as a LangMix list."""
    return str(text).split()


def pick(items):
    """One random item of a list (or one letter of a text)."""
    if not isinstance(items, list):
        items = str(items)
    if not items:
        raise lm.bad_value("nothing to pick from")
    return secrets.choice(items)


def dice(sides):
    if not isinstance(sides, int) or sides < 2:
        raise lm.bad_value("a die needs 2 or more sides")
    return secrets.randbelow(sides) + 1


def password(size):
    if not isinstance(size, int) or not 8 <= size <= 128:
        raise lm.bad_value("password length must be 8 to 128")
    letters = string.ascii_letters + string.digits + "!#$%*+-?@_"
    return "".join(secrets.choice(letters) for _ in range(size))


def start():
    """Restart the stopwatch."""
    started[0] = time.monotonic()


def stopwatch():
    """Seconds since toolbox.start (or since the module was loaded)."""
    return round(time.monotonic() - started[0], 2)


COMMANDS = {
    "upper": upper, "lower": lower, "reverse": reverse, "length": length,
    "replace": replace, "split": split, "pick": pick, "dice": dice,
    "password": password, "start": start, "stopwatch": stopwatch,
}
