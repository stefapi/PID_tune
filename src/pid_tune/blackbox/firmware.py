"""Blackbox profiles. Only reviewed builds opt into the Betaflight 4.x mappings."""

BF4_REVISIONS = {
    "Betaflight 4.3.1 (8d4f005)": "4.3.x",
    "Betaflight 4.5.1 (77d01ba3b)": "4.5.x",
}
BF4 = frozenset(BF4_REVISIONS.values())
ADVISOR_FAMILIES = BF4 | {"2025.12.x"}


def revision_key(firmware):
    return " ".join((firmware or "").split()[:3])


def advisor_supported(session):
    family = session.get("family")
    if family in BF4:
        return BF4_REVISIONS.get(revision_key(session.get("firmware"))) == family
    return family == "2025.12.x"
