"""Characterization tests for KYC service logic (SPECS §6.2, §6.3)."""
from sqlalchemy import text

from app.models.user import User
from app.repositories import kyc_repo
from app.services import kyc_service


def test_normalise_registration_strips_spaces_and_hyphens():
    assert kyc_service.normalise_registration("KA 01 AB-1234") == "KA01AB1234"
    assert kyc_service.normalise_registration("  mh01ab1234  ") == "MH01AB1234"


def test_map_vehicle_type_known_codes():
    assert kyc_service.map_vehicle_type("LMV") == ("car", False)
    assert kyc_service.map_vehicle_type("MCWG") == ("two_wheeler", False)
    # case-insensitive + whitespace tolerant
    assert kyc_service.map_vehicle_type("  lmv ") == ("car", False)


def test_map_vehicle_type_unknown_code_defaults_to_car_flagged():
    vehicle_type, is_unknown = kyc_service.map_vehicle_type("ZZZ-UNKNOWN")
    assert vehicle_type == "car"
    assert is_unknown is True


async def _make_customer(db, email="kyccust@test.com"):
    user = User(
        name="KYC Customer", email=email, phone="9876500000",
        password_hash="x", role="customer", status="active", kyc_status="pending",
    )
    db.add(user)
    await db.flush()
    return user


_AADHAAR_DATA = {
    "aadhaar_number": "123412341234",
    "name": "Verified Customer Name",
    "date_of_birth": "1990-01-01",
    "gender": "M",
}


async def test_aadhaar_callback_creates_customer_kyc(db):
    customer = await _make_customer(db)

    await kyc_service.process_aadhaar_callback(
        customer_id=customer.id, aadhaar_data=_AADHAAR_DATA,
        request_id="req-1", db=db,
    )

    kyc = await kyc_repo.get_customer_kyc(db, customer.id)
    assert kyc is not None
    assert kyc.aadhaar_number_masked == "XXXX-XXXX-1234"


async def test_aadhaar_callback_never_stores_full_number(db):
    customer = await _make_customer(db, email="nofull@test.com")

    await kyc_service.process_aadhaar_callback(
        customer_id=customer.id, aadhaar_data=_AADHAAR_DATA,
        request_id="req-2", db=db,
    )

    rows = (await db.execute(text("SELECT * FROM customer_kyc"))).fetchall()
    assert rows, "expected a customer_kyc row"
    for row in rows:
        for value in row:
            assert "123412341234" not in str(value), "full Aadhaar leaked into the DB"


async def test_aadhaar_callback_is_idempotent(db):
    customer = await _make_customer(db, email="idem@test.com")

    # First call creates the KYC row
    await kyc_service.process_aadhaar_callback(
        customer_id=customer.id, aadhaar_data=_AADHAAR_DATA, request_id="r1", db=db
    )
    # Second call with the same customer must NOT create a duplicate
    await kyc_service.process_aadhaar_callback(
        customer_id=customer.id, aadhaar_data=_AADHAAR_DATA, request_id="r2", db=db
    )

    count = (await db.execute(
        text("SELECT COUNT(*) FROM customer_kyc WHERE customer_id = :cid"),
        {"cid": customer.id},
    )).scalar()
    assert count == 1


async def test_aadhaar_callback_duplicate_aadhaar_fails_kyc(db):
    first = await _make_customer(db, email="first@test.com")
    second = await _make_customer(db, email="second@test.com")

    # First customer verifies with this Aadhaar
    await kyc_service.process_aadhaar_callback(
        customer_id=first.id, aadhaar_data=_AADHAAR_DATA, request_id="r1", db=db
    )
    # Second customer presents the SAME Aadhaar number
    await kyc_service.process_aadhaar_callback(
        customer_id=second.id, aadhaar_data=_AADHAAR_DATA, request_id="r2", db=db
    )

    # Second customer must NOT get a KYC row; their kyc_status becomes 'failed'
    second_kyc = await kyc_repo.get_customer_kyc(db, second.id)
    assert second_kyc is None
    refreshed = await db.get(User, second.id)
    await db.refresh(refreshed)
    assert refreshed.kyc_status == "failed"
