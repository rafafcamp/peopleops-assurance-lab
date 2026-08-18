"""Synthetic capacity and timecard file validation and persistence."""

from __future__ import annotations

import hashlib
import math
import sqlite3
import zipfile
from datetime import date
from io import BytesIO
from pathlib import Path
from typing import Any

import pandas as pd

from opsguard.audit_service import record_audit_event, utc_now
from opsguard.case_service import ValidationError


MAX_UPLOAD_BYTES = 5 * 1024 * 1024
MAX_IMPORT_ROWS = 10_000
EXPECTED_COLUMNS = ("employee_id", "reporting_period", "expected_hours", "fictional_hourly_rate")
REPORTED_COLUMNS = ("employee_id", "reporting_period", "reported_hours")


class ImportValidationError(ValidationError):
    """Validation failure containing clear row-level feedback."""

    def __init__(self, errors: list[str]):
        self.errors = errors
        super().__init__("Import blocked: " + " ".join(errors[:5]))


def _next_id(connection: sqlite3.Connection, table: str, column: str, prefix: str) -> str:
    allowed = {
        ("import_batches", "batch_id", "BATCH"),
        ("expected_capacity", "expected_id", "EXP"),
        ("reported_timecards", "reported_id", "REP"),
    }
    if (table, column, prefix) not in allowed:
        raise RuntimeError("Unsupported import identifier")
    values = connection.execute(f"SELECT {column} FROM {table}").fetchall()
    numbers = [
        int(row[0].removeprefix(f"{prefix}-"))
        for row in values
        if row[0].startswith(f"{prefix}-") and row[0].removeprefix(f"{prefix}-").isdigit()
    ]
    return f"{prefix}-{max(numbers, default=0) + 1:05d}"


def _read_frame(file_name: str, content: bytes) -> pd.DataFrame:
    extension = Path(file_name).suffix.lower()
    if extension not in {".csv", ".xlsx"}:
        raise ImportValidationError(["Use a CSV or non-macro XLSX file."])
    if extension == ".xlsx":
        try:
            with zipfile.ZipFile(BytesIO(content)) as archive:
                if any("vbaproject.bin" in name.lower() for name in archive.namelist()):
                    raise ImportValidationError(["Macro-enabled workbooks are not accepted."])
        except zipfile.BadZipFile:
            raise ImportValidationError(["The XLSX file is not a valid workbook."]) from None
    try:
        frame = (
            pd.read_csv(BytesIO(content), dtype=str, keep_default_na=False)
            if extension == ".csv"
            else pd.read_excel(BytesIO(content), dtype=str, keep_default_na=False)
        )
    except ImportValidationError:
        raise
    except Exception as error:
        raise ImportValidationError([f"The file could not be read: {error}"]) from None
    frame.columns = [str(column).strip() for column in frame.columns]
    return frame


def _number(value: Any, *, row_number: int, label: str, maximum: float) -> tuple[float | None, str | None]:
    try:
        result = float(str(value).strip())
    except (TypeError, ValueError):
        return None, f"Row {row_number}: {label} must be a number."
    if not math.isfinite(result) or result < 0 or result > maximum:
        return None, f"Row {row_number}: {label} must be between 0 and {maximum:g}."
    return result, None


def validate_import(
    connection: sqlite3.Connection,
    *,
    data_type: str,
    file_name: str,
    content: bytes,
    synthetic_confirmed: bool,
) -> list[dict[str, Any]]:
    """Validate an entire upload and return normalized rows without writing data."""
    normalized_type = data_type.strip().upper()
    required = EXPECTED_COLUMNS if normalized_type == "EXPECTED_CAPACITY" else REPORTED_COLUMNS if normalized_type == "REPORTED_TIMECARD" else None
    if required is None:
        raise ImportValidationError(["Data type must be Expected capacity or Reported timecard."])
    errors: list[str] = []
    if not synthetic_confirmed:
        errors.append("Confirm that the upload contains synthetic data only.")
    if not content:
        errors.append("Select a non-empty file.")
    if len(content) > MAX_UPLOAD_BYTES:
        errors.append("The file exceeds the 5 MB demonstration limit.")
    if errors:
        raise ImportValidationError(errors)
    frame = _read_frame(Path(file_name).name, content)
    missing = [column for column in required if column not in frame.columns]
    if missing:
        raise ImportValidationError([f"Missing required columns: {', '.join(missing)}."])
    if len(frame) == 0:
        raise ImportValidationError(["The file contains no data rows."])
    if len(frame) > MAX_IMPORT_ROWS:
        raise ImportValidationError([f"The file exceeds the {MAX_IMPORT_ROWS:,}-row demonstration limit."])

    employee_ids = {
        row[0]
        for row in connection.execute("SELECT person_id FROM people WHERE role = 'EMPLOYEE'")
    }
    normalized_rows = []
    for index, source in frame.iterrows():
        source_row = int(index) + 2
        employee_id = str(source["employee_id"]).strip().upper()
        if not employee_id:
            errors.append(f"Row {source_row}: employee_id is required.")
        elif employee_id not in employee_ids:
            errors.append(f"Row {source_row}: employee_id {employee_id} is not a fictional employee.")
        period_raw = str(source["reporting_period"]).strip()
        try:
            reporting_period = date.fromisoformat(period_raw)
            if reporting_period.weekday() != 0:
                errors.append(f"Row {source_row}: reporting_period must be a Monday.")
        except ValueError:
            reporting_period = None
            errors.append(f"Row {source_row}: reporting_period must use YYYY-MM-DD.")

        if normalized_type == "EXPECTED_CAPACITY":
            hours, hours_error = _number(source["expected_hours"], row_number=source_row, label="expected_hours", maximum=168)
            rate, rate_error = _number(source["fictional_hourly_rate"], row_number=source_row, label="fictional_hourly_rate", maximum=10_000)
            errors.extend(item for item in (hours_error, rate_error) if item)
            normalized_rows.append({"employee_id": employee_id, "reporting_period": reporting_period.isoformat() if reporting_period else period_raw, "expected_hours": hours, "fictional_hourly_rate": rate, "source_row": source_row})
        else:
            hours, hours_error = _number(source["reported_hours"], row_number=source_row, label="reported_hours", maximum=168)
            if hours_error:
                errors.append(hours_error)
            normalized_rows.append({"employee_id": employee_id, "reporting_period": reporting_period.isoformat() if reporting_period else period_raw, "reported_hours": hours, "source_row": source_row})
    if errors:
        raise ImportValidationError(errors)
    return normalized_rows


def import_file(
    connection: sqlite3.Connection,
    *,
    data_type: str,
    file_name: str,
    content: bytes,
    synthetic_confirmed: bool,
    actor_id: str,
) -> str:
    """Validate and atomically store one synthetic upload and its metadata."""
    actor = connection.execute("SELECT person_id FROM people WHERE person_id = ?", (actor_id,)).fetchone()
    if actor is None:
        raise ValidationError("Import actor was not found.")
    normalized_type = data_type.strip().upper()
    rows = validate_import(
        connection,
        data_type=normalized_type,
        file_name=file_name,
        content=content,
        synthetic_confirmed=synthetic_confirmed,
    )
    batch_id = _next_id(connection, "import_batches", "batch_id", "BATCH")
    timestamp = utc_now()
    with connection:
        connection.execute(
            """INSERT INTO import_batches
               (batch_id, data_type, file_name, file_sha256, row_count, imported_by,
                imported_at, is_synthetic)
               VALUES (?, ?, ?, ?, ?, ?, ?, 1)""",
            (batch_id, normalized_type, Path(file_name).name, hashlib.sha256(content).hexdigest(), len(rows), actor_id, timestamp),
        )
        if normalized_type == "EXPECTED_CAPACITY":
            start = int(_next_id(connection, "expected_capacity", "expected_id", "EXP").split("-")[1])
            connection.executemany(
                """INSERT INTO expected_capacity
                   (expected_id, batch_id, employee_id, reporting_period, expected_hours,
                    fictional_hourly_rate, source_row, created_at)
                   VALUES (?, ?, ?, ?, ?, ?, ?, ?)""",
                [(f"EXP-{start + offset:05d}", batch_id, row["employee_id"], row["reporting_period"], row["expected_hours"], row["fictional_hourly_rate"], row["source_row"], timestamp) for offset, row in enumerate(rows)],
            )
        else:
            start = int(_next_id(connection, "reported_timecards", "reported_id", "REP").split("-")[1])
            connection.executemany(
                """INSERT INTO reported_timecards
                   (reported_id, batch_id, employee_id, reporting_period, reported_hours,
                    source_row, created_at)
                   VALUES (?, ?, ?, ?, ?, ?, ?)""",
                [(f"REP-{start + offset:05d}", batch_id, row["employee_id"], row["reporting_period"], row["reported_hours"], row["source_row"], timestamp) for offset, row in enumerate(rows)],
            )
        record_audit_event(
            connection,
            case_id=None,
            entity_type="IMPORT_BATCH",
            entity_id=batch_id,
            action="SYNTHETIC_FILE_IMPORTED",
            actor_id=actor_id,
            details={"data_type": normalized_type, "file_name": Path(file_name).name, "row_count": len(rows), "sha256": hashlib.sha256(content).hexdigest()},
        )
    return batch_id


def list_import_batches(connection: sqlite3.Connection, data_type: str | None = None) -> list[dict[str, Any]]:
    """List stored import metadata without retaining original uploaded files."""
    query = """SELECT b.*, p.full_name AS imported_by_name
               FROM import_batches AS b JOIN people AS p ON p.person_id = b.imported_by"""
    parameters: tuple[str, ...] = ()
    if data_type:
        query += " WHERE b.data_type = ?"
        parameters = (data_type.strip().upper(),)
    query += " ORDER BY b.imported_at DESC, b.batch_id DESC"
    return [dict(row) for row in connection.execute(query, parameters)]
