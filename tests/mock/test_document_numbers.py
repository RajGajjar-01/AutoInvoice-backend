import uuid
from datetime import date

import pytest

from app.exceptions import ConflictError, ValidationError
from app.services import document_numbers as dn


class FakeRepo:
    def __init__(self, prefix: str | None = None) -> None:
        self._prefix = prefix
        self.counters: dict[tuple, int] = {}
        self.issued: set[tuple] = set()

    async def prefix(self, owner_id, document_type):
        return self._prefix

    async def last_value(self, owner_id, document_type, year):
        return self.counters.get((owner_id, document_type, year), 0)

    async def next_value(self, owner_id, document_type, year):
        key = (owner_id, document_type, year)
        self.counters[key] = self.counters.get(key, 0) + 1
        return self.counters[key]

    async def is_issued(self, owner_id, document_type, year, key):
        return (owner_id, document_type, year, key) in self.issued

    async def claim(self, owner_id, document_type, year, key):
        k = (owner_id, document_type, year, key)
        if k in self.issued:
            return False
        self.issued.add(k)
        return True

    async def rollback(self):
        pass


def test_financial_year_runs_april_to_march():
    assert dn.financial_year(date(2027, 3, 31)) == 2026
    assert dn.financial_year(date(2027, 4, 1)) == 2027
    assert dn.financial_year_label(2026) == "2026-27"
    assert dn.financial_year_label(2099) == "2099-00"


def test_format_fits_gst_rules():
    assert dn.format_number("INV-", "invoice", 2026, 1) == "INV/26-27/0001"
    assert dn.format_number(None, "challan", 2026, 12) == "CHL/26-27/0012"
    assert dn.format_number(" #- ", "quotation", 2026, 1) == "QUO/26-27/0001"
    long = dn.format_number("ACMEBILLS", "invoice", 2026, 123456)
    assert long == "ACM/26-27/123456"
    assert len(long) == 16


def test_validate_number():
    assert dn.validate_number(" INV/1 ", "invoice") == "INV/1"
    for bad in ["", "A" * 17, "INV 1", "INV#1"]:
        with pytest.raises(ValidationError):
            dn.validate_number(bad, "invoice")


@pytest.mark.anyio
async def test_allocate_skips_numbers_typed_by_hand():
    repo, owner, day = FakeRepo("INV-"), uuid.uuid4(), date(2026, 12, 1)
    await dn.claim(repo, owner, "invoice", day, "inv/26-27/0002")
    assert await dn.preview(repo, owner, "invoice", day) == ("INV/26-27/0001", 2026)
    assert await dn.allocate(repo, owner, "invoice", day) == "INV/26-27/0001"
    assert await dn.preview(repo, owner, "invoice", day) == ("INV/26-27/0003", 2026)
    assert await dn.allocate(repo, owner, "invoice", day) == "INV/26-27/0003"
    with pytest.raises(ConflictError, match="already used in financial year 2026-27"):
        await dn.claim(repo, owner, "invoice", day, "INV/26-27/0003")
