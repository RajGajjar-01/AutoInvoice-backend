import uuid

from sqlalchemy import text
from sqlmodel.ext.asyncio.session import AsyncSession

# Company settings column holding each document type's prefix.
_PREFIX_COLUMNS = {
    "invoice": "invoice_prefix",
    "quotation": "quotation_prefix",
    "proforma": "proforma_prefix",
    "challan": "challan_prefix",
}


class DocumentNumberRepository:
    """Counters and the register of used numbers. Nothing here commits: the
    caller's insert or update commits it, so a failed save gives the number
    back."""

    def __init__(self, session: AsyncSession) -> None:
        self.session = session

    async def prefix(self, owner_id: uuid.UUID, document_type: str) -> str | None:
        column = _PREFIX_COLUMNS[document_type]
        result = await self.session.execute(
            text(f"SELECT {column} FROM company_settings WHERE owner_id = :o"),
            {"o": owner_id},
        )
        return result.scalar_one_or_none()

    async def last_value(
        self, owner_id: uuid.UUID, document_type: str, financial_year: int
    ) -> int:
        result = await self.session.execute(
            text(
                "SELECT last_value FROM document_counters "
                "WHERE owner_id = :o AND document_type = :t AND financial_year = :y"
            ),
            {"o": owner_id, "t": document_type, "y": financial_year},
        )
        return result.scalar_one_or_none() or 0

    async def next_value(
        self, owner_id: uuid.UUID, document_type: str, financial_year: int
    ) -> int:
        """Counts up and returns the new value. The row stays locked until the
        transaction ends, so concurrent saves take turns."""
        result = await self.session.execute(
            text(
                "INSERT INTO document_counters "
                "(owner_id, document_type, financial_year, last_value, updated_at) "
                "VALUES (:o, :t, :y, 1, now()) "
                "ON CONFLICT (owner_id, document_type, financial_year) DO UPDATE "
                "SET last_value = document_counters.last_value + 1, updated_at = now() "
                "RETURNING last_value"
            ),
            {"o": owner_id, "t": document_type, "y": financial_year},
        )
        return int(result.scalar_one())

    async def is_issued(
        self, owner_id: uuid.UUID, document_type: str, financial_year: int, key: str
    ) -> bool:
        result = await self.session.execute(
            text(
                "SELECT 1 FROM issued_document_numbers WHERE owner_id = :o "
                "AND document_type = :t AND financial_year = :y AND number_key = :k"
            ),
            {"o": owner_id, "t": document_type, "y": financial_year, "k": key},
        )
        return result.first() is not None

    async def claim(
        self, owner_id: uuid.UUID, document_type: str, financial_year: int, key: str
    ) -> bool:
        """Records the number as used. False when it was already used."""
        result = await self.session.execute(
            text(
                "INSERT INTO issued_document_numbers "
                "(owner_id, document_type, financial_year, number_key, created_at) "
                "VALUES (:o, :t, :y, :k, now()) ON CONFLICT DO NOTHING RETURNING 1"
            ),
            {"o": owner_id, "t": document_type, "y": financial_year, "k": key},
        )
        return result.first() is not None

    async def rollback(self) -> None:
        await self.session.rollback()
