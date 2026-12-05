"""LangMix module "Sysdata": facts about the system.  get module "Sysdata" """
import os
import platform
import time

COMMANDS = {
    "os": platform.system,
    "python": platform.python_version,
    "machine": platform.machine,
    "cpus": lambda: os.cpu_count() or 1,
    "date": lambda: time.strftime("%Y-%m-%d"),
    "time": lambda: time.strftime("%H:%M:%S"),
    "folder": os.getcwd,
}
