"""Characterization tests for KYC service logic (SPECS §6.2, §6.3)."""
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
