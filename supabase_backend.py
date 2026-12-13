import logging
import os
import uuid
from datetime import date, datetime
from pathlib import Path
from zoneinfo import ZoneInfo

from postgrest.exceptions import APIError
from storage3.utils import StorageException
from supabase import Client, create_client

logger = logging.getLogger(__name__)

STUDENTS_TABLE = "students"
ATTENDANCE_TABLE = "attendance"
PHOTO_BUCKET = "student-photos"
PAGE_SIZE = 1000

_client = None


class SupabaseConfigurationError(RuntimeError):
    pass


class StudentNotFoundError(RuntimeError):
    pass


class DuplicateStudentError(RuntimeError):
    pass


def get_client() -> Client:
    global _client
    if _client is None:
        url = os.environ.get("SUPABASE_URL")
        key = os.environ.get("SUPABASE_KEY")
        if not url or not key:
            raise SupabaseConfigurationError(
                "Configure SUPABASE_URL and SUPABASE_KEY on the server."
            )
        _client = create_client(url, key)
    return _client


def _timezone() -> ZoneInfo:
    return ZoneInfo(os.environ.get("ATTENDANCE_TIMEZONE", "Asia/Kolkata"))


def today() -> date:
    return datetime.now(_timezone()).date()


def _all_students():
    client = get_client()
    students = []
    start = 0
    while True:
        page = (
            client.table(STUDENTS_TABLE)
            .select("id,name,photo_path,active")
            .range(start, start + PAGE_SIZE - 1)
            .execute()
            .data
        )
        students.extend(page)
        if len(page) < PAGE_SIZE:
            return students
        start += PAGE_SIZE


def get_roster():
    return sorted(
        (student["name"] for student in _all_students() if student["active"]),
        key=str.casefold,
    )


def get_roster_images():
    client = get_client()
    images = []
    for student in _all_students():
        if not student["active"]:
            continue
        content = client.storage.from_(PHOTO_BUCKET).download(student["photo_path"])
        images.append((student["name"], bytes(content)))
    return images


def read_attendance_records(date_filter=None):
    client = get_client()
    records = []
    start = 0
    while True:
        query = (
            client.table(ATTENDANCE_TABLE)
            .select("attendance_date,checked_in_at,students(name)")
            .order("attendance_date", desc=True)
            .order("checked_in_at", desc=True)
            .range(start, start + PAGE_SIZE - 1)
        )
        if date_filter is not None:
            query = query.eq("attendance_date", date_filter.isoformat())
        page = query.execute().data
        records.extend(page)
        if len(page) < PAGE_SIZE:
            break
        start += PAGE_SIZE

    timezone = _timezone()
    formatted = []
    for row in records:
        student = row["students"]
        checked_in_at = datetime.fromisoformat(row["checked_in_at"].replace("Z", "+00:00"))
        formatted.append(
            {
                "name": student["name"],
                "time": checked_in_at.astimezone(timezone).strftime("%H:%M:%S"),
                "date": date.fromisoformat(row["attendance_date"]).strftime("%d/%m/%Y"),
            }
        )
    return formatted


def mark_attendance(name):
    client = get_client()
    students = (
        client.table(STUDENTS_TABLE)
        .select("id")
        .eq("name", name)
        .eq("active", True)
        .limit(1)
        .execute()
        .data
    )
    if not students:
        raise StudentNotFoundError(f"{name} is no longer on the active roster.")

    try:
        client.table(ATTENDANCE_TABLE).insert(
            {
                "student_id": students[0]["id"],
                "attendance_date": today().isoformat(),
            }
        ).execute()
    except APIError as error:
        if isinstance(error, APIError) and error.code == "23505":
            return False
        raise
    return True


def reset_today_attendance():
    client = get_client()
    today_value = today().isoformat()
    existing = (
        client.table(ATTENDANCE_TABLE)
        .select("id")
        .eq("attendance_date", today_value)
        .execute()
        .data
    )
    if existing:
        (
            client.table(ATTENDANCE_TABLE)
            .delete()
            .eq("attendance_date", today_value)
            .execute()
        )
    return len(existing)


def add_students(photos):
    client = get_client()
    existing_names = {student["name"].casefold() for student in _all_students()}
    conflicts = [name for name, _, _ in photos if name.casefold() in existing_names]
    if conflicts:
        raise DuplicateStudentError(
            f"Already enrolled: {', '.join(conflicts)}. Choose different filenames."
        )

    uploaded_paths = []
    rows = []
    try:
        for name, filename, image_bytes in photos:
            extension = Path(filename).suffix.lower()
            path = f"{uuid.uuid4()}{extension}"
            content_type = {
                ".jpg": "image/jpeg",
                ".jpeg": "image/jpeg",
                ".png": "image/png",
                ".bmp": "image/bmp",
            }[extension]
            client.storage.from_(PHOTO_BUCKET).upload(
                path,
                image_bytes,
                file_options={"content-type": content_type, "upsert": "false"},
            )
            uploaded_paths.append(path)
            rows.append({"name": name, "photo_path": path, "active": True})

        client.table(STUDENTS_TABLE).insert(rows).execute()
    except (APIError, StorageException) as error:
        if uploaded_paths:
            try:
                client.storage.from_(PHOTO_BUCKET).remove(uploaded_paths)
            except StorageException:
                logger.exception("Could not remove uploaded photos after student enrollment failed")
        if isinstance(error, APIError) and error.code == "23505":
            raise DuplicateStudentError(
                "A student with one of those names was just added. Refresh and try again."
            ) from error
        raise

    return [row["name"] for row in rows]
