#!/usr/bin/env python3
"""A window for LangMix. Keep this file in the same folder as langmix.py."""
import importlib.machinery
import importlib.util
import os
import queue
import re
import sys
import threading
import tkinter as tk
from tkinter import filedialog


def load_langmix():
    """Find the interpreter even if a phone renamed it, e.g. "Langmix (1).py"."""
    try:
        here = os.path.dirname(os.path.abspath(__file__))
    except NameError:
        here = os.getcwd()
    folders = list(dict.fromkeys([here, os.getcwd()]))
    seen = []
    for folder in folders:
        try:
            names = os.listdir(folder)
        except OSError:
            continue
        seen += [os.path.join(folder, n) for n in names]
        found = [os.path.join(folder, n) for n in names
                 if re.fullmatch(r"langmix( ?\(\d+\))?(\.py)?(\.txt)?", n, re.I)]
        found = [f for f in found if os.path.isfile(f)]
        if found:
            path = max(found, key=os.path.getmtime)       # the newest copy
            loader = importlib.machinery.SourceFileLoader("langmix", path)
            spec = importlib.util.spec_from_loader("langmix", loader)
            module = importlib.util.module_from_spec(spec)
            loader.exec_module(module)
            if "WORD_COUNT" not in getattr(module, "GLOBALS", ()):
                sys.exit(f"{path} is an old version. Download the newest langmix.py.")
            return module
    sys.exit("Cannot find langmix.py. Looked in: " + ", ".join(folders)
             + "\nFiles seen: " + (", ".join(seen[:30]) or "none"))


langmix = load_langmix()

HELP = {
    "Commands": """Log ("hi")            print
set (x) {5}           set a variable
input ("Name? ")      ask for typing
sealion (x)           sealion noise
def f(a) { }          local definition
sdef f(a) { }         global definition
return (x)            return a value
random.range(10)      0 to 10
random.letter.range(a-z)
end                   exit
end.epcode(7)         exit with EPCode
"a loose string is a comment\"""",
    "If / loops": """if x > 1 {
} else {if x == 1 {
}} else {
}

loop (3) { }
loop (inf) { }
loop.while (x < 3) { }
loop.end              leave a loop

== != < > <= >= and or not""",
    "Math": """+ - * / mod

math.add (a, b)    math.sub (a, b)
math.mul (a, b)    math.div (a, b)
math.mod (a, b)    math.pow (a, b)
math.min (a, b)    math.max (a, b)
math.sqrt (a)      math.abs (a)
math.floor (a)     math.ceil (a)
math.round (a)

Log (math.add (2, 3))""",
    "Wait": """sleepy (500)    wait 500 milliseconds
sleepy.wake     skip all later sleeps
sleepy.stop     (button) end the current wait

Sleeping does not count towards TIMEOUT.""",
    "Text": """string.rmletter (x) {a}
string.encode (x) {base64}
    hash, sha-1, base32, base64
string.destroy (x)""",
    "Files": """Use full paths.

system.create (path)
system.create.data (path) {data}
system.create.dir (path)
system.create.dir.data (path) {a.txt, b.txt}
system.write (path) {data}
system.read (path)
system.move (from) (to)""",
    "Pipes": """Log ("one") > x     replace x
Log ("two") >> x    add a line to x
math.add (2, 3) | y     same as >""",
    "Globals": """OVERFLOW      counts mod wraps and
              process overflows
WORD_COUNT    words in the most recently
              updated variable

set (s) {"I like sealions"}
Log (WORD_COUNT)    prints 3

You cannot set them.""",
    "Lists": """set.list (a) {"x", "y"}
list.add (0) {"first"}     latest list
list.add (a, 1) {"z"}      named list
list.overwrite (a, 0) {"new"}
list.rm (a, 0)
list.get (a, 0)
list.length (a)

Places start at 0.""",
    "Get": """get module "Sysdata"
Log (Sysdata.os)
    os, python, machine, cpus,
    date, time, folder

get github "https://github.com/..."
get repo        the LangMix repo

Files go to the downloads folder.
Nothing downloaded is run.""",
    "HTTP": """modulelist      all modules and sizes

get module "http"

http.get (1000) {https://example.com}
    first 1000 bytes
http.post (hello) {https://...}
http.code (https://example.com)
http.httpcp (https://example.com)

Log (http.code (https://example.com))""",
    "Errors": """0x01 SYNTAX_ERROR
0x02 UNDEFINED_NAME
0x03 BAD_VALUE
0x04 FILE_ERROR
0x05 NOT_ALLOWED
0x06 DIVIDE_BY_ZERO
0x07 TOO_DEEP
0x08 CPU_OVERLOAD
0x09 FULL_RAM
0x0a SEALION
0x0b TIMEOUT
0x0c STEPS_TOO_MUCH
0x0d GLOBAL_VAR_OVERWRITE
0x0e NETWORK_ERROR""",
}

START = 'set (name) {input ("Name? ")}\nLog ("hi " + name)\n'


class Window:
    def __init__(self, root):
        self.root = root
        self.messages = queue.Queue(maxsize=500)
        self.runtime = None
        self.worker = None
        root.title("LangMix")
        if not hasattr(sys, "getandroidapilevel"):    # a PC: open big enough
            width = min(700, root.winfo_screenwidth())
            height = min(820, root.winfo_screenheight() - 80)
            root.geometry(f"{width}x{height}")

        buttons = tk.Frame(root)
        buttons.pack(side="top", fill="x")
        for i, (label, action) in enumerate((
                ("Run", self.run), ("Check", self.check), ("Stop", self.stop),
                ("Help", self.help), ("Open", self.open), ("Save", self.save),
                ("sleepy.stop", self.wake))):
            tk.Button(buttons, text=label, command=action).grid(
                row=i // 3, column=i % 3, sticky="ew")
        for column in range(3):
            buttons.columnconfigure(column, weight=1)

        options = tk.Frame(root)
        options.pack(side="top", fill="x")
        self.sandbox = tk.BooleanVar(value=False)
        self.no_timeout = tk.BooleanVar(value=False)
        tk.Checkbutton(options, text="Sandbox", variable=self.sandbox).pack(side="left")
        tk.Checkbutton(options, text="No timeout",
                       variable=self.no_timeout).pack(side="left")

        # the input line sits near the top, so a phone keyboard cannot hide it
        self.waiting = None            # where to put the answer to input()
        self.question = tk.Label(root, text="Input (used by input)", anchor="w")
        self.question.pack(fill="x")
        row = tk.Frame(root)
        row.pack(side="top", fill="x")
        tk.Button(row, text="Send", command=self.answer).pack(side="right")
        self.entry = tk.Entry(row)
        self.entry.pack(side="left", fill="x", expand=True)
        self.entry.bind("<Return>", self.answer)

        self.code = tk.Text(root, width=40, height=12, undo=True, wrap="none")
        self.code.pack(fill="both", expand=True)
        self.code.insert("1.0", START)
        tk.Label(root, text="Output", anchor="w").pack(fill="x")
        self.output = tk.Text(root, width=40, height=10, state="disabled")
        self.output.pack(fill="both", expand=True)

        # send LangMix printing and typing through the window
        sys.stdout = sys.stderr = self
        langmix.input = self.ask
        self.poll()

    # ---- called from the running script (background thread)
    def send(self, item):
        while True:
            try:
                return self.messages.put(item, timeout=0.1)
            except queue.Full:
                if self.runtime and self.runtime.stopped:
                    return

    def write(self, text):
        self.send(("print", text))

    def flush(self):
        pass

    def ask(self, shown=""):
        answer = queue.Queue()
        self.send(("ask", shown, answer))
        while not (self.runtime and self.runtime.stopped):
            try:
                return answer.get(timeout=0.1)
            except queue.Empty:
                pass
        return ""

    # ---- the window (main thread)
    def show(self, text):
        self.output.config(state="normal")
        self.output.insert("end", text)
        self.output.delete("1.0", "end-2000l")     # keep the last lines only
        self.output.see("end")
        self.output.config(state="disabled")

    def poll(self):
        text = []
        for _ in range(200):
            try:
                item = self.messages.get_nowait()
            except queue.Empty:
                break
            if item[0] == "print":
                text.append(item[1])
                continue
            text.append(str(item[1]))
            self.waiting = item[2]
            self.question.config(text=f"Type here, then Send: {item[1]}")
            self.entry.delete(0, "end")
            self.entry.focus_set()
            break
        if text:
            self.show("".join(text))
        self.root.after(50, self.poll)

    def answer(self, event=None):
        if self.waiting is None:
            return
        typed = self.entry.get()
        self.show(typed + "\n")
        self.waiting.put(typed)
        self.forget_question()

    def forget_question(self):
        self.waiting = None
        self.entry.delete(0, "end")
        self.question.config(text="Input (used by input)")

    def source(self):
        text = self.code.get("1.0", "end-1c")
        return text.replace("“", '"').replace("”", '"')

    def busy(self):
        return self.worker is not None and self.worker.is_alive()

    def clear(self):
        self.output.config(state="normal")
        self.output.delete("1.0", "end")
        self.output.config(state="disabled")

    def run(self):
        if self.busy():
            return
        self.clear()
        self.forget_question()
        source = self.source()
        try:
            self.runtime = langmix.Runtime(self.sandbox.get(),
                                           not self.no_timeout.get())
        except OSError as err:
            return self.show(f"cannot make the sandbox: {err}\n")

        def work():
            def action():
                tree = langmix.Parser(source).program()
                self.runtime.block(tree, [({}, {})])
            code, _ = langmix.attempt(action)
            self.write(f"(finished, EPCode {code})\n")

        self.worker = threading.Thread(target=work, daemon=True)
        self.worker.start()

    def check(self):
        """Parse the code without running it."""
        if self.busy():
            return
        self.clear()
        try:
            langmix.Parser(self.source()).program()
            self.show("No syntax errors.\n")
        except langmix.LangError as err:
            self.show(f"{err}\n")
        except RecursionError:
            self.show("Error 0x07: TOO_DEEP\n")

    def stop(self):
        if self.busy():
            self.runtime.stopped = True
            self.forget_question()

    def wake(self):
        """End the sleepy that is running now; the script carries on."""
        if self.busy():
            self.runtime.interrupt = True

    def help(self):
        page = tk.Toplevel(self.root)
        page.title("LangMix help")
        topics = tk.Frame(page)
        topics.pack(fill="x")
        text = tk.Text(page, width=44, height=16, wrap="word")

        def pick(topic):
            text.config(state="normal")
            text.delete("1.0", "end")
            text.insert("1.0", HELP[topic])
            text.config(state="disabled")

        for i, topic in enumerate(HELP):
            tk.Button(topics, text=topic, command=lambda t=topic: pick(t)).grid(
                row=i // 3, column=i % 3, sticky="ew")
        for column in range(3):
            topics.columnconfigure(column, weight=1)
        tk.Button(page, text="Close", command=page.destroy).pack(side="bottom", fill="x")
        text.pack(fill="both", expand=True)
        pick("Commands")
        return page

    def open(self):
        path = filedialog.askopenfilename(parent=self.root)
        if not path:
            return
        try:
            with open(path, encoding="utf-8-sig") as f:
                text = f.read()
        except (OSError, UnicodeError) as err:
            return self.show(f"cannot open: {err}\n")
        self.code.delete("1.0", "end")
        self.code.insert("1.0", text)

    def save(self):
        path = filedialog.asksaveasfilename(parent=self.root, defaultextension=".lm")
        if not path:
            return
        try:
            with open(path, "w", encoding="utf-8") as f:
                f.write(self.source())
        except OSError as err:
            self.show(f"cannot save: {err}\n")


if __name__ == "__main__":
    main = tk.Tk()
    Window(main)
    main.mainloop()
