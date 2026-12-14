from fastapi.testclient import TestClient
from sqlmodel import Session

from app.core.config import settings
from tests.utils.user import authentication_token_from_email
from tests.utils.utils import random_email

URL = f"{settings.API_V1_STR}/invoices"


def _setup(client: TestClient, db: Session) -> tuple[dict[str, str], str]:
    headers = authentication_token_from_email(
        client=client, email=random_email(), db=db
    )
    r = client.post(
        f"{settings.API_V1_STR}/customers/", headers=headers, json={"name": "Acme"}
    )
    return headers, r.json()["id"]


def _create(client, headers, customer_id, **extra):
    body = {"invoice_date": "2026-12-01", "customer_id": customer_id, **extra}
    return client.post(f"{URL}/", headers=headers, json=body)


def test_consecutive_numbers_per_type_and_year(client: TestClient, db: Session) -> None:
    headers, cid = _setup(client, db)
    preview = client.get(
        f"{URL}/next-number",
        headers=headers,
        params={"document_type": "invoice", "invoice_date": "2026-12-01"},
    )
    assert preview.status_code == 200
    assert preview.json() == {
        "document_type": "invoice",
        "financial_year": "2026-27",
        "invoice_number": "INV/26-27/0001",
    }
    # Previewing uses nothing up.
    again = client.get(
        f"{URL}/next-number", headers=headers, params=preview.request.url.params
    )
    assert again.json()["invoice_number"] == "INV/26-27/0001"

    first = _create(client, headers, cid)
    second = _create(client, headers, cid, invoice_number="")
    quote = _create(client, headers, cid, document_type="quotation")
    march = _create(client, headers, cid, invoice_date="2027-03-31")
    april = _create(client, headers, cid, invoice_date="2027-04-01")
    assert first.status_code == 201, first.text
    assert first.json()["invoice_number"] == "INV/26-27/0001"
    assert second.json()["invoice_number"] == "INV/26-27/0002"
    assert quote.json()["invoice_number"] == "QUO/26-27/0001"
    assert march.json()["invoice_number"] == "INV/26-27/0003"
    assert april.json()["invoice_number"] == "INV/27-28/0001"

    # A deleted document's number is not handed out again.
    client.delete(f"{URL}/{march.json()['id']}", headers=headers)
    assert _create(client, headers, cid).json()["invoice_number"] == "INV/26-27/0004"


def test_manual_numbers(client: TestClient, db: Session) -> None:
    headers, cid = _setup(client, db)
    # A number typed in by hand that the series would reach is skipped.
    manual = _create(client, headers, cid, invoice_number=" INV/26-27/0001 ")
    assert manual.status_code == 201
    assert manual.json()["invoice_number"] == "INV/26-27/0001"
    preview = client.get(
        f"{URL}/next-number", headers=headers, params={"invoice_date": "2026-12-01"}
    )
    assert preview.json()["invoice_number"] == "INV/26-27/0002"
    assert _create(client, headers, cid).json()["invoice_number"] == "INV/26-27/0002"

    dup = _create(client, headers, cid, invoice_number="inv/26-27/0002")
    assert dup.status_code == 400
    assert dup.json() == {
        "detail": "Invoice number inv/26-27/0002 is already used in financial year 2026-27"
    }
    # The same number is fine for another document type or financial year.
    assert (
        _create(
            client,
            headers,
            cid,
            invoice_number="INV/26-27/0002",
            document_type="quotation",
        ).status_code
        == 201
    )
    assert (
        _create(
            client,
            headers,
            cid,
            invoice_number="INV/26-27/0002",
            invoice_date="2027-04-01",
        ).status_code
        == 201
    )

    bad = _create(client, headers, cid, invoice_number="INV 2026/12345678")
    assert bad.status_code == 422
    assert bad.json() == {
        "detail": 'Invoice number must be 1 to 16 characters using only letters, digits, "-" and "/"'
    }

    # Changing a number on update follows the same rules; the old one stays used.
    inv_id = manual.json()["id"]
    taken = client.put(
        f"{URL}/{inv_id}", headers=headers, json={"invoice_number": "INV/26-27/0002"}
    )
    assert taken.status_code == 400
    same = client.put(
        f"{URL}/{inv_id}",
        headers=headers,
        json={"invoice_number": "INV/26-27/0001", "notes": "x"},
    )
    assert same.status_code == 200
    moved = client.put(
        f"{URL}/{inv_id}", headers=headers, json={"invoice_number": "CUSTOM-7"}
    )
    assert moved.json()["invoice_number"] == "CUSTOM-7"
    reuse = _create(client, headers, cid, invoice_number="INV/26-27/0001")
    assert reuse.status_code == 400
