"""
Surepass DigiLocker API client — MOD-006.

Wraps Aadhaar OTP, RC fetch, and DL verify API calls.
BR-KYC-009: 10s timeout → 503 SERVICE_UNAVAILABLE.
ARCH-012: Full Aadhaar number NEVER logged or stored.
"""

from __future__ import annotations

import httpx
from app.config import settings


class SurepassNotFoundError(Exception):
    """RC or DL not found in DigiLocker."""


class SurepassServiceError(Exception):
    """Surepass API returned a non-2xx error or timed out."""


_TIMEOUT = httpx.Timeout(10.0)  # BR-KYC-009: 10s hard timeout


def _headers() -> dict[str, str]:
    return {
        "Authorization": f"Bearer {settings.SUREPASS_API_KEY}",
        "Content-Type": "application/json",
    }


# ── Aadhaar KYC (DigiLocker consent URL) ──────────────────────────────


async def initiate_aadhaar_kyc(
    customer_id: int,
    callback_url: str,
) -> dict:
    """Initiate DigiLocker Aadhaar verification.

    Returns:
        { "consent_url": "https://...", "session_id": "..." }

    Raises:
        SurepassServiceError on timeout or API failure.
    """
    try:
        async with httpx.AsyncClient(timeout=_TIMEOUT) as client:
            resp = await client.post(
                f"{settings.SUREPASS_BASE_URL}/aadhaar-v2/generate-otp",
                headers=_headers(),
                json={
                    "customer_id": str(customer_id),
                    "callback_url": callback_url,
                },
            )
    except httpx.TimeoutException:
        raise SurepassServiceError("Surepass Aadhaar API timed out (>10s)")
    except httpx.RequestError as exc:
        raise SurepassServiceError(f"Surepass Aadhaar API unreachable: {exc}")

    if resp.status_code == 404:
        raise SurepassNotFoundError("Aadhaar record not found")
    if resp.status_code >= 400:
        raise SurepassServiceError(
            f"Surepass Aadhaar API returned {resp.status_code}"
        )

    data = resp.json().get("data", resp.json())
    return {
        "consent_url": data.get("consent_url", ""),
        "session_id": data.get("client_id", data.get("session_id", "")),
    }


# ── Driver Aadhaar KYC (same flow, different callback path) ──────────


async def initiate_driver_aadhaar_kyc(
    driver_id: int,
    callback_url: str,
) -> dict:
    """Initiate DigiLocker Aadhaar verification for a driver.

    Same API call, different callback_url + state parameter.
    Returns: { "consent_url": "...", "session_id": "..." }
    """
    try:
        async with httpx.AsyncClient(timeout=_TIMEOUT) as client:
            resp = await client.post(
                f"{settings.SUREPASS_BASE_URL}/aadhaar-v2/generate-otp",
                headers=_headers(),
                json={
                    "driver_id": str(driver_id),
                    "callback_url": callback_url,
                },
            )
    except httpx.TimeoutException:
        raise SurepassServiceError("Surepass Aadhaar API timed out (>10s)")
    except httpx.RequestError as exc:
        raise SurepassServiceError(f"Surepass Aadhaar API unreachable: {exc}")

    if resp.status_code >= 400:
        raise SurepassServiceError(
            f"Surepass Aadhaar API returned {resp.status_code}"
        )

    data = resp.json().get("data", resp.json())
    return {
        "consent_url": data.get("consent_url", ""),
        "session_id": data.get("client_id", data.get("session_id", "")),
    }


# ── Vehicle RC Fetch (synchronous call — no webhook) ──────────────────


async def get_rc_full(registration_number: str) -> dict:
    """Fetch full RC details from Surepass.

    BR-VEH-002: All vehicle fields auto-populated from this response.
    BR-VEH-004: RC owner name included for fuzzy matching.

    Returns dict with keys:
        owner_name, make, model, year_of_manufacture, fuel_type,
        vehicle_class, rc_expiry_date, registration_number

    Raises:
        SurepassNotFoundError — RC not found in DigiLocker.
        SurepassServiceError  — API timeout or error.
    """
    try:
        async with httpx.AsyncClient(timeout=_TIMEOUT) as client:
            resp = await client.post(
                f"{settings.SUREPASS_BASE_URL}/rc/rc-full",
                headers=_headers(),
                json={"id_number": registration_number},
            )
    except httpx.TimeoutException:
        raise SurepassServiceError("Surepass RC API timed out (>10s)")
    except httpx.RequestError as exc:
        raise SurepassServiceError(f"Surepass RC API unreachable: {exc}")

    if resp.status_code == 404 or resp.json().get("status_code") == 422:
        raise SurepassNotFoundError("Vehicle RC not found in DigiLocker")
    if resp.status_code >= 400:
        raise SurepassServiceError(
            f"Surepass RC API returned {resp.status_code}"
        )

    data = resp.json().get("data", resp.json())
    return {
        "owner_name": data.get("owner_name", ""),
        "make": data.get("maker_description", data.get("make", "")),
        "model": data.get("maker_model", data.get("model", "")),
        "year_of_manufacture": int(
            data.get("manufacturing_date", "2020")[:4]
        ),
        "fuel_type": data.get("fuel_type", "petrol"),
        "vehicle_class": data.get("vehicle_class_description", "LMV"),
        "rc_expiry_date": data.get("fit_up_to", data.get("rc_expiry_date")),
        "registration_number": data.get(
            "registration_number", registration_number
        ),
    }


# ── Driving Licence Verification ──────────────────────────────────────


async def verify_driving_licence(dl_number: str) -> dict:
    """Verify a driving licence via Surepass DL API.

    BR-DKYC-006: DL verified via Surepass DL API.
    BR-DKYC-007: DL valid_until must not be expired.
    BR-DKYC-008: dl_vehicle_classes from response stored in DriverKYC.

    Returns dict with keys:
        dl_number, name, valid_until, vehicle_classes, date_of_birth

    Raises:
        SurepassNotFoundError — DL not found.
        SurepassServiceError  — API timeout or error.
    """
    try:
        async with httpx.AsyncClient(timeout=_TIMEOUT) as client:
            resp = await client.post(
                f"{settings.SUREPASS_BASE_URL}/driving-license/driving-license",
                headers=_headers(),
                json={"id_number": dl_number},
            )
    except httpx.TimeoutException:
        raise SurepassServiceError("Surepass DL API timed out (>10s)")
    except httpx.RequestError as exc:
        raise SurepassServiceError(f"Surepass DL API unreachable: {exc}")

    if resp.status_code == 404 or resp.json().get("status_code") == 422:
        raise SurepassNotFoundError("Driving licence not found")
    if resp.status_code >= 400:
        raise SurepassServiceError(
            f"Surepass DL API returned {resp.status_code}"
        )

    data = resp.json().get("data", resp.json())

    # Extract vehicle classes from the nested structure
    vehicle_classes = []
    cov_details = data.get("cov_details", [])
    if isinstance(cov_details, list):
        vehicle_classes = [
            item.get("cov", "") for item in cov_details if item.get("cov")
        ]
    elif isinstance(cov_details, str):
        vehicle_classes = [cov_details]

    return {
        "dl_number": data.get("dl_number", dl_number),
        "name": data.get("name", ""),
        "valid_until": data.get("non_transport_validity", data.get("validity", "")),
        "vehicle_classes": vehicle_classes,
        "date_of_birth": data.get("date_of_birth", ""),
    }
