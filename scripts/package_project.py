"""Package source only; runtime data and local selector profiles are excluded."""
from pathlib import Path
from zipfile import ZIP_DEFLATED, ZipFile
import hashlib
from datetime import datetime
from zoneinfo import ZoneInfo

root = Path(__file__).resolve().parents[1]
stamp = datetime.now(ZoneInfo("Asia/Shanghai")).strftime("%Y%m%d")
out = root.parent / "deliverables" / ("sichuan-meituan-beer-progress-" + stamp + ".zip")
out.parent.mkdir(parents=True, exist_ok=True)
folders = {"beer_system", "config", "db", "docs", "fixtures", "scripts", "static", "tests"}
top = {"README.md", ".gitignore", ".env.example", "pyproject.toml", "requirements.txt",
       "requirements-dev.txt", "requirements-lock.windows.txt", "requirements-u2.txt"}
with ZipFile(out, "w", ZIP_DEFLATED) as archive:
    for path in sorted(root.rglob("*")):
        relative = path.relative_to(root)
        if not path.is_file() or not (relative.parts[0] in folders or str(relative) in top):
            continue
        if any(part in {"__pycache__", ".pytest_cache", ".mypy_cache"} for part in relative.parts):
            continue
        if path.suffix in {".pyc", ".db"} or path.name.endswith(".local.yaml"):
            continue
        archive.write(path, Path(root.name) / relative)
with ZipFile(out) as archive:
    assert archive.testzip() is None
    assert not any("/data/" in name or "/.venv/" in name for name in archive.namelist())
print(str(out))
print("SHA256 " + hashlib.sha256(out.read_bytes()).hexdigest())

