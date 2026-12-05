#!/usr/bin/env python3
"""LangMix: a not-too-serious language.

Type:  python3 langmix.py              (opens the "Langmix > " prompt)
Run:   python3 langmix.py program.lm
Safer: python3 langmix.py --sandbox program.lm
       (files stay inside ./sandbox)
Long:  python3 langmix.py -no-timeout program.lm
Flags go before the file name and can be combined.
"""
import base64
import hashlib
import importlib.util
import io
import math
import os
import random
import re
import shutil
import sys
import time
import urllib.parse
import urllib.request
import zipfile

SEALION_NOISES = ["ARF ARF", "AUGH AUGH AUGH", "OW OW OW", "ORT ORT",
                  "BWAAAARK", "AAAUUUGHHH"]
GLOBALS = {"OVERFLOW", "WORD_COUNT"}
RESERVED = {"set", "def", "sdef", "if", "else", "loop", "return", "end",
            "mod", "and", "or", "not", "inf", "Log", "sealion", "sleepy",
            "input", "get", "modulelist"}
MAX_DEPTH = 100
MAX_CALLS = 1_000_000      # function calls before CPU_OVERLOAD
MAX_STEPS = 33_554_432     # loop turns + calls before STEPS_TOO_MUCH
TIME_LIMIT = 10            # seconds before TIMEOUT
MAX_TEXT = 1_000_000       # characters before FULL_RAM
MAX_BITS = 10_000          # size of a whole number before FULL_RAM
MAX_DESTROY = 100_000      # longest text string.destroy will take
STRING_OPS = ("string.rmletter", "string.encode", "string.destroy")
ENCODERS = {
    "hash": lambda b: hashlib.sha256(b).hexdigest(),
    "sha-1": lambda b: hashlib.sha1(b).hexdigest(),
    "base32": lambda b: base64.b32encode(b).decode(),
    "base64": lambda b: base64.b64encode(b).decode(),
}
MATH_OPS = {                # name: how many numbers it takes
    "math.add": 2, "math.sub": 2, "math.mul": 2, "math.div": 2,
    "math.mod": 2, "math.pow": 2, "math.min": 2, "math.max": 2,
    "math.sqrt": 1, "math.abs": 1, "math.floor": 1, "math.ceil": 1,
    "math.round": 1,
}
MAX_ITEMS = 10_000         # items in a list before FULL_RAM
MAX_DOWNLOAD = 5_000_000   # bytes "get" will download or unpack
ORIGINAL_REPO = "https://github.com/Pythonlangs/LangMix"
GITHUB_HOSTS = ("github.com", "raw.githubusercontent.com", "codeload.github.com")
LIST_OPS = ("list.add", "list.overwrite", "list.rm", "list.get", "list.length")
MODULE_FOLDER = os.path.join(
    os.path.dirname(os.path.abspath(__file__)), "modules")
NAME = re.compile(r"[A-Za-z_]\w*(\.[A-Za-z_]\w*)*")


class LangError(Exception):
    def __init__(self, code, name, detail=""):
        super().__init__(f"Error 0x{code:02x}: {name}" + (f" ({detail})" if detail else ""))
        self.code = code


def syntax(msg):
    return LangError(0x01, "SYNTAX_ERROR", msg)


def undefined(name):
    return LangError(0x02, "UNDEFINED_NAME", name)


def bad_value(msg):
    return LangError(0x03, "BAD_VALUE", msg)


def full_ram():
    return LangError(0x09, "FULL_RAM")


def fits(v):
    """Return v, unless it is too big to keep."""
    if isinstance(v, str) and len(v) > MAX_TEXT:
        raise full_ram()
    if isinstance(v, int) and v.bit_length() > MAX_BITS:
        raise full_ram()
    return v


def as_value(text):
    """Text that looks like a number becomes a number."""
    if len(text) <= 1000 and re.fullmatch(r"-?(0|[1-9]\d*)(\.\d+)?", text.strip()):
        t = text.strip()
        return float(t) if "." in t else int(t)
    return fits(text)


class LList(list):
    """A LangMix list. It is never changed in place, only replaced."""
    def __str__(self):
        return "[" + ", ".join(str(v) for v in self) + "]"

    __repr__ = __str__


def make_list(items):
    if any(isinstance(v, list) for v in items):
        raise bad_value("a list cannot hold another list")
    if len(items) > MAX_ITEMS or sum(len(str(v)) for v in items) > MAX_TEXT:
        raise full_ram()
    return LList(items)


def github_address(link):
    """Turn a GitHub link into (download address, name, is it a whole repo)."""
    parts = urllib.parse.urlsplit(link.strip())
    path = [p for p in parts.path.split("/") if p]
    if parts.scheme != "https" or parts.netloc.lower() not in GITHUB_HOSTS[:2]:
        raise LangError(0x05, "NOT_ALLOWED", "get only takes https GitHub links")
    if any(urllib.parse.unquote(p) in (".", "..") for p in path) or len(path) < 2:
        raise bad_value("that is not a repository or file link")
    owner, repo = path[0], path[1].removesuffix(".git")
    base = f"https://github.com/{owner}/{repo}"
    if parts.netloc.lower() == "raw.githubusercontent.com":
        return link.strip(), path[-1], False
    if len(path) == 2:
        return f"{base}/archive/HEAD.zip", repo, True
    if path[2] == "tree" and len(path) == 4:
        return f"{base}/archive/refs/heads/{path[3]}.zip", repo, True
    if path[2] == "blob" and len(path) >= 5:
        raw = "/".join([owner, repo] + path[3:])
        return f"https://raw.githubusercontent.com/{raw}", path[-1], False
    raise bad_value("use a link to a repository or to one file")


def fetch(address):
    request = urllib.request.Request(address, headers={"User-Agent": "LangMix"})
    try:
        with urllib.request.urlopen(request, timeout=20) as reply:
            final = urllib.parse.urlsplit(reply.geturl())
            if final.scheme != "https" or final.netloc.lower() not in GITHUB_HOSTS:
                raise LangError(0x05, "NOT_ALLOWED", "the link left GitHub")
            data = reply.read(MAX_DOWNLOAD + 1)
    except (OSError, ValueError) as err:
        raise LangError(0x0e, "NETWORK_ERROR", f"download failed: {err}")
    if len(data) > MAX_DOWNLOAD:
        raise full_ram()
    return data


def free_name(folder, name):
    """A path in folder that does not exist yet, so nothing is overwritten."""
    stem, ext = os.path.splitext(name)
    path, n = os.path.join(folder, name), 2
    while os.path.lexists(path):
        path, n = os.path.join(folder, f"{stem}-{n}{ext}"), n + 1
    return path


def save_download(data, name, is_repo, folder):
    name = re.sub(r"[^A-Za-z0-9._-]", "_", urllib.parse.unquote(name)).lstrip(".")
    try:
        os.makedirs(folder, exist_ok=True)
        target = free_name(folder, name or "download")
        if not is_repo:
            with open(target, "xb") as f:
                f.write(data)
            return os.path.abspath(target)
        with zipfile.ZipFile(io.BytesIO(data)) as archive:
            files = [i for i in archive.infolist() if not i.is_dir()]
            if sum(i.file_size for i in files) > MAX_DOWNLOAD or len(files) > 500:
                raise full_ram()
            unpack = []
            for info in files:                 # check every name before writing
                inside = info.filename.split("/")[1:]   # drop "repo-main/"
                if not inside or any(p in ("", ".", "..") or "\\" in p or ":" in p
                                     for p in inside):
                    raise LangError(0x05, "NOT_ALLOWED", "unsafe file name in repo")
                unpack.append((info, inside))
            os.mkdir(target)
            for info, inside in unpack:
                path = os.path.join(target, *inside)
                os.makedirs(os.path.dirname(path), exist_ok=True)
                with open(path, "xb") as f:
                    f.write(archive.read(info))
        return os.path.abspath(target)
    except (OSError, zipfile.BadZipFile) as err:
        raise LangError(0x04, "FILE_ERROR", str(err))


def load_module(name):
    """Load modules/<name>.py and return its commands."""
    if not re.fullmatch(r"[a-z0-9_]+", name):
        raise bad_value("a module name uses letters, digits and _")
    path = os.path.join(MODULE_FOLDER, name + ".py")
    if not os.path.isfile(path):
        raise undefined(f"module {name} (looked for {path})")
    spec = importlib.util.spec_from_file_location("langmix_module_" + name, path)
    module = importlib.util.module_from_spec(spec)
    module.lm = sys.modules[__name__] if __name__ in sys.modules else SelfView()
    try:
        spec.loader.exec_module(module)
        return dict(module.COMMANDS)
    except LangError:
        raise
    except Exception as err:
        raise bad_value(f"module {name} is broken: {err}")


def module_list():
    """Every module in the modules folder with its file size, one per line."""
    try:
        lines = [f"{entry.name[:-3]}  {entry.stat().st_size} bytes"
                 for entry in os.scandir(MODULE_FOLDER)
                 if entry.is_file()
                 and re.fullmatch(r"[a-z0-9_]+\.py", entry.name)]
    except OSError as err:
        raise LangError(0x04, "FILE_ERROR", str(err))
    return "\n".join(sorted(lines)) or "(no modules)"


class SelfView:
    """Stands in for this file when something else loaded it by its path."""
    def __getattr__(self, name):
        return globals()[name]


class LoopEnd(Exception):
    pass


class Return(Exception):
    def __init__(self, value):
        self.value = value


class Exit(Exception):
    def __init__(self, code=0):
        self.code = code


# ---------------------------------------------------------------- parser
COMMANDS = {c.lower(): c for c in (
    "set", "def", "sdef", "if", "else", "loop", "loop.while", "loop.end",
    "return", "end", "end.terminate", "end.epcode", "sealion", "Log",
    "system.read", "system.write", "system.create", "system.create.data",
    "system.create.dir", "system.create.dir.data", "system.move",
    "random.range", "random.letter.range", "mod", "and", "or", "not", "inf",
    "OVERFLOW", "WORD_COUNT", "sleepy", "sleepy.wake", "input", *STRING_OPS, *MATH_OPS,
    "set.list", "sleepy.stop", "get", "modulelist", *LIST_OPS)}


class Parser:
    def __init__(self, src):
        self.s, self.i = src, 0

    def error(self, msg):
        line = self.s.count("\n", 0, self.i) + 1
        return syntax(f"line {line}: {msg}")

    def ws(self):
        while self.i < len(self.s) and self.s[self.i].isspace():
            self.i += 1

    def peek(self, text):
        self.ws()
        return self.s.startswith(text, self.i)

    def eat(self, text):
        if self.peek(text):
            self.i += len(text)
            return True
        return False

    def expect(self, text):
        if not self.eat(text):
            raise self.error(f"expected '{text}'")

    def word(self):
        self.ws()
        m = NAME.match(self.s, self.i)
        if not m:
            return None
        # commands ignore capitals: log, LOG and Log are the same
        return COMMANDS.get(m.group().lower(), m.group())

    def keyword(self, kw):
        if self.word() == kw:
            self.i += len(kw)
            return True
        return False

    def name(self):
        w = self.word()
        if not w or "." in w or w in RESERVED:
            raise self.error("expected a name")
        self.i += len(w)
        return w

    def string(self):
        self.ws()
        quote = self.s[self.i]
        self.i += 1
        out = []
        while self.i < len(self.s) and self.s[self.i] != quote:
            c = self.s[self.i]
            if c == "\\" and self.i + 1 < len(self.s):
                self.i += 1
                c = {"n": "\n", "t": "\t"}.get(self.s[self.i], self.s[self.i])
            out.append(c)
            self.i += 1
        if self.i >= len(self.s):
            raise self.error("unfinished string")
        self.i += 1
        return "".join(out)

    def raw(self, open_, close):
        """Unquoted text (paths, file data, commands) between brackets."""
        self.expect(open_)
        start, depth, quote = self.i, 1, None
        while self.i < len(self.s):
            c = self.s[self.i]
            if quote:
                if c == "\\":
                    self.i += 1
                elif c == quote:
                    quote = None
            elif c == '"':
                quote = c
            elif c == open_:
                depth += 1
            elif c == close:
                depth -= 1
                if depth == 0:
                    text = self.s[start:self.i].strip()
                    self.i += 1
                    if text.startswith('"'):
                        sub = Parser(text)
                        expr = sub.expr()
                        sub.ws()
                        if sub.i == len(text):
                            return ("expr", expr)
                    return ("raw", text)
            self.i += 1
        raise self.error(f"missing '{close}'")

    def program(self):
        body = []
        while True:
            self.ws()
            if self.i >= len(self.s):
                return body
            self.statement(body)

    def block(self):
        self.expect("{")
        body = []
        while not self.eat("}"):
            if self.i >= len(self.s):
                raise self.error("missing '}'")
            self.statement(body)
        return body

    def statement(self, body):
        self.ws()
        if self.s[self.i] == '"':          # loose string = comment
            self.string()
            return
        self.command(body)
        for op in (">>", ">", "|"):        # pipe the output into a variable
            if self.eat(op):
                body.append(("pipe", body.pop(), self.name(), op == ">>"))
                return

    def command(self, body):
        w = self.word()
        if w is None:
            raise self.error(f"unexpected '{self.s[self.i]}'")
        if w == "set":
            self.i += 3
            self.expect("(")
            var = self.name()
            self.expect(")")
            self.expect("{")
            value = self.expr()
            self.expect("}")
            body.append(("set", var, value))
        elif w in ("def", "sdef"):
            self.i += len(w)
            fname = self.name()
            self.expect("(")
            params = []
            while not self.eat(")"):
                param = self.name()
                if param in GLOBALS:
                    raise LangError(0x0d, "GLOBAL_VAR_OVERWRITE", param)
                params.append(param)
                self.eat(",")
            body.append((w, fname, params, self.block()))
        elif w == "if":
            self.i += 2
            body.append(self.if_rest())
        elif w == "loop":
            self.i += 4
            self.expect("(")
            if self.keyword("inf"):
                count = None
            else:
                count = self.expr()
            self.expect(")")
            body.append(("loop", count, self.block()))
        elif w == "loop.while":
            self.i += len(w)
            self.expect("(")
            cond = self.cond()
            self.expect(")")
            body.append(("while", cond, self.block()))
        elif w == "loop.end":
            self.i += len(w)
            body.append(("loop_end",))
        elif w == "return":
            self.i += len(w)
            self.expect("(")
            value = self.expr()
            self.expect(")")
            body.append(("return", value))
        elif w in ("end", "end.terminate"):
            self.i += len(w)
            body.append(("end", None))
        elif w == "end.epcode":
            self.i += len(w)
            self.expect("(")
            code = self.expr()
            self.expect(")")
            body.append(("end", code))
        elif w == "sealion":
            self.i += len(w)
            self.expect("(")
            var = self.name()
            self.expect(")")
            body.append(("sealion", var))
        elif w in ("system.write", "system.create.data", "system.create.dir.data"):
            self.i += len(w)
            path = self.raw("(", ")")
            body.append(("fs", w, path, self.raw("{", "}")))
        elif w in ("system.create", "system.create.dir"):
            self.i += len(w)
            body.append(("fs", w, self.raw("(", ")"), None))
        elif w == "system.move":
            self.i += len(w)
            src = self.raw("(", ")")
            body.append(("fs", w, src, self.raw("(", ")")))
        elif w == "sleepy":
            self.i += len(w)
            self.expect("(")
            ms = self.expr()
            self.expect(")")
            body.append(("sleepy", ms))
        elif w == "modulelist":
            self.i += len(w)
            if self.eat("("):
                self.expect(")")
            body.append(("modulelist",))
        elif w == "sleepy.stop":
            self.i += len(w)
            body.append(("sleep_stop",))
        elif w == "set.list":
            self.i += len(w)
            self.expect("(")
            var = self.name()
            self.expect(")")
            self.expect("{")
            items = []
            while not self.eat("}"):
                items.append(self.expr())
                self.eat(",")
            body.append(("set", var, ("list", items)))
        elif w in ("list.add", "list.overwrite", "list.rm"):
            self.i += len(w)
            var, place = self.list_target(w, True)
            value = None
            if w != "list.rm":
                self.expect("{")
                value = self.expr()
                self.expect("}")
            body.append(("list_change", w, var, place, value))
        elif w == "sleepy.wake":
            self.i += len(w)
            body.append(("wake",))
        elif w in STRING_OPS:
            # on its own line, a string command changes the variable itself
            e = self.primary()
            piped = self.peek(">") or self.peek("|")
            if e[1][0] == "var" and not piped:
                body.append(("set", e[1][1], e))
            else:
                body.append(("expr", e))
        else:
            body.append(("expr", self.primary()))

    def module_call(self, module, command):
        if module == "http":           # URLs may be written without quotes
            args = [self.raw("(", ")")]
            if command in ("get", "post"):
                args.append(self.raw("{", "}"))
            return ("module", module, command, args, True)
        args = []
        if self.peek("("):
            self.expect("(")
            while not self.eat(")"):
                args.append(self.expr())
                self.eat(",")
        return ("module", module, command, args, False)

    def list_target(self, w, needs_place):
        """(list, place) or just (place), which means the latest list."""
        self.expect("(")
        args = []
        while not self.eat(")"):
            args.append(self.expr())
            self.eat(",")
        wanted = 1 if needs_place else 0
        var = None
        if len(args) == wanted + 1 and args[0][0] == "var":
            var = args.pop(0)[1]
        if len(args) != wanted:
            raise self.error(f"use {w} (list, place)" if needs_place
                             else f"use {w} (list)")
        return var, args[0] if args else None

    def if_rest(self):
        branches = [(self.cond(), self.block())]
        other = []
        while self.keyword("else"):
            blk = self.block()
            # else {if cond {...}} means "elif"
            if len(blk) == 1 and blk[0][0] == "if" and not blk[0][2]:
                branches.extend(blk[0][1])
            else:
                other = blk
                break
        return ("if", branches, other)

    # conditions: there are no booleans, only comparisons
    def cond(self):
        left = self.cond_and()
        while self.keyword("or"):
            left = ("or", left, self.cond_and())
        return left

    def cond_and(self):
        left = self.cond_one()
        while self.keyword("and"):
            left = ("and", left, self.cond_one())
        return left

    def cond_one(self):
        if self.keyword("not"):
            return ("not", self.cond_one())
        start = self.i
        if self.eat("("):                  # grouped condition?
            try:
                inner = self.cond()
                self.expect(")")
                if inner[0] != "lonely":   # "(x) > 2" is math, not a group
                    return inner
                self.i = start
            except LangError:
                self.i = start
        left = self.expr()
        for op in ("==", "!=", "<=", ">=", "<", ">"):
            if self.eat(op):
                return ("cmp", op, left, self.expr())
        if left[0] == "var":
            return ("lonely", left)
        raise self.error("a condition needs a comparison")

    def expr(self):
        left = self.term()
        while True:
            if self.eat("+"):
                left = ("math", "+", left, self.term())
            elif self.eat("-"):
                left = ("math", "-", left, self.term())
            else:
                return left

    def term(self):
        left = self.primary()
        while True:
            if self.eat("*"):
                left = ("math", "*", left, self.primary())
            elif self.eat("/"):
                left = ("math", "/", left, self.primary())
            elif self.keyword("mod"):
                left = ("math", "mod", left, self.primary())
            else:
                return left

    def primary(self):
        self.ws()
        if self.i >= len(self.s):
            raise self.error("unexpected end of file")
        if self.s[self.i] == '"':
            return ("lit", self.string())
        m = re.compile(r"\d+(\.\d+)?").match(self.s, self.i)
        if m:
            self.i = m.end()
            t = m.group()
            if "." in t:
                return ("lit", float(t))
            if len(t) > 4000:
                raise full_ram()
            return ("lit", fits(int(t)))
        if self.eat("-"):
            return ("math", "-", ("lit", 0), self.primary())
        if self.eat("("):
            e = self.expr()
            self.expect(")")
            return e
        w = self.word()
        if w is None:
            raise self.error(f"unexpected '{self.s[self.i]}'")
        self.i += len(w)
        if w in ("list.get", "list.length"):
            var, place = self.list_target(w, w == "list.get")
            return (w, var, place)
        if w == "get":
            kind = (self.word() or "").lower()
            if kind not in ("module", "github", "repo"):
                raise self.error('use get module "Sysdata", get github "link" or get repo')
            self.i += len(kind)
            return ("get", kind, None if kind == "repo" else self.expr())
        if w == "system.read":
            return (w, self.raw("(", ")"))
        if w == "input":
            self.expect("(")
            if self.eat(")"):
                return ("input", ("lit", ""))
            shown = self.expr()
            self.expect(")")
            return ("input", shown)
        if w in STRING_OPS:
            self.expect("(")
            value = self.expr()
            self.expect(")")
            option = None if w == "string.destroy" else self.raw("{", "}")
            return (w, value, option)
        if w in MATH_OPS:
            self.expect("(")
            args = []
            while not self.eat(")"):
                args.append(self.expr())
                self.eat(",")
            if len(args) != MATH_OPS[w]:
                raise self.error(f"{w} needs {MATH_OPS[w]} number(s)")
            return ("mathfn", w, args)
        if w == "random.range":
            self.expect("(")
            e = self.expr()
            self.expect(")")
            return ("rand", e)
        if w == "random.letter.range":
            kind, text = self.raw("(", ")")
            if kind != "raw" or not re.fullmatch(r"[A-Za-z]\s*-\s*[A-Za-z]", text):
                raise self.error("use random.letter.range(a-z)")
            return ("letter", text[0], text[-1])
        if w.count(".") == 1 and w.split(".")[0].lower() not in (
                "system", "random", "string", "math", "list", "loop", "end",
                "sleepy", "set"):
            return self.module_call(*w.lower().split("."))
        if w == "Log" or self.peek("("):
            self.expect("(")
            args = []
            while not self.eat(")"):
                args.append(self.expr())
                self.eat(",")
            return ("call", w, args)
        if "." in w or w in RESERVED:
            raise self.error(f"unexpected '{w}'")
        return ("var", w)


# ---------------------------------------------------------------- runtime
class Runtime:
    def __init__(self, sandbox=False, timeout=True):
        self.deadline = time.monotonic() + TIME_LIMIT if timeout else None
        self.calls = 0
        self.overflow = 0
        self.global_funcs = {}
        self.depth = 0
        self.steps = 0
        self.awake = False             # True after sleepy.wake
        self.latest = ""               # most recently updated value
        self.interrupt = False         # set to end the current sleepy
        self.stopped = False           # set by the window's Stop button
        self.modules = {}              # name: commands
        self.last_list = None          # (variables, name) of the latest list
        self.pipes = []                # output being piped: [parts, length]
        self.sandbox = os.path.realpath("sandbox") if sandbox else None
        if self.sandbox:
            os.makedirs(self.sandbox, exist_ok=True)

    def lookup(self, name, scopes):
        if name == "OVERFLOW":
            return self.overflow
        if name == "WORD_COUNT":       # words in the latest updated variable
            return len(str(self.latest).split())
        for variables, _ in reversed(scopes):
            if name in variables:
                return variables[name]
        raise undefined(name)

    def assign(self, name, value, scopes):
        if name in GLOBALS:
            raise LangError(0x0d, "GLOBAL_VAR_OVERWRITE", name)
        scopes[-1][0][name] = value
        self.latest = value
        if isinstance(value, LList):
            self.last_list = (scopes[-1][0], name)

    def tick(self):
        self.steps += 1
        if self.steps > MAX_STEPS:
            raise LangError(0x0c, "STEPS_TOO_MUCH")
        self.check_time()

    def check_time(self):
        if self.stopped:
            raise KeyboardInterrupt
        if self.deadline is not None and time.monotonic() > self.deadline:
            raise LangError(0x0b, "TIMEOUT")

    def find_list(self, name, scopes):
        if name is None:
            if self.last_list is None:
                raise bad_value("there is no list yet")
            variables, name = self.last_list
        else:
            self.lookup(name, scopes)
            variables = next((v for v, _ in reversed(scopes) if name in v), {})
        if not isinstance(variables.get(name), LList):
            raise bad_value(f"{name} is not a list")
        return variables, name

    def place(self, expr, last, scopes):
        n = self.integer(self.eval(expr, scopes))
        if not 0 <= n <= last:
            raise bad_value(f"no place {n} in that list")
        return n

    def change_list(self, op, name, where, value, scopes):
        new = None if value is None else self.eval(value, scopes)
        variables, name = self.find_list(name, scopes)
        items = list(variables[name])
        last = len(items) if op == "list.add" else len(items) - 1
        n = self.place(where, last, scopes)
        if op == "list.add":
            items.insert(n, new)
        elif op == "list.overwrite":
            items[n] = new
        else:
            del items[n]
        variables[name] = self.latest = make_list(items)
        self.last_list = (variables, name)

    def get(self, kind, argument, scopes):
        if kind == "module":
            wanted = str(self.eval(argument, scopes)).lower()
            self.modules[wanted] = load_module(wanted)
            return ""
        link = ORIGINAL_REPO if kind == "repo" else str(self.eval(argument, scopes))
        address, name, is_repo = github_address(link)
        self.check_time()
        start = time.monotonic()
        data = fetch(address)
        folder = os.path.join(self.sandbox or os.getcwd(), "downloads")
        saved = save_download(data, name, is_repo, folder)
        if self.deadline is not None:  # downloading is not TIMEOUT
            self.deadline += time.monotonic() - start
        self.call("Log", [saved], scopes)  # say where it went; nothing is run
        return saved

    def use_module(self, name, command, args, is_raw, scopes):
        if name not in self.modules:
            raise undefined(f'{name}.{command} (first use: get module "{name}")')
        function = self.modules[name].get(command)
        if function is None:
            raise undefined(f"{name}.{command}")
        read = self.text if is_raw else self.eval
        values = [read(a, scopes) for a in args]
        self.check_time()
        start = time.monotonic()
        try:
            result = function(*values)
        except LangError:
            raise
        except Exception as err:
            raise bad_value(f"{name}.{command} failed: {err}")
        if is_raw and self.deadline is not None:   # waiting for websites
            self.deadline += time.monotonic() - start
        if isinstance(result, list):
            return make_list(result)
        return "" if result is None else fits(result)

    def wake_typed(self):
        """True if "sleepy.stop" was typed while a script sleeps in a terminal."""
        try:
            if not sys.stdin.isatty():
                return False
            import select
            if not select.select([sys.stdin], [], [], 0)[0]:
                return False
            return sys.stdin.readline().strip().lower() == "sleepy.stop"
        except Exception:              # not every system can do this
            return False

    def sleep(self, ms):
        if not isinstance(ms, (int, float)) or ms < 0:
            raise bad_value("sleepy needs a number of milliseconds, 0 or more")
        self.check_time()
        start = time.monotonic()
        left = ms
        self.interrupt = False         # only stops a wait that is running now
        while left > 0 and not self.awake and not self.stopped:
            if self.interrupt or self.wake_typed():
                break
            nap = min(left, 50)
            time.sleep(nap / 1000)
            left -= nap
        if self.stopped:
            raise KeyboardInterrupt
        if self.deadline is not None:  # the timeout timer pauses while asleep
            self.deadline += time.monotonic() - start

    def ask(self, shown):
        start = time.monotonic()
        try:
            typed = input(str(shown))
        except EOFError:
            typed = ""
        if self.deadline is not None:  # waiting for you is not TIMEOUT
            self.deadline += time.monotonic() - start
        return as_value(typed)

    def block(self, body, scopes):
        funcs = scopes[-1][1]
        saved = dict(funcs)               # def is local to its block
        try:
            for st in body:
                self.check_time()
                self.run(st, scopes)
        finally:
            funcs.clear()
            funcs.update(saved)

    def run(self, st, scopes):
        kind = st[0]
        if kind == "set":
            self.assign(st[1], self.eval(st[2], scopes), scopes)
        elif kind in ("def", "sdef"):
            target = self.global_funcs if kind == "sdef" else scopes[-1][1]
            target[st[1]] = (st[2], st[3], list(scopes))
        elif kind == "if":
            for cond, body in st[1]:
                if self.test(cond, scopes):
                    return self.block(body, scopes)
            self.block(st[2], scopes)
        elif kind == "loop":
            n = None
            if st[1] is not None:
                n = self.integer(self.eval(st[1], scopes))
            done = 0
            try:
                while n is None or done < n:
                    self.tick()
                    self.block(st[2], scopes)
                    done += 1
            except LoopEnd:
                pass
        elif kind == "while":
            try:
                while self.test(st[1], scopes):
                    self.tick()
                    self.block(st[2], scopes)
            except LoopEnd:
                pass
        elif kind == "loop_end":
            raise LoopEnd()
        elif kind == "return":
            raise Return(self.eval(st[1], scopes))
        elif kind == "end":
            if st[1] is None:
                raise Exit(0)
            code = self.integer(self.eval(st[1], scopes))
            if not 0 <= code <= 255:
                raise bad_value("EPCode must be 0-255")
            raise Exit(code)               # never touches OVERFLOW
        elif kind == "sealion":
            if st[1] in GLOBALS:
                raise LangError(0x0a, "SEALION", f"you set {st[1]} to sealion")
            self.assign(st[1], random.choice(SEALION_NOISES), scopes)
        elif kind == "pipe":
            self.pipe(st[1], st[2], st[3], scopes)
        elif kind == "sleepy":
            self.sleep(self.eval(st[1], scopes))
        elif kind == "modulelist":
            self.call("Log", [module_list()], scopes)
        elif kind == "sleep_stop":
            self.interrupt = True      # nothing is waiting while this line runs
        elif kind == "list_change":
            self.change_list(*st[1:], scopes)
        elif kind == "wake":
            self.awake = True
        elif kind == "fs":
            self.filesystem(st[1], st[2], st[3], scopes)
        else:
            self.eval(st[1], scopes)

    def pipe(self, st, var, append, scopes):
        if var in GLOBALS:             # fail before anything runs
            raise LangError(0x0d, "GLOBAL_VAR_OVERWRITE", var)
        caught = [[], 0]
        value = ""

        def store():
            new = as_value("\n".join(caught[0])) if caught[0] else value
            if append:
                try:
                    old = str(self.lookup(var, scopes))
                except LangError:
                    old = ""
                if old:
                    new = fits(f"{old}\n{new}")
            self.assign(var, new, scopes)

        self.pipes.append(caught)
        try:
            if st[0] == "expr":
                value = self.eval(st[1], scopes)
            else:
                self.run(st, scopes)
        except (LoopEnd, Return):      # keep what was printed before leaving
            store()
            raise
        finally:
            self.pipes.pop()
        store()

    def integer(self, v):
        if isinstance(v, int):
            return v
        raise bad_value(f"expected a whole number, got {v!r}")

    def test(self, c, scopes):
        k = c[0]
        if k == "or":
            return self.test(c[1], scopes) or self.test(c[2], scopes)
        if k == "and":
            return self.test(c[1], scopes) and self.test(c[2], scopes)
        if k == "not":
            return not self.test(c[1], scopes)
        if k == "lonely":
            self.eval(c[1], scopes)        # True -> UNDEFINED_NAME
            raise bad_value("a condition needs a comparison")
        a, b = self.eval(c[2], scopes), self.eval(c[3], scopes)
        try:
            return {"==": lambda: a == b, "!=": lambda: a != b,
                    "<": lambda: a < b, ">": lambda: a > b,
                    "<=": lambda: a <= b, ">=": lambda: a >= b}[c[1]]()
        except TypeError:
            raise bad_value(f"cannot compare {a!r} and {b!r}")

    def eval(self, e, scopes):
        k = e[0]
        if k == "lit":
            return e[1]
        if k == "var":
            return self.lookup(e[1], scopes)
        if k == "math":
            a, b = self.eval(e[2], scopes), self.eval(e[3], scopes)
            try:
                return fits(self.math(e[1], a, b))
            except (OverflowError, ValueError):
                raise bad_value("number out of range")
        if k == "call":
            return self.call(e[1], [self.eval(a, scopes) for a in e[2]], scopes)
        if k == "rand":
            n = self.integer(self.eval(e[1], scopes))
            if n < 0:
                raise bad_value("random.range needs 0 or more")
            return random.randint(0, n)
        if k == "letter":
            lo, hi = sorted((ord(e[1]), ord(e[2])))
            return random.choice([chr(c) for c in range(lo, hi + 1) if chr(c).isalpha()])
        if k == "system.read":
            path = self.path(e[1], scopes)
            try:
                with open(path, encoding="utf-8") as f:
                    return fits(f.read(MAX_TEXT + 1))
            except (OSError, UnicodeError) as err:
                raise LangError(0x04, "FILE_ERROR", str(err))
        if k == "mathfn":
            args = [self.eval(a, scopes) for a in e[2]]
            try:
                return fits(self.math_op(e[1], args))
            except ZeroDivisionError:
                raise LangError(0x06, "DIVIDE_BY_ZERO")
            except (OverflowError, ValueError):
                raise bad_value("number out of range")
        if k == "list":
            return make_list([self.eval(i, scopes) for i in e[1]])
        if k in ("list.get", "list.length"):
            variables, name = self.find_list(e[1], scopes)
            items = variables[name]
            if k == "list.length":
                return len(items)
            return items[self.place(e[2], len(items) - 1, scopes)]
        if k == "get":
            return self.get(e[1], e[2], scopes)
        if k == "module":
            return self.use_module(*e[1:], scopes)
        if k == "input":
            return self.ask(self.eval(e[1], scopes))
        if k in STRING_OPS:
            return fits(self.string_op(k, str(self.eval(e[1], scopes)), e[2], scopes))
        raise bad_value(f"unknown expression {k}")

    def string_op(self, op, value, option, scopes):
        if op == "string.rmletter":
            letter = self.text(option, scopes)
            if not letter:
                raise bad_value("which letter should be removed?")
            return value.replace(letter, "")
        if op == "string.encode":
            # format names win over variables with the same name
            kind = option[1] if option[0] == "raw" else ""
            if kind.lower().rstrip(".") not in ENCODERS:
                kind = self.text(option, scopes)
            encoder = ENCODERS.get(kind.lower().rstrip("."))
            if encoder is None:
                raise bad_value("use hash, base32, sha-1 or base64")
            return encoder(value.encode("utf-8", errors="replace"))
        return self.destroy(value)

    def destroy(self, value):
        if len(value) > MAX_DESTROY:
            raise LangError(0x08, "CPU_OVERLOAD", "too much to destroy")
        chars = list(reversed(value))                  # 1. reverse
        for _ in range(len(chars)):                    # 2. move letters around
            c = chars.pop(random.randrange(len(chars)))
            chars.insert(random.randrange(len(chars) + 1), c)
        if chars:                                      # 3. replace some
            count = random.randint(1, max(1, len(chars) // 3))
            alphabet = "abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ"
            for i in random.sample(range(len(chars)), count):
                chars[i] = random.choice(alphabet.replace(chars[i], ""))
        return "".join(chars)

    def math_op(self, name, args):
        if not all(isinstance(a, (int, float)) for a in args):
            raise bad_value(f"{name} only takes numbers")
        short = name.split(".")[1]
        symbols = {"add": "+", "sub": "-", "mul": "*", "div": "/", "mod": "mod"}
        if short in symbols:           # same rules as + - * / mod
            return self.math(symbols[short], *args)
        if short == "pow":
            a, b = args
            if isinstance(a, int) and isinstance(b, int) and b > 0:
                if (abs(a).bit_length() - 1) * b > MAX_BITS:
                    raise full_ram()
            result = a ** b
            if isinstance(result, complex):
                raise bad_value("that power is not a real number")
            return result
        if short == "sqrt":
            n = args[0]
            if isinstance(n, int) and n >= 0 and math.isqrt(n) ** 2 == n:
                return math.isqrt(n)
            return math.sqrt(n)
        if short == "round":           # 2.5 -> 3, -2.5 -> -3
            n = abs(args[0])
            whole = math.floor(n) + (n - math.floor(n) >= 0.5)
            return whole if args[0] >= 0 else -whole
        return {"min": min, "max": max, "abs": abs, "floor": math.floor,
                "ceil": math.ceil}[short](*args)

    def math(self, op, a, b):
        if isinstance(a, list) or isinstance(b, list):
            if not (op == "+" and (isinstance(a, str) or isinstance(b, str))):
                raise bad_value(f"cannot use '{op}' on a list")
        if op == "+" and (isinstance(a, str) or isinstance(b, str)):
            return f"{a}{b}"
        if isinstance(a, str) or isinstance(b, str):
            raise bad_value(f"cannot use '{op}' on text")
        if op in ("/", "mod") and b == 0:
            raise LangError(0x06, "DIVIDE_BY_ZERO")
        if op == "+":
            return a + b
        if op == "-":
            return a - b
        if op == "*":
            return a * b
        if op == "/":
            if isinstance(a, int) and isinstance(b, int) and a % b == 0:
                return a // b
            return a / b
        self.overflow += int(abs(a) // abs(b))     # every wrap counts
        return a % b

    def call(self, name, args, scopes):
        if name == "Log":
            if not self.pipes:
                print(*args, flush=True)
            else:
                line = " ".join(str(a) for a in args)
                caught = self.pipes[-1]
                caught[1] += len(line) + 1
                if caught[1] > MAX_TEXT:
                    raise full_ram()
                caught[0].append(line)
            return ""
        func = None
        for _, funcs in reversed(scopes):
            if name in funcs:
                func = funcs[name]
                break
        func = func or self.global_funcs.get(name)
        if func is None:
            raise undefined(name + "()")
        self.calls += 1
        if self.calls > MAX_CALLS:
            raise LangError(0x08, "CPU_OVERLOAD")
        self.tick()
        params, body, outer = func
        if len(args) != len(params):
            raise bad_value(f"{name} needs {len(params)} value(s)")
        if self.depth >= MAX_DEPTH:                # process overflow
            self.overflow += 1
            return 0
        self.depth += 1
        try:
            own = {name: func} if name in outer[-1][1] else {}
            self.block(body, outer + [(dict(zip(params, args)), own)])
        except Return as r:
            return r.value
        except LoopEnd:
            raise syntax("loop.end outside a loop")
        finally:
            self.depth -= 1
        return ""

    def text(self, item, scopes):
        kind, value = item
        if kind == "expr":
            return str(self.eval(value, scopes))
        if NAME.fullmatch(value):
            try:
                return str(self.lookup(value, scopes))
            except LangError:
                pass
        return value

    def path(self, item, scopes):
        p = self.text(item, scopes)
        if not self.sandbox:
            if not os.path.isabs(p):
                raise LangError(0x04, "FILE_ERROR", f"use a full path: {p}")
            return p
        rel = os.path.splitdrive(p)[1].lstrip("/\\")
        full = os.path.realpath(os.path.join(self.sandbox, rel))
        if os.path.commonpath([full, self.sandbox]) != self.sandbox:
            raise LangError(0x05, "NOT_ALLOWED", "path leaves the sandbox")
        return full

    def filesystem(self, op, first, second, scopes):
        path = self.path(first, scopes)
        try:
            if op == "system.write":
                if not os.path.isfile(path):
                    raise LangError(0x04, "FILE_ERROR", f"no such file: {path}")
                with open(path, "w", encoding="utf-8") as f:
                    f.write(self.text(second, scopes))
            elif op in ("system.create", "system.create.data"):
                data = self.text(second, scopes) if second else ""
                with open(path, "x", encoding="utf-8") as f:
                    f.write(data)
            elif op in ("system.create.dir", "system.create.dir.data"):
                os.mkdir(path)
                if second:
                    for n in self.text(second, scopes).split(","):
                        n = n.strip()
                        if n != os.path.basename(n) or n in ("", ".", ".."):
                            raise bad_value(f"bad file name: {n!r}")
                        open(os.path.join(path, n), "x").close()
            else:
                dest = self.path(second, scopes)
                if os.path.exists(dest):
                    raise LangError(0x04, "FILE_ERROR", f"already exists: {dest}")
                shutil.move(path, dest)
        except OSError as err:
            raise LangError(0x04, "FILE_ERROR", str(err))


def execute(source, sandbox=False, timeout=True):
    code, _ = attempt(lambda: Runtime(sandbox, timeout).block(
        Parser(source).program(), [({}, {})]))
    return code


def attempt(action):
    """Run something. Returns (exit code, did the script ask to end?)."""
    try:
        action()
    except Exit as e:
        return e.code, True
    except LangError as e:
        print(e, file=sys.stderr)
        return e.code, False
    except LoopEnd:
        print(syntax("loop.end outside a loop"), file=sys.stderr)
        return 1, False
    except Return:
        print(syntax("return outside a definition"), file=sys.stderr)
        return 1, False
    except RecursionError:
        print("Error 0x07: TOO_DEEP", file=sys.stderr)
        return 7, False
    except MemoryError:
        print(full_ram(), file=sys.stderr)
        return 9, False
    except KeyboardInterrupt:
        print("stopped", file=sys.stderr)
        return 130, False
    return 0, False


# ---------------------------------------------------------------- prompt
HELP = """Type LangMix code. Open brackets continue on the next line.
  run file.lm    run a file
  -no-timeout    turn TIMEOUT off
  --sandbox      keep files inside ./sandbox
  end            quit"""


def unfinished(source):
    """True while a bracket or string is still open."""
    depth, quote, escaped = 0, False, False
    for c in source:
        if escaped:
            escaped = False
        elif quote:
            escaped = c == "\\"
            quote = c != '"'
        elif c == '"':
            quote = True
        elif c in "({":
            depth += 1
        elif c in ")}":
            depth -= 1
    return quote or depth > 0


def drop_typeahead():
    """Forget keys (like Enter) pressed while a long script was running."""
    try:
        if not sys.stdin.isatty():
            return
        try:
            import termios
        except ImportError:                # Windows
            import msvcrt
            while msvcrt.kbhit():
                msvcrt.getwch()
        else:
            termios.tcflush(sys.stdin, termios.TCIFLUSH)
    except Exception:                      # some phone apps allow neither
        pass


def prompt(flags):
    rt = Runtime("--sandbox" in flags, "-no-timeout" not in flags)
    scopes = [({}, {})]              # kept between lines
    print('LangMix. Type "help" for help.')

    def run(source):
        rt.steps = rt.calls = rt.depth = 0
        rt.awake = False
        if rt.deadline is not None:
            rt.deadline = time.monotonic() + TIME_LIMIT
        for statement in Parser(source).program():
            rt.run(statement, scopes)

    def run_file(path):
        """A file runs on its own, so its 'end' keeps the prompt open."""
        try:
            with open(path, encoding="utf-8-sig") as f:
                source = f.read()
        except (OSError, UnicodeError) as err:
            print(LangError(0x04, "FILE_ERROR", str(err)), file=sys.stderr)
            return
        code = execute(source, rt.sandbox is not None, rt.deadline is not None)
        print(f"(file finished, EPCode {code})")

    while True:
        try:
            source = input("Langmix > ")
            # phone keyboards like curly quotes
            source = source.replace("“", '"').replace("”", '"')
            while unfinished(source):
                more = input("      ... ")
                if not more.strip():
                    break
                source += "\n" + more.replace("“", '"').replace("”", '"')
        except EOFError:
            print()
            return 0
        except KeyboardInterrupt:
            print()
            continue
        command = source.strip()
        if command.lower() == "help":
            print(HELP)
        elif command == "-no-timeout":
            rt.deadline = None
            print("TIMEOUT is off")
        elif command == "--sandbox":
            rt.sandbox = os.path.realpath("sandbox")
            os.makedirs(rt.sandbox, exist_ok=True)
            print("sandbox is on")
        else:
            start = time.monotonic()
            is_run = command.lower().startswith("run ")
            if is_run and not command[4:].lstrip().startswith("("):
                run_file(command[4:].strip())
                ended = False
            else:
                code, ended = attempt(lambda: run(source))
            if ended:
                return code
            if time.monotonic() - start > 1:
                drop_typeahead()


if __name__ == "__main__":
    args = sys.argv[1:]
    flags = set()
    while args and args[0] in ("--sandbox", "-no-timeout"):
        flags.add(args.pop(0))
    if not args:
        sys.exit(prompt(flags))
    if len(args) != 1:
        print(__doc__)
        sys.exit(2)
    try:
        with open(args[0], encoding="utf-8-sig") as f:
            source = f.read()
    except (OSError, UnicodeError) as err:
        print(LangError(0x04, "FILE_ERROR", str(err)), file=sys.stderr)
        sys.exit(4)
    sys.exit(execute(source, "--sandbox" in flags, "-no-timeout" not in flags))
