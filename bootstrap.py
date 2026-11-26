"""One command: python bootstrap.py (Python 3.11+)."""
import os
from pathlib import Path
import subprocess
import sys
import urllib.request
import venv

ROOT = Path(__file__).resolve().parent
os.chdir(ROOT)
env = ROOT / '.venv'
python = env / ('Scripts/python.exe' if os.name == 'nt' else 'bin/python')
if not python.exists():
    venv.create(env, with_pip=True)
subprocess.run([str(python), '-m', 'pip', 'install', '-r', 'requirements.txt'], check=True)
vendor = ROOT / 'static/vendor/vue.global.prod.js'
if not vendor.exists():
    vendor.parent.mkdir(parents=True, exist_ok=True)
    with urllib.request.urlopen('https://unpkg.com/vue@3.5.13/dist/vue.global.prod.js', timeout=60) as r:
        vendor.write_bytes(r.read())
subprocess.run([str(python), 'app.py'], check=True)
