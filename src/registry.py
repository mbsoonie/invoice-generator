"""Zefix (Swiss Central Business Names Index) lookup for counterpart verification.

Looks a company up by UID and compares the registry's legal name/address against
the contract-extracted counterpart details, so a stale legal name or wrong address
is flagged before an invoice goes out.
"""

import json
import re
from pathlib import Path

import httpx

ZEFIX_BASE = "https://www.zefix.admin.ch/ZefixPublicREST/api/v1"


class RegistryError(RuntimeError):
    pass


def normalize_uid(uid: str) -> str:
    """Strip formatting for the API call: 'CHE-332.605.479' -> 'CHE332605479'."""
    return re.sub(r"[^A-Za-z0-9]", "", uid or "").upper()


def is_valid_uid(uid: str) -> bool:
    return bool(re.fullmatch(r"CHE\d{9}", normalize_uid(uid)))


def _load_cache(cache_path: Path) -> dict:
    if not cache_path.exists():
        return {}
    with open(cache_path, "r", encoding="utf-8") as f:
        return json.load(f)


def _save_cache(cache_path: Path, cache: dict) -> None:
    cache_path.parent.mkdir(parents=True, exist_ok=True)
    with open(cache_path, "w", encoding="utf-8") as f:
        json.dump(cache, f, indent=2, ensure_ascii=False)


def lookup_company(uid: str, username: str, password: str, cache_path: Path) -> dict | None:
    """Look up a Swiss company by UID via the Zefix public REST API.

    Returns the Zefix company record, or None if no company exists for this UID.
    Raises RegistryError on network/auth failure. Results are cached on disk
    (keyed by normalized UID) so repeat counterparts don't re-hit the API.
    """
    key = normalize_uid(uid)
    cache = _load_cache(cache_path)
    if key in cache:
        return cache[key]

    try:
        response = httpx.get(
            f"{ZEFIX_BASE}/company/uid/{key}",
            auth=(username, password),
            timeout=15,
        )
    except httpx.HTTPError as e:
        raise RegistryError(f"Could not reach the Zefix API: {e}") from e

    if response.status_code == 404:
        cache[key] = None
        _save_cache(cache_path, cache)
        return None
    if response.status_code == 401:
        raise RegistryError(
            "Zefix API rejected the credentials (401) — check ZEFIX_USERNAME/ZEFIX_PASSWORD in .env."
        )
    try:
        response.raise_for_status()
    except httpx.HTTPStatusError as e:
        raise RegistryError(f"Zefix API error: {e}") from e

    data = response.json()
    result = data[0] if data else None
    cache[key] = result
    _save_cache(cache_path, cache)
    return result


def _normalize_text(value: str) -> str:
    return re.sub(r"\s+", " ", (value or "")).strip().lower()


def compare_to_contract(company: dict, contract_legal_name: str, contract_address: str) -> dict:
    """Compare a Zefix record against the contract-extracted counterpart details.

    Address comparison is a loose "does the registry town/street show up in the
    contract address block" check, since Zefix and contract formatting differ.
    """
    registry_name = company.get("name", "")
    addr = company.get("address") or {}
    town = addr.get("town") or addr.get("city")
    street = addr.get("street")
    zip_code = addr.get("swissZipCode") or addr.get("zipCode")
    registry_address = ", ".join(str(p) for p in [street, addr.get("houseNumber"), zip_code, town] if p)

    contract_addr_norm = _normalize_text(contract_address)
    name_match = _normalize_text(registry_name) == _normalize_text(contract_legal_name)
    address_match = bool(town or street) and all(
        _normalize_text(part) in contract_addr_norm for part in [town, street] if part
    )

    return {
        "registry_name": registry_name,
        "registry_address": registry_address,
        "registry_status": company.get("status"),
        "registry_canton": " ".join(filter(None, [company.get("canton"), f"({company['legalSeat']})" if company.get("legalSeat") else None])),
        "name_match": name_match,
        "address_match": address_match,
        "raw": company,
    }
