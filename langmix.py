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
import math
import os
import random
import re
import shutil
import sys
import time

SEALION_NOISES = ["ARF ARF", "AUGH AUGH AUGH", "OW OW OW", "ORT ORT",
                  "BWAAAARK", "AAAUUUGHHH"]
GLOBALS = {"OVERFLOW", "WORD_COUNT"}
RESERVED = {"set", "def", "sdef", "if", "else", "loop", "return", "end",
            "mod", "and", "or", "not", "inf", "Log", "sealion", "sleepy",
            "input"}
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
    "OVERFLOW", "WORD_COUNT", "sleepy", "sleepy.wake", "input", *STRING_OPS, *MATH_OPS)}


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
        self.stopped = False           # set by the window's Stop button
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

    def sleep(self, ms):
        if not isinstance(ms, (int, float)) or ms < 0:
            raise bad_value("sleepy needs a number of milliseconds, 0 or more")
        self.check_time()
        start = time.monotonic()
        left = ms
        while left > 0 and not self.awake and not self.stopped:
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
