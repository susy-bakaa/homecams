import hashlib
import json
import os
import re
import subprocess
from dataclasses import dataclass
from datetime import date, datetime, time
from pathlib import Path

from app.db import get_connection

MEDIA_ROOT = Path(os.getenv("HOMECAMS_MEDIA_ROOT", "/media"))
THUMB_ROOT = Path(os.getenv("HOMECAMS_THUMB_ROOT", "/data/thumbs"))

FILENAME_RE = re.compile(
    r"^(?P<camera>[A-Za-z0-9-]+)_(?P<hour>[01]\d|2[0-3])_(?P<minute>[0-5]\d)_(?P<second>[0-5]\d)\.mp4$",
    re.IGNORECASE,
)


@dataclass
class ScanResult:
    scanned_files: int = 0
    valid_files: int = 0
    invalid_files: int = 0
    inserted_or_updated: int = 0
    deleted_missing: int = 0


def parse_day_from_path(path: Path) -> date | None:
    try:
        relative = path.relative_to(MEDIA_ROOT)
    except ValueError:
        return None

    parts = relative.parts
    if len(parts) < 4:
        return None

    try:
        year = int(parts[0])
        month = int(parts[1])
        day = int(parts[2])
        return date(year, month, day)
    except (ValueError, TypeError):
        return None


def build_thumb_name(file_path: str) -> str:
    digest = hashlib.sha1(file_path.encode("utf-8")).hexdigest()
    return f"{digest}.jpg"


def probe_media(path: Path) -> tuple[float | None, int | None, int | None]:
    try:
        completed = subprocess.run(
            [
                "ffprobe",
                "-v",
                "error",
                "-select_streams",
                "v:0",
                "-show_entries",
                "stream=width,height:format=duration",
                "-of",
                "json",
                str(path),
            ],
            capture_output=True,
            text=True,
            timeout=15,
            check=True,
        )
    except (subprocess.SubprocessError, FileNotFoundError):
        return None, None, None

    try:
        data = json.loads(completed.stdout or "{}")
    except json.JSONDecodeError:
        return None, None, None

    duration = None
    width = None
    height = None

    format_data = data.get("format") or {}
    stream_list = data.get("streams") or []

    if format_data.get("duration") is not None:
        try:
            duration = float(format_data["duration"])
        except (TypeError, ValueError):
            duration = None

    if stream_list:
        stream = stream_list[0]
        try:
            width = int(stream["width"]) if stream.get("width") is not None else None
            height = int(stream["height"]) if stream.get("height") is not None else None
        except (TypeError, ValueError):
            width = None
            height = None

    return duration, width, height


def generate_thumbnail(path: Path, thumb_path: Path, duration_seconds: float | None) -> bool:
    thumb_path.parent.mkdir(parents=True, exist_ok=True)

    if duration_seconds and duration_seconds > 0:
        offset = min(2.0, max(0.0, duration_seconds * 0.25))
    else:
        offset = 0.0

    try:
        subprocess.run(
            [
                "ffmpeg",
                "-y",
                "-ss",
                f"{offset:.2f}",
                "-i",
                str(path),
                "-frames:v",
                "1",
                "-q:v",
                "3",
                str(thumb_path),
            ],
            capture_output=True,
            text=True,
            timeout=30,
            check=True,
        )
        return thumb_path.exists()
    except (subprocess.SubprocessError, FileNotFoundError):
        return False


def scan_recordings() -> ScanResult:
    result = ScanResult()

    if not MEDIA_ROOT.exists():
        return result

    THUMB_ROOT.mkdir(parents=True, exist_ok=True)
    seen_paths: set[str] = set()

    with get_connection() as conn:
        existing_rows = {
            row["file_path"]: row
            for row in conn.execute(
                """
                SELECT
                    file_path,
                    file_size,
                    file_mtime,
                    duration_seconds,
                    width,
                    height,
                    thumbnail_path
                FROM recordings
                """
            ).fetchall()
        }

        for path in MEDIA_ROOT.rglob("*.mp4"):
            if not path.is_file():
                continue

            result.scanned_files += 1

            match = FILENAME_RE.match(path.name)
            if not match:
                result.invalid_files += 1
                continue

            day_value = parse_day_from_path(path)
            if day_value is None:
                result.invalid_files += 1
                continue

            stat = path.stat()
            if stat.st_size <= 0:
                result.invalid_files += 1
                continue

            camera_name = match.group("camera")
            hour = int(match.group("hour"))
            minute = int(match.group("minute"))
            second = int(match.group("second"))

            recorded_dt = datetime.combine(
                day_value,
                time(hour=hour, minute=minute, second=second),
            )

            file_path = str(path.resolve())
            seen_paths.add(file_path)

            existing = existing_rows.get(file_path)
            duration_seconds = None
            width = None
            height = None
            thumbnail_rel = None

            thumb_name = build_thumb_name(file_path)
            thumb_path = THUMB_ROOT / thumb_name

            metadata_is_unchanged = (
                existing is not None
                and float(existing["file_mtime"] or 0) == float(stat.st_mtime)
                and int(existing["file_size"] or 0) == int(stat.st_size)
            )

            if metadata_is_unchanged:
                duration_seconds = existing["duration_seconds"]
                width = existing["width"]
                height = existing["height"]
                thumbnail_rel = existing["thumbnail_path"]

                if not thumbnail_rel or not (THUMB_ROOT / thumbnail_rel).exists():
                    thumbnail_rel = thumb_name if generate_thumbnail(path, thumb_path, duration_seconds) else None
            else:
                duration_seconds, width, height = probe_media(path)

                if duration_seconds is None:
                    result.invalid_files += 1
                    continue

                thumbnail_rel = thumb_name if generate_thumbnail(path, thumb_path, duration_seconds) else None

            conn.execute(
                """
                INSERT INTO recordings (
                    file_path,
                    filename,
                    camera_name,
                    recorded_at,
                    day_key,
                    hour,
                    minute,
                    second,
                    file_size,
                    file_mtime,
                    duration_seconds,
                    width,
                    height,
                    thumbnail_path,
                    updated_at
                )
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, CURRENT_TIMESTAMP)
                ON CONFLICT(file_path) DO UPDATE SET
                    filename=excluded.filename,
                    camera_name=excluded.camera_name,
                    recorded_at=excluded.recorded_at,
                    day_key=excluded.day_key,
                    hour=excluded.hour,
                    minute=excluded.minute,
                    second=excluded.second,
                    file_size=excluded.file_size,
                    file_mtime=excluded.file_mtime,
                    duration_seconds=excluded.duration_seconds,
                    width=excluded.width,
                    height=excluded.height,
                    thumbnail_path=excluded.thumbnail_path,
                    updated_at=CURRENT_TIMESTAMP
                """,
                (
                    file_path,
                    path.name,
                    camera_name,
                    recorded_dt.isoformat(timespec="seconds"),
                    recorded_dt.date().isoformat(),
                    hour,
                    minute,
                    second,
                    stat.st_size,
                    float(stat.st_mtime),
                    duration_seconds,
                    width,
                    height,
                    thumbnail_rel,
                ),
            )

            result.valid_files += 1
            result.inserted_or_updated += 1

        missing_rows = conn.execute(
            "SELECT file_path, thumbnail_path FROM recordings"
        ).fetchall()

        missing_paths = []
        missing_thumbs = []

        for row in missing_rows:
            if row["file_path"] not in seen_paths:
                missing_paths.append(row["file_path"])
                if row["thumbnail_path"]:
                    missing_thumbs.append(row["thumbnail_path"])

        if missing_paths:
            placeholders = ",".join("?" for _ in missing_paths)
            conn.execute(
                f"DELETE FROM recordings WHERE file_path IN ({placeholders})",
                tuple(missing_paths),
            )
            result.deleted_missing = len(missing_paths)

        conn.commit()

    for thumb_rel in set(missing_thumbs):
        thumb_file = THUMB_ROOT / thumb_rel
        if thumb_file.exists():
            try:
                thumb_file.unlink()
            except OSError:
                pass

    return result