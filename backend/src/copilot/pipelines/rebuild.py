"""Drop and rebuild derived data from raw, offline (DDIA ch. 1, ch. 11).

Raw is the system of record; derived tables are a cache of computations
over it. Fixing a feature bug means changing the code and running this,
never re-downloading data: the rebuild reads only our database. The
digest before and after shows whether the rebuilt data is identical.
"""

from collections.abc import Sequence
from dataclasses import dataclass
from datetime import date, datetime

from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from copilot.domain.calendar import NyseCalendar
from copilot.pipelines.features import FeatureBuildReport, FeatureInputs, build_features
from copilot.repositories.features import FeatureStore
from copilot.repositories.instruments import InstrumentRepository


@dataclass(frozen=True, slots=True)
class RebuildReport:
    deleted: int
    features: FeatureBuildReport
    digest_before: str
    digest_after: str

    @property
    def identical(self) -> bool:
        return self.digest_before == self.digest_after


async def rebuild_derived(
    sessions: async_sessionmaker[AsyncSession],
    calendar: NyseCalendar,
    inputs: FeatureInputs,
    symbols: Sequence[str],
    start: date,
    end: date,
    knowledge_cutoff: datetime,
) -> RebuildReport:
    """Rebuild features of ``symbols`` over ``[start, end]``; other rows are untouched."""
    async with sessions() as s, s.begin():
        ids = await InstrumentRepository(s).ids_by_symbol()
        scope = sorted(ids[x] for x in symbols if x in ids)
        store = FeatureStore(s)
        before = await store.digest(scope, start, end)
        deleted = await store.delete_range(scope, start, end)
    report = await build_features(sessions, calendar, inputs, symbols, start, end, knowledge_cutoff)
    async with sessions() as s:
        after = await FeatureStore(s).digest(scope, start, end)
    return RebuildReport(deleted, report, before, after)
