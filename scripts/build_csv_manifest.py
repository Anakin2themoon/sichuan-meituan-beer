"""Build a portable inventory for CSV deliverables while preserving repo-relative paths."""
import argparse
import csv
import hashlib
import json
from datetime import datetime, timezone
from pathlib import Path


def inspect_csv(path: Path, root: Path) -> dict:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    with path.open("r", encoding="utf-8-sig", newline="") as stream:
        reader = csv.reader(stream)
        columns = next(reader, [])
        rows = sum(1 for _ in reader)
    return {
        "path": path.relative_to(root).as_posix(),
        "bytes": path.stat().st_size,
        "rows": rows,
        "columns": columns,
        "sha256": digest.hexdigest(),
    }


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--root", type=Path, default=Path(__file__).resolve().parents[1])
    parser.add_argument("--output", type=Path, default=None)
    args = parser.parse_args()
    root = args.root.resolve()
    files = sorted((root / "result").rglob("*.csv"))
    output = args.output or (root / "result" / "CSV_MANIFEST.json")
    manifest = {
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "csv_count": len(files),
        "files": [inspect_csv(path, root) for path in files],
    }
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(json.dumps(manifest, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(f"Wrote {output}; indexed {len(files)} CSV files")


if __name__ == "__main__":
    main()
