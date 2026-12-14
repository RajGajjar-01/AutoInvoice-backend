"""GST-compliant document numbers (CGST Rule 46).

A number is at most 16 characters of letters, digits, "-" and "/", and is
unique per owner, document type and financial year (April to March). The
server hands out consecutive serials as `PREFIX/YY-YY/NNNN`, e.g.
`INV/26-27/0001`. Users may type their own number instead; it must follow the
same character rules and must not have been used before in that financial
year, even by a deleted document.
"""

import re
import uuid
from datetime import date

from app.exceptions import ConflictError, ValidationError
from app.repositories.document_number_repository import DocumentNumberRepository

MAX_LENGTH = 16
_VALID = re.compile(r"[A-Za-z0-9/-]{1,16}")
_NOT_ALLOWED = re.compile(r"[^A-Za-z0-9/-]")

DEFAULT_PREFIXES = {
    "invoice": "INV",
    "quotation": "QUO",
    "proforma": "PRO",
    "challan": "CHL",
}
LABELS = {
    "invoice": "Invoice",
    "quotation": "Quotation",
    "proforma": "Proforma invoice",
    "challan": "Delivery challan",
}


def type_name(document_type: object) -> str:
    return str(getattr(document_type, "value", document_type) or "invoice")


def financial_year(day: date) -> int:
    """The calendar year the financial year containing `day` starts in."""
    return day.year if day.month >= 4 else day.year - 1


def financial_year_label(year: int) -> str:
    return f"{year}-{(year + 1) % 100:02d}"


def format_number(prefix: str | None, document_type: str, year: int, seq: int) -> str:
    """`INV/26-27/0001`. A prefix too long for 16 characters is shortened."""
    clean = _NOT_ALLOWED.sub("", prefix or "").rstrip("-/")
    clean = clean or DEFAULT_PREFIXES[document_type]
    fy = f"{year % 100:02d}-{(year + 1) % 100:02d}"
    serial = f"{seq:04d}"
    room = max(MAX_LENGTH - len(fy) - len(serial) - 2, 1)
    return f"{clean[:room]}/{fy}/{serial}"


def number_key(number: str) -> str:
    return number.strip().upper()


def validate_number(number: str, document_type: str) -> str:
    number = number.strip()
    if not _VALID.fullmatch(number):
        raise ValidationError(
            f"{LABELS[document_type]} number must be 1 to {MAX_LENGTH} characters "
            'using only letters, digits, "-" and "/"'
        )
    return number


async def preview(
    repo: DocumentNumberRepository,
    owner_id: uuid.UUID,
    document_type: object,
    day: date,
) -> tuple[str, int]:
    """The number the next save will get, without using it up."""
    doc_type = type_name(document_type)
    year = financial_year(day)
    prefix = await repo.prefix(owner_id, doc_type)
    seq = await repo.last_value(owner_id, doc_type, year) + 1
    while True:
        number = format_number(prefix, doc_type, year, seq)
        if not await repo.is_issued(owner_id, doc_type, year, number_key(number)):
            return number, year
        seq += 1


async def allocate(
    repo: DocumentNumberRepository,
    owner_id: uuid.UUID,
    document_type: object,
    day: date,
) -> str:
    """Takes the next serial. Serials already typed in by hand are skipped."""
    doc_type = type_name(document_type)
    year = financial_year(day)
    prefix = await repo.prefix(owner_id, doc_type)
    while True:
        seq = await repo.next_value(owner_id, doc_type, year)
        number = format_number(prefix, doc_type, year, seq)
        if await repo.claim(owner_id, doc_type, year, number_key(number)):
            return number


async def claim(
    repo: DocumentNumberRepository,
    owner_id: uuid.UUID,
    document_type: object,
    day: date,
    number: str,
) -> None:
    """Records `number` as used, or fails when it was used before."""
    doc_type = type_name(document_type)
    year = financial_year(day)
    if not await repo.claim(owner_id, doc_type, year, number_key(number)):
        await repo.rollback()
        raise ConflictError(
            f"{LABELS[doc_type]} number {number.strip()} is already used "
            f"in financial year {financial_year_label(year)}"
        )
