"""Ba việc vào cùng lúc qua admit.py (khoá + sổ), rồi việc thứ tư vào sau khi ba việc thoát."""

from __future__ import annotations

import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).parent
LEDGER = HERE / "claims.jsonl"
LEDGER.unlink(missing_ok=True)


def job(name: str, delay: int) -> subprocess.Popen[bytes]:
    return subprocess.Popen([sys.executable, str(HERE / "admit.py"), str(LEDGER), name, str(delay)])


ps = [job(n, 5) for n in "ABC"]
for p in ps:
    p.wait()
print(
    "sổ sau khi ba việc thoát (chưa dọn):", LEDGER.read_text(encoding="utf-8").strip().replace("\n", " | "), flush=True
)
job("D", 0).wait()
LEDGER.unlink(missing_ok=True)
