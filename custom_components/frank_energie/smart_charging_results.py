"""Smart Charging results: savings, bonus and grid-congestion compensation.

Frank Energie reports these account-wide totals through the ``EnodeSessions``
query, which python-frank-energie does not wrap yet. Until it does, this module
sends that one read-only query through the client's query method.
"""

# smart_charging_results.py
from __future__ import annotations

from dataclasses import dataclass
import logging
import math

from python_frank_energie import FrankEnergie
from python_frank_energie.frank_energie import FrankEnergieQuery


_LOGGER = logging.getLogger(__name__)

SMART_CHARGING_RESULTS_QUERY = FrankEnergieQuery(
    """
    query EnodeSessions {
      enodeSessions {
        totalChargedEnergy
        totalSavings
        totalSmartChargingBonus
        totalCongestionCompensation {
          amount
          isProvisional
        }
      }
    }
    """,
    "EnodeSessions",
)


@dataclass(frozen=True, slots=True)
class SmartChargingResults:
    """Account-wide Smart Charging totals over all charging sessions.

    ``congestion_compensation_provisional`` is True until Frank Energie has
    settled the month the compensation was earned in.
    """

    charged_energy: float | None
    savings: float | None
    smart_charging_bonus: float | None
    congestion_compensation: float | None
    congestion_compensation_provisional: bool | None


def _number(value: object) -> float | None:
    """Return a finite float, or None for missing or invalid values."""
    if isinstance(value, bool) or not isinstance(value, int | float):
        return None
    return float(value) if math.isfinite(value) else None


def parse_smart_charging_results(payload: object) -> SmartChargingResults | None:
    """Parse the ``enodeSessions`` object; None when it is absent or malformed."""
    if not isinstance(payload, dict):
        return None
    compensation = payload.get("totalCongestionCompensation")
    if not isinstance(compensation, dict):
        compensation = {}
    provisional = compensation.get("isProvisional")
    return SmartChargingResults(
        charged_energy=_number(payload.get("totalChargedEnergy")),
        savings=_number(payload.get("totalSavings")),
        smart_charging_bonus=_number(payload.get("totalSmartChargingBonus")),
        congestion_compensation=_number(compensation.get("amount")),
        congestion_compensation_provisional=(
            provisional if isinstance(provisional, bool) else None
        ),
    )


async def async_fetch_smart_charging_results(
    api: FrankEnergie,
) -> SmartChargingResults | None:
    """Fetch the Smart Charging totals for the signed-in account.

    Raises:
        FrankEnergieException: If the request fails; callers keep old data.
    """
    response = await api._query(SMART_CHARGING_RESULTS_QUERY)  # noqa: SLF001
    data = response.get("data") if isinstance(response, dict) else None
    sessions = data.get("enodeSessions") if isinstance(data, dict) else None
    results = parse_smart_charging_results(sessions)
    if results is None:
        _LOGGER.debug("No Smart Charging results in the EnodeSessions response")
    return results
