"""Blackbox profiles. Only reviewed builds opt into the Betaflight 4.x mappings."""

TRYP_REVISION = "Betaflight 2026.12.0 (TRYPSIM TrypFC) SIMULATOR"
TRYP = "tryp-2026.12.0-v3"


def tryp_stride(headers: dict[str, str]) -> int | None:
    """TRYP v3 writes absolute FC ticks in I frames but predicts P counters by +1."""
    expected = {
        "Firmware revision": TRYP_REVISION,
        "Board information": "TRYP SIMULATOR",
        "tryp_bf_version": "3",
        "I interval": "32",
        "frameIntervalI": "32",
        "P interval": "1/1",
        "frameIntervalPNum": "1",
        "frameIntervalPDenom": "16",
    }
    if any(headers.get(k) != v for k, v in expected.items()):
        return None
    if not headers.get("Field P predictor", "").startswith("6,"):
        return None
    return int(headers["frameIntervalPDenom"])


BF4_REVISIONS = {
    "Betaflight 4.3.1 (8d4f005)": "4.3.x",
    "Betaflight 4.5.1 (77d01ba3b)": "4.5.x",
}
BF4 = frozenset(BF4_REVISIONS.values())
ADVISOR_FAMILIES = BF4 | {"2025.12.x", TRYP}


def revision_key(firmware):
    return " ".join((firmware or "").split()[:3])


def advisor_supported(session):
    family = session.get("family")
    if family == TRYP:
        return session.get("firmware") == TRYP_REVISION
    if family in BF4:
        return BF4_REVISIONS.get(revision_key(session.get("firmware"))) == family
    return family == "2025.12.x"
