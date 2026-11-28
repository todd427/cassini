"""Safe untrusted XML parsing and RSS/Atom normalisation into canonical JSON entries."""

from __future__ import annotations

import calendar
import hashlib
import json
import re
from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Any
from uuid import uuid4

import defusedxml.ElementTree as DefusedET
import feedparser
from defusedxml import DefusedXmlException
from pydantic import ValidationError

from .fetcher import FetchedFeed
from .models import GeoJSONGeometry, NormalisedEntry
from .security import sanitise_article_url, sanitise_text

_FORBIDDEN_XML_RE = re.compile(rb"<!\s*(DOCTYPE|ENTITY)\b", re.IGNORECASE)


class MalformedFeedError(ValueError):
    """Raised when retrieved bytes are unsafe XML or not a valid RSS/Atom feed."""


@dataclass(frozen=True)
class ParsedFeed:
    """Normalised entries extracted from a retrieved RSS or Atom feed."""

    source_url: str
    source_name: str | None
    feed_format: str
    retrieved_at: datetime
    entries: list[NormalisedEntry]


def _assert_safe_xml(raw_bytes: bytes) -> None:
    """Reject DTDs, entity declarations (XXE/billion laughs), non-XML, and malformed XML."""
    if not raw_bytes or not raw_bytes.strip():
        raise MalformedFeedError("Feed response body is empty")

    if _FORBIDDEN_XML_RE.search(raw_bytes):
        raise MalformedFeedError("XML DOCTYPE and ENTITY declarations are not permitted")

    stripped = raw_bytes.lstrip(b"\xef\xbb\xbf \t\r\n")
    if not stripped.startswith(b"<"):
        raise MalformedFeedError("Feed payload is not valid XML")

    try:
        root = DefusedET.fromstring(raw_bytes)
    except (DefusedXmlException, Exception) as exc:
        raise MalformedFeedError(f"Malformed or unsafe XML feed: {exc}") from exc

    # Strip namespace prefix to inspect root element tag
    tag = root.tag.split("}", 1)[-1].lower()
    if tag not in {"rss", "feed", "rdf"}:
        raise MalformedFeedError(f"XML document root <{tag}> is not an RSS or Atom feed")


def _extract_utc_timestamp(entry: Any) -> datetime | None:
    """Parse RSS/Atom publication timestamp to UTC, or return None if absent (never invented)."""
    struct_time = entry.get("published_parsed") or entry.get("updated_parsed")
    if struct_time is None:
        return None
    try:
        epoch_seconds = calendar.timegm(struct_time)
        return datetime.fromtimestamp(epoch_seconds, tz=timezone.utc)
    except (OverflowError, OSError, TypeError, ValueError):
        return None


def _extract_description(entry: Any) -> str | None:
    raw_desc = entry.get("summary") or entry.get("description")
    if not raw_desc:
        content_list = entry.get("content")
        if isinstance(content_list, list) and content_list:
            first = content_list[0]
            if isinstance(first, dict):
                raw_desc = first.get("value")
    return sanitise_text(raw_desc)


def _extract_category(entry: Any) -> tuple[str | None, list[str]]:
    tags_raw = entry.get("tags") or []
    cleaned_tags: list[str] = []
    for tag in tags_raw:
        if isinstance(tag, dict):
            term = sanitise_text(tag.get("term") or tag.get("label"), max_length=128)
            if term and term not in cleaned_tags:
                cleaned_tags.append(term)
    if cleaned_tags:
        return cleaned_tags[0], cleaned_tags

    direct = sanitise_text(entry.get("category"), max_length=128)
    if direct:
        return direct, [direct]
    return None, []


def _parse_lat_lon_pairs(raw: str) -> list[list[float]] | None:
    tokens = raw.strip().split()
    if len(tokens) < 2 or len(tokens) % 2 != 0:
        return None
    coords: list[list[float]] = []
    try:
        for idx in range(0, len(tokens), 2):
            lat = float(tokens[idx])
            lon = float(tokens[idx + 1])
            coords.append([lon, lat])
    except ValueError:
        return None
    return coords


def _extract_geometry(entry: Any) -> GeoJSONGeometry | None:
    """Extract GeoJSON geometry ONLY when explicitly provided in GeoRSS or W3C Geo fields.

    Never invents or guesses geographic coordinates.
    """
    candidate: dict[str, Any] | None = None

    # 1. feedparser's GeoRSS `where` object (already GeoJSON-like when present)
    where = entry.get("where")
    if isinstance(where, dict) and where.get("type") and where.get("coordinates") is not None:
        candidate = {"type": where["type"], "coordinates": where["coordinates"]}

    # 2. GeoRSS Simple: georss:point ("lat lon")
    if candidate is None and entry.get("georss_point"):
        pairs = _parse_lat_lon_pairs(str(entry["georss_point"]))
        if pairs and len(pairs) == 1:
            candidate = {"type": "Point", "coordinates": pairs[0]}

    # 3. GeoRSS Simple: georss:line ("lat1 lon1 lat2 lon2 ...")
    if candidate is None and entry.get("georss_line"):
        pairs = _parse_lat_lon_pairs(str(entry["georss_line"]))
        if pairs and len(pairs) >= 2:
            candidate = {"type": "LineString", "coordinates": pairs}

    # 4. GeoRSS Simple: georss:polygon ("lat1 lon1 lat2 lon2 ...")
    if candidate is None and entry.get("georss_polygon"):
        pairs = _parse_lat_lon_pairs(str(entry["georss_polygon"]))
        if pairs and len(pairs) >= 4:
            if pairs[0] != pairs[-1]:
                pairs.append(pairs[0])
            candidate = {"type": "Polygon", "coordinates": [pairs]}

    # 5. W3C Basic Geo: geo:lat + geo:long
    if candidate is None and entry.get("geo_lat") is not None and entry.get("geo_long") is not None:
        try:
            lat = float(entry["geo_lat"])
            lon = float(entry["geo_long"])
            candidate = {"type": "Point", "coordinates": [lon, lat]}
        except (TypeError, ValueError):
            candidate = None

    if candidate is None:
        return None

    try:
        return GeoJSONGeometry.model_validate(candidate)
    except ValidationError:
        return None


def _compute_content_sha256(
    *,
    source_url: str,
    external_id: str | None,
    title: str | None,
    description: str | None,
    article_url: str | None,
    published_at: datetime | None,
) -> str:
    canonical = json.dumps(
        {
            "source_url": source_url,
            "external_id": external_id,
            "title": title,
            "description": description,
            "article_url": article_url,
            "published_at": published_at.isoformat() if published_at else None,
        },
        sort_keys=True,
        separators=(",", ":"),
        ensure_ascii=False,
    ).encode("utf-8")
    return hashlib.sha256(canonical).hexdigest()


def parse_feed(fetched: FetchedFeed, source_name_override: str | None = None) -> ParsedFeed:
    """Safely validate and parse fetched RSS/Atom bytes into normalised entries."""
    _assert_safe_xml(fetched.content)

    parsed = feedparser.parse(fetched.content)
    version = (parsed.get("version") or "").lower()
    if version.startswith("atom"):
        feed_format = "atom"
    elif version.startswith("rss") or version.startswith("cdf"):
        feed_format = "rss"
    else:
        raise MalformedFeedError("Document could not be recognised as a valid RSS or Atom feed")

    if parsed.get("bozo") and not parsed.get("entries"):
        bozo_exc = parsed.get("bozo_exception")
        raise MalformedFeedError(f"Malformed feed: {bozo_exc}")

    feed_meta = parsed.get("feed") or {}
    source_name = sanitise_text(source_name_override, max_length=255) or sanitise_text(
        feed_meta.get("title"), max_length=255
    )
    raw_feed_sha256 = hashlib.sha256(fetched.content).hexdigest()

    entries: list[NormalisedEntry] = []
    for raw_entry in parsed.get("entries") or []:
        external_id_raw = raw_entry.get("id") or raw_entry.get("guid")
        external_id = sanitise_text(str(external_id_raw), max_length=512) if external_id_raw else None
        title = sanitise_text(raw_entry.get("title"), max_length=512)
        description = _extract_description(raw_entry)
        article_url = sanitise_article_url(raw_entry.get("link"))
        published_at = _extract_utc_timestamp(raw_entry)
        category, all_tags = _extract_category(raw_entry)
        geographic_description = sanitise_text(
            raw_entry.get("georss_featurename"), max_length=512
        )
        geometry = _extract_geometry(raw_entry)

        content_sha256 = _compute_content_sha256(
            source_url=fetched.final_url,
            external_id=external_id,
            title=title,
            description=description,
            article_url=article_url,
            published_at=published_at,
        )

        entry_metadata: dict[str, Any] = {
            "feed_format": feed_format,
            "feed_version": version,
            "requested_url": fetched.requested_url,
            "final_url": fetched.final_url,
            "raw_feed_sha256": raw_feed_sha256,
        }
        author = sanitise_text(raw_entry.get("author"), max_length=255)
        if author:
            entry_metadata["author"] = author
        if all_tags:
            entry_metadata["tags"] = all_tags
        if fetched.etag:
            entry_metadata["http_etag"] = fetched.etag
        if fetched.last_modified:
            entry_metadata["http_last_modified"] = fetched.last_modified

        entries.append(
            NormalisedEntry(
                id=uuid4(),
                source_name=source_name,
                source_url=fetched.final_url,
                external_id=external_id,
                title=title,
                description=description,
                article_url=article_url,
                published_at=published_at,
                retrieved_at=fetched.retrieved_at,
                category=category,
                geographic_description=geographic_description,
                geometry=geometry,
                content_sha256=content_sha256,
                approval_status="pending",
                metadata=entry_metadata,
            )
        )

    return ParsedFeed(
        source_url=fetched.final_url,
        source_name=source_name,
        feed_format=feed_format,
        retrieved_at=fetched.retrieved_at,
        entries=entries,
    )
