import uuid
from datetime import datetime

from sqlalchemy import DateTime
from sqlmodel import Field, SQLModel

from app.core.time import get_datetime_utc


class DocumentCounter(SQLModel, table=True):
    """The last serial handed out per owner, document type and financial year.

    Rows only ever count up, so a number is never handed out twice, even after
    the document that had it is deleted.
    """

    __tablename__ = "document_counters"

    owner_id: uuid.UUID = Field(
        foreign_key="user.id", primary_key=True, ondelete="CASCADE"
    )
    document_type: str = Field(max_length=20, primary_key=True)
    # The calendar year the financial year starts in (April 2026 to March 2027
    # is 2026).
    financial_year: int = Field(primary_key=True)
    last_value: int = Field(default=0)
    updated_at: datetime = Field(
        default_factory=get_datetime_utc, sa_type=DateTime(timezone=True)
    )


class IssuedDocumentNumber(SQLModel, table=True):
    """Every number ever used by a document, kept after the document is deleted.

    The primary key makes a number unique per owner, document type and
    financial year (compared case-insensitively: `number_key` is upper case).
    """

    __tablename__ = "issued_document_numbers"

    owner_id: uuid.UUID = Field(
        foreign_key="user.id", primary_key=True, ondelete="CASCADE"
    )
    document_type: str = Field(max_length=20, primary_key=True)
    financial_year: int = Field(primary_key=True)
    number_key: str = Field(max_length=50, primary_key=True)
    created_at: datetime = Field(
        default_factory=get_datetime_utc, sa_type=DateTime(timezone=True)
    )
