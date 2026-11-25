import json
from datetime import UTC, datetime
from pathlib import Path

import httpx
import pytest
import respx

from copilot.adapters.sec_edgar import SecEdgarProvider, parse_submissions
from copilot.ports.errors import ProviderDataInvalid

FIXTURE = json.loads((Path(__file__).parents[1] / "fixtures/sec/submissions.json").read_text())


@respx.mock
async def test_returns_only_8k_events_with_user_agent() -> None:
    route = respx.get("https://data.sec.gov/submissions/CIK0000320193.json").mock(
        return_value=httpx.Response(200, json=FIXTURE)
    )

    events = await SecEdgarProvider("copilot-test (ops@example.com)").recent_8k("AAPL", 320193)

    assert route.calls.last.request.headers["User-Agent"] == "copilot-test (ops@example.com)"
    assert [e.items for e in events] == [("2.02", "9.01"), ("5.02",)]
    assert events[0].filed_at == datetime(2025, 1, 30, 16, 30, 12, tzinfo=UTC)
    assert events[0].url.endswith("/320193/000032019325000008/ex991.htm")


def test_unexpected_format_is_invalid() -> None:
    with pytest.raises(ProviderDataInvalid):
        parse_submissions("AAPL", 1, {"filings": {}})
