"""SEC EDGAR submissions API (official, free, no key).

Docs: https://www.sec.gov/edgar/sec-api-documentation. The SEC allows up
to 10 requests/second and requires a User-Agent with contact details.
"""

from datetime import datetime
from typing import Any

import httpx

from copilot.infra.http import get_json, make_client
from copilot.ports.errors import ProviderDataInvalid
from copilot.ports.filings import CorporateEvent

EVENT_FORMS = frozenset({"8-K", "8-K/A"})


def parse_submissions(symbol: str, cik: int, payload: Any) -> list[CorporateEvent]:
    try:
        recent = payload["filings"]["recent"]
        rows = zip(
            recent["accessionNumber"],
            recent["form"],
            recent["items"],
            recent["acceptanceDateTime"],
            recent["primaryDocument"],
            strict=True,
        )
        return [
            CorporateEvent(
                accession=accession,
                symbol=symbol,
                form=form,
                items=tuple(i for i in items.split(",") if i),
                filed_at=datetime.fromisoformat(accepted.replace("Z", "+00:00")),
                url=(
                    f"https://www.sec.gov/Archives/edgar/data/{cik}/"
                    f"{accession.replace('-', '')}/{document}"
                ),
            )
            for accession, form, items, accepted, document in rows
            if form in EVENT_FORMS
        ]
    except (KeyError, TypeError, ValueError) as exc:
        raise ProviderDataInvalid("sec_edgar", f"unexpected submissions format: {exc!r}") from exc


class SecEdgarProvider:
    name = "sec_edgar"

    def __init__(self, user_agent: str, client: httpx.AsyncClient | None = None) -> None:
        self._client = client or make_client(
            "https://data.sec.gov", headers={"User-Agent": user_agent}
        )

    async def recent_8k(self, symbol: str, cik: int) -> list[CorporateEvent]:
        payload = await get_json(self._client, self.name, f"/submissions/CIK{cik:010d}.json")
        return parse_submissions(symbol, cik, payload)
