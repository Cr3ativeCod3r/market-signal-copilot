"""Idempotent, append-only writer for price bars (DDIA ch. 8, 12, 13).

- Rerunning the same fetch inserts nothing: a bar is written only if it
  differs from the latest version we already know for
  (instrument, date, source).
- A provider revision (e.g. a corrected close) is a *new row* with a
  later ``known_at``. History is never updated in place.
- ``known_at`` is assigned by the database, one clock for everything.
"""

from collections.abc import Mapping, Sequence
from dataclasses import asdict, dataclass
from datetime import date
from typing import Any

from sqlalchemy import and_, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from copilot.domain.calendar import NyseCalendar
from copilot.infra.tables import price_bars, provider_payloads, quarantine
from copilot.ingestion.validation import Rejected, validate_bars
from copilot.ports.market_data import DailyBar, FetchResult

_VALUE_FIELDS = ("open", "high", "low", "close", "adj_close", "volume")


@dataclass(frozen=True, slots=True)
class WriteReport:
    inserted: int = 0
    revised: int = 0
    unchanged: int = 0
    quarantined: int = 0


def _values(bar: DailyBar) -> tuple[float | int | None, ...]:
    return tuple(
        round(v, 6) if isinstance(v, float) else v for v in (getattr(bar, f) for f in _VALUE_FIELDS)
    )


def _db_values(row: Sequence[Any]) -> tuple[float | int | None, ...]:
    """Normalise DB numerics (Decimal) to the same shape as ``_values``."""
    return tuple(
        v if v is None or f == "volume" else float(v)
        for f, v in zip(_VALUE_FIELDS, row, strict=True)
    )


class BarWriter:
    def __init__(self, session: AsyncSession, calendar: NyseCalendar) -> None:
        self._session = session
        self._calendar = calendar

    async def _latest(
        self, instrument_id: int, source: str, dates: list[date]
    ) -> dict[date, tuple[float | int | None, ...]]:
        newest = (
            select(price_bars.c.bar_date, func.max(price_bars.c.known_at).label("known_at"))
            .where(
                price_bars.c.instrument_id == instrument_id,
                price_bars.c.source == source,
                price_bars.c.bar_date.in_(dates),
            )
            .group_by(price_bars.c.bar_date)
            .subquery()
        )
        rows = await self._session.execute(
            select(price_bars.c.bar_date, *(price_bars.c[f] for f in _VALUE_FIELDS)).join(
                newest,
                and_(
                    price_bars.c.bar_date == newest.c.bar_date,
                    price_bars.c.known_at == newest.c.known_at,
                    price_bars.c.instrument_id == instrument_id,
                    price_bars.c.source == source,
                ),
            )
        )
        return {
            r[0]: tuple(
                float(v) if f != "volume" and v is not None else v
                for f, v in zip(_VALUE_FIELDS, r[1:], strict=True)
            )
            for r in rows
        }

    async def write(
        self,
        result: FetchResult,
        instrument_ids: Mapping[str, int],
        today: date,
        *,
        payload_id: int | None = None,
    ) -> WriteReport:
        """Validate and append ``result``. Pass ``payload_id`` to reuse a stored payload."""
        valid, rejected = validate_bars(result.bars, self._calendar, today)
        by_symbol: dict[str, list[DailyBar]] = {}
        for bar in valid:
            by_symbol.setdefault(bar.symbol, []).append(bar)

        to_insert: list[DailyBar] = []
        revised = unchanged = 0
        for symbol, bars in by_symbol.items():
            known = await self._latest(
                instrument_ids[symbol], result.source, [b.bar_date for b in bars]
            )
            for bar in bars:
                previous = known.get(bar.bar_date)
                if previous == _values(bar):
                    unchanged += 1
                    continue
                revised += previous is not None
                to_insert.append(bar)

        if not to_insert and not rejected:
            return WriteReport(unchanged=unchanged)

        payload_id = payload_id or await self._store_payload(result)
        await self._insert(result, payload_id, instrument_ids, to_insert, rejected)
        return WriteReport(
            inserted=len(to_insert) - revised,
            revised=revised,
            unchanged=unchanged,
            quarantined=len(rejected),
        )

    async def _store_payload(self, result: FetchResult) -> int:
        stored: int = (
            await self._session.execute(
                provider_payloads.insert()
                .values(
                    source=result.source,
                    endpoint=result.endpoint,
                    request_params=result.request_params,
                    payload=result.payload,
                    parser_version=result.parser_version,
                )
                .returning(provider_payloads.c.id)
            )
        ).scalar_one()
        return stored

    async def _insert(
        self,
        result: FetchResult,
        payload_id: int,
        instrument_ids: Mapping[str, int],
        to_insert: list[DailyBar],
        rejected: list[Rejected],
    ) -> None:
        if to_insert:
            await self._session.execute(
                price_bars.insert(),
                [
                    {
                        "instrument_id": instrument_ids[b.symbol],
                        "bar_date": b.bar_date,
                        **{f: getattr(b, f) for f in _VALUE_FIELDS},
                        "source": result.source,
                        "payload_id": payload_id,
                    }
                    for b in to_insert
                ],
            )
        if rejected:
            await self._session.execute(
                quarantine.insert(),
                [
                    {
                        "source": result.source,
                        "kind": "price_bar",
                        "record": {
                            **{
                                k: None if isinstance(v, float) and v != v else v  # NaN -> null
                                for k, v in asdict(r.bar).items()
                            },
                            "bar_date": r.bar.bar_date.isoformat(),
                        },
                        "reason": r.reason,
                        "payload_id": payload_id,
                    }
                    for r in rejected
                ],
            )
