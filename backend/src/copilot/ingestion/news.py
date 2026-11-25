"""Normalise, deduplicate and store news (append-only, idempotent).

The same story arrives from several providers and reruns with small
differences (tracking parameters, trailing slashes, case). Two articles
are the same story when their canonical URL matches, or when their
normalised titles match within a day. A duplicate is not stored again;
its ticker mentions are merged into the existing row.
"""

import hashlib
import re
from collections.abc import Mapping
from dataclasses import dataclass
from datetime import timedelta
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit

from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from copilot.infra.tables import news_articles, news_mentions, provider_payloads
from copilot.ports.news import NewsArticle, NewsFetchResult

_TRACKING = re.compile(r"^(utm_|fbclid$|gclid$|mc_|ref$|cmpid$)")
_NON_WORD = re.compile(r"[^a-z0-9]+")


def canonical_url(url: str) -> str:
    parts = urlsplit(url.strip())
    query = [(k, v) for k, v in parse_qsl(parts.query) if not _TRACKING.match(k.lower())]
    path = parts.path.rstrip("/") or "/"
    return urlunsplit(
        ("https", parts.netloc.lower().removeprefix("www."), path, urlencode(query), "")
    )


def url_hash(url: str) -> str:
    return hashlib.sha256(canonical_url(url).encode()).hexdigest()


def title_key(title: str) -> str:
    return _NON_WORD.sub(" ", title.lower()).strip()


@dataclass(frozen=True, slots=True)
class NewsWriteReport:
    inserted: int = 0
    duplicates: int = 0


class NewsWriter:
    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    async def _existing_id(self, article: NewsArticle) -> int | None:
        window = timedelta(days=1)
        stmt = select(news_articles.c.id).where(
            (news_articles.c.url_hash == url_hash(article.url))
            | (
                (news_articles.c.title_key == title_key(article.title))
                & news_articles.c.published_at.between(
                    article.published_at - window, article.published_at + window
                )
            )
        )
        return (await self._session.execute(stmt.limit(1))).scalar_one_or_none()

    async def write(
        self, result: NewsFetchResult, instrument_ids: Mapping[str, int]
    ) -> NewsWriteReport:
        payload_id: int | None = None
        inserted = duplicates = 0
        for article in result.articles:
            article_id = await self._existing_id(article)
            if article_id is None:
                if payload_id is None:
                    payload_id = await self._store_payload(result)
                article_id = (
                    await self._session.execute(
                        insert(news_articles)
                        .values(
                            url_hash=url_hash(article.url),
                            title_key=title_key(article.title),
                            url=article.url,
                            title=article.title,
                            summary=article.summary,
                            publisher=article.publisher,
                            published_at=article.published_at,
                            source=result.source,
                            payload_id=payload_id,
                        )
                        .returning(news_articles.c.id)
                    )
                ).scalar_one()
                inserted += 1
            else:
                duplicates += 1
            mentions = [
                {"article_id": article_id, "instrument_id": instrument_ids[s]}
                for s in article.symbols
                if s in instrument_ids
            ]
            if mentions:
                await self._session.execute(
                    insert(news_mentions).values(mentions).on_conflict_do_nothing()
                )
        return NewsWriteReport(inserted=inserted, duplicates=duplicates)

    async def _store_payload(self, result: NewsFetchResult) -> int:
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
