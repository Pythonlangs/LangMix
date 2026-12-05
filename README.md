# LangMix

A not-too-serious programming language written in Python 3. It's a strange mix of other languages' syntax.

## Run it

```
python3 langmix.py                     # opens the "Langmix > " prompt
python3 langmix.py --sandbox example.lm # runs the demo
python3 langmix.py --sandbox file.lm   # keeps file commands inside ./sandbox
python3 langmix.py -no-timeout file.lm # turns off TIMEOUT
```

At the prompt you can also type `help`, `run file.lm`, `--sandbox`, `-no-timeout` or `end`.

**Warning:** without `--sandbox`, scripts can create, overwrite and move your real files.

## Window

```
python3 langmix_window.py
```

Needs Tkinter, and `langmix.py` in the same folder. It has Run, Check (syntax only), Stop, Help, Open and Save buttons.

## Example

```
set (name) {input ("Name? ")}
Log ("hi " + name) "a loose string is a comment"

set (x) {37 mod 7}
Log (x, OVERFLOW) "prints 2 5"

if x > 5 {
    Log ("big")
} else {if x == 2 {
    Log ("two")
}} else {
    Log ("other")
}

loop (3) { Log ("yo") }
```

## Commands

Capitals don't matter in commands. They do matter in your own names.

| Command | What it does |
|---|---|
| `Log (a, b)` | Prints |
| `input ("text")` | Asks you to type something |
| `set (x) {5}` | Sets a variable |
| `sealion (x)` | Sets `x` to a sealion noise |
| `def name(a) { }` | Definition, local to its block |
| `sdef name(a) { }` | Global definition |
| `return (x)` | Returns a value |
| `if x > 1 { }` | If |
| `else {if x == 1 { }}` | Elif |
| `else { }` | Else |
| `loop (3) { }` | Repeats (number, variable or `inf`) |
| `loop.while (x < 3) { }` | While |
| `loop.end` | Leaves a loop |
| `sleepy (500)` | Waits 500 milliseconds (pauses the timeout) |
| `sleepy.wake` | Skips all later sleeps |
| `random.range(10)` | Random number from 0 to 10 |
| `random.letter.range(a-z)` | Random letter |
| `string.rmletter (x) {a}` | Removes a letter |
| `string.encode (x) {base64}` | `hash` (SHA-256), `sha-1`, `base32` or `base64` |
| `string.destroy (x)` | Makes text very confusing |
| `system.create (path)` | Creates a file |
| `system.create.data (path) {data}` | Creates a file with data |
| `system.create.dir (path)` | Creates a folder |
| `system.create.dir.data (path) {a.txt, b.txt}` | Creates a folder with empty files |
| `system.write (path) {data}` | Replaces a file's contents |
| `system.read (path)` | Reads a file |
| `system.move (from) (to)` | Moves a file |
| `end` or `end.terminate` | Exits |
| `end.epcode(7)` | Exits with an End Process Code (0 to 255) |

File paths must be full paths. Included modules are listed below.

**Math:** `+ - * / mod`

**Conditions:** `== != < > <= >= and or not` (there is no `True`)

## Pipes

Send what a command prints (or its result, if it prints nothing) into a variable.

```
Log ("one") > x       "replaces x"
Log ("two") >> x      "adds a new line to x"
math.add (2, 3) | y   "| works the same as >"
```

## Math

`math.add`, `math.sub`, `math.mul`, `math.div`, `math.mod`, `math.pow`, `math.min` and `math.max` take two numbers. `math.sqrt`, `math.abs`, `math.floor`, `math.ceil` and `math.round` take one.

## Lists

Places start at 0. Without a list name, a command uses the most recently updated list.

```
set.list (pets) {"cat", "dog"}
list.add (0) {"sealion"}          "at the start"
list.add (pets, 3) {"fish"}       "at the end of 3 items"
list.overwrite (pets, 1) {"lion"}
list.rm (pets, 0)
Log (pets)                        "prints [lion, dog, fish]"
Log (list.get (pets, 0), list.length (pets))
```

## sleepy.stop

Ends a `sleepy` wait that is running now. A script can't run another line while it waits, so type `sleepy.stop` and press Enter in the terminal during the wait (not available on every system), or use the `sleepy.stop` button in the window. As a script line it does nothing.

## Get

```
get module "Sysdata"
Make sure you unzipped the **modules.zip**
Log (Sysdata.os, Sysdata.date)    "also python, machine, cpus, time, folder"

get repo                          "downloads the original LangMix repo"
get github "https://github.com/Pythonlangs/HBin_inpython"
```

`get github` takes a link to a repository or a single file. Downloads go into a `downloads` folder, never overwrite anything and are never run automatically. Read downloaded code before running it.

## Modules and HTTP

Modules live in the `modules` folder next to `langmix.py`. Load one with `get module "name"`. `modulelist` prints every module and its size, one per line. Failed downloads and web requests give `0x0e` `NETWORK_ERROR`.

```
get module "http"
http.code (https://example.com) > status
Log (status)
Log (http.get (500) {https://example.com})    "first 500 bytes"
http.post (hello) {https://example.com} > reply
Log (http.httpcp (https://example.com))       "can the website brew coffee? (418)"
```

To make your own, add `modules/name.py` (lowercase) with a `COMMANDS` dictionary:

```python
COMMANDS = {"double": lambda x: x * 2}
```

```
get module "name"
Log (name.double (4))
```

Modules are Python code with full access to your device, so only add ones you trust. Scripts using `http` can send data over the internet.

## Included modules

| Module | Commands |
|---|---|
| `sysdata` | `os`, `python`, `machine`, `cpus`, `date`, `time`, `folder` |
| `http` | `get`, `post`, `code`, `httpcp` |
| `toolbox` | `upper`, `lower`, `reverse`, `length`, `replace`, `split`, `pick`, `dice`, `password`, `start`, `stopwatch` |
| `notes` | `save`, `add`, `read`, `delete`, `names`, `search`, `has` |

```
get module "notes"
notes.save ("shop", "milk")
Log (notes.read ("shop"))
```

Notes are saved as plain text in `notes.json` next to `langmix.py`.

## OVERFLOW

`OVERFLOW` is a read-only global variable. `mod` adds one for every wrap (`37 mod 7` adds 5). A call nested more than 100 deep is skipped and adds 1.

## WORD_COUNT

A read-only global variable: the number of words in the most recently updated variable.

```
set (s) {"I like sealions"}
Log (WORD_COUNT) "prints 3"
```

## Errors

| Code | Name |
|---|---|
| `0x01` | `SYNTAX_ERROR` |
| `0x02` | `UNDEFINED_NAME` |
| `0x03` | `BAD_VALUE` |
| `0x04` | `FILE_ERROR` |
| `0x05` | `NOT_ALLOWED` |
| `0x06` | `DIVIDE_BY_ZERO` |
| `0x07` | `TOO_DEEP` |
| `0x08` | `CPU_OVERLOAD` (over 1,000,000 calls, or too much to destroy) |
| `0x09` | `FULL_RAM` |
| `0x0a` | `SEALION` (you set a global variable to sealion) |
| `0x0b` | `TIMEOUT` (over 10 seconds) |
| `0x0c` | `STEPS_TOO_MUCH` (over 33,554,432 steps, can't be turned off) |
| `0x0d` | `GLOBAL_VAR_OVERWRITE` |
| `0x0e` | `NETWORK_ERROR` |
