"""The location providers available, one per country.

Each provider needs an author-approved data source, licence and privacy review before it
is added here. A country missing from this table falls back to the user naming the
authority (``resolve.resolve_address``).
"""

from __future__ import annotations

from functools import cache

from plancheck.jurisdiction.census import CensusGeocoder
from plancheck.jurisdiction.resolve import LocationProvider


@cache
def _census() -> CensusGeocoder:
    # One shared instance, so its answer cache lasts for the life of the process.
    return CensusGeocoder()


def default_providers() -> dict[str, LocationProvider]:
    return {"US": _census()}
