"""Standalone parser for archive page https://archive.conference.hitb.org/hitbsecconf2016ams/conference-speakers/."""
from __future__ import annotations

# This file owns exactly one archived page; do not broaden its URL scope.
PAGE_ID = 'page-018-hitbsecconf2016ams-conference-speakers'
SOURCE_URL = 'https://archive.conference.hitb.org/hitbsecconf2016ams/conference-speakers/'
YEAR = 2016

"""HITB Security Conference archive scraper."""

import json
import logging
import re
from concurrent.futures import ThreadPoolExecutor, as_completed
from dataclasses import dataclass
from pathlib import Path
from urllib.parse import urljoin, urlsplit

from bs4 import BeautifulSoup

from scrapers.archives import ArchiveStore
from scrapers.domains import detect_domains
from scrapers.enrichment import EnrichmentCatalog
from scrapers.http import HttpClient
from scrapers.models import Request
from scrapers.schema import AssessorMetadata, build_endorsement_record


LOGGER = logging.getLogger(__name__)


@dataclass(frozen=True, slots=True)
class HitbResult:
    source: str
    endorsements: int
    output: Path
    status: str = "parsed"


class HitbScraper:
    assessor_id = "hitb"
    scraper_id = "hitb-presentations"

    def __init__(self, *, assessor_file=Path("data/assessors/hitb/hitb.json"),
                 html_directory=Path("data/archives/html/hitb.zip"),
                 output_directory=Path("tmp/endorsements/hitb"),
                 profile_directory=Path("tmp/profiles/hitb"), overwrite=True,
                 timeout=30, retries=2):
        self.assessor_file = Path(assessor_file)
        self.assessor = AssessorMetadata.from_file(self.assessor_file)
        self.sources = json.loads(self.assessor_file.read_text(encoding="utf-8"))["links"]["processUrls"]
        self.archive = ArchiveStore(Path(html_directory))
        self.output_directory = Path(output_directory)
        self.profile_directory = Path(profile_directory)
        self.overwrite = overwrite
        self.catalog = EnrichmentCatalog.from_directory(Path("data/enrichments"))
        self.fetch = HttpClient(assessor_id=self.assessor_id, scraper_id=self.scraper_id,
                                timeout=timeout, retries=retries).fetch
        self._archive_updates: dict[str, bytes] = {}

    def run(self) -> list[HitbResult]:
        results: list[HitbResult] = []
        seen: set[tuple[str, str, str]] = set()
        for source in self.sources:
            main_member = urlsplit(source).path.strip("/") or "index.html"
            body = self._load_pages([source]).get(source)
            if body is None:
                LOGGER.warning("Skipping HITB source that could not be retrieved: %s", source)
                results.append(HitbResult(source, 0, Path(), "failed"))
                continue
            detail_urls = _session_urls(body, source)
            # Older HITB programme pages link to speaker profiles rather than
            # directly to talks. Those profiles expose the speaker's related
            # conference sessions, which are the records we want to capture.
            if not detail_urls:
                speaker_urls = _speaker_urls(body, source)
                speaker_pages = self._load_pages(speaker_urls)
                for speaker_url, speaker_body in speaker_pages.items():
                    detail_urls.extend(_session_urls(speaker_body, speaker_url))
            detail_urls = sorted(set(detail_urls))
            rows: list[tuple[str, str, str, str]] = []
            detail_pages = self._load_pages(detail_urls)
            for detail_url, detail in detail_pages.items():
                rows.extend(parse_hitb_session(detail, detail_url))
            unique = {(title.casefold(), name.casefold()): (title, name, description, url)
                      for title, name, description, url in rows}
            records = []
            names: dict[str, dict[str, object]] = {}
            year_match = re.search(r"(?:19|20)\d{2}", source)
            year = int(year_match.group()) if year_match else 0
            edition_match = re.search(r"hitbsecconf((?:19|20)\d{2}[a-z]+|(?:19|20)\d{2})(?:/|$)", source, re.I)
            edition = edition_match.group(1).casefold() if edition_match else str(year)
            for title, name, description, url in unique.values():
                dedupe_key = (title.casefold(), name.casefold(), edition)
                if dedupe_key in seen:
                    continue
                seen.add(dedupe_key)
                subtitle = f"HITB {year}" if year else "HITB"
                records.append(build_endorsement_record(
                    name=name, label=title, description=description or title,
                    endorsement_type="presentation", assessor=self.assessor,
                    subtitle=subtitle, url=url, year=year,
                    domains=detect_domains(title, description),
                    evidence_links=_merge_links(
                        self.catalog.links_for(assessor_id=self.assessor.id, label=title, subtitle=subtitle),
                        _hitb_video_links(self.catalog, title, year),
                    ),
                ))
                names[name] = {"name": name, "biography": "", "contact": []}
            member_parts = Path(main_member).parts
            output_stem = "-".join(member_parts[-2:]) if len(member_parts) > 1 else member_parts[0]
            output = self.output_directory / f"{output_stem}.json"
            output.parent.mkdir(parents=True, exist_ok=True)
            if self.overwrite or not output.exists():
                output.write_text(json.dumps(records, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
            self.profile_directory.mkdir(parents=True, exist_ok=True)
            (self.profile_directory / output.name).write_text(
                json.dumps(list(names.values()), ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
            )
            results.append(HitbResult(source, len(records), output))
        self.archive.write_many(self._archive_updates)
        return results

    def _load_pages(self, urls: list[str]) -> dict[str, bytes]:
        """Load cached pages and fetch missing ones concurrently, writing ZIP updates serially."""
        pages: dict[str, bytes] = {}
        pending: dict[str, str] = {}
        for url in dict.fromkeys(urls):
            member = urlsplit(url).path.strip("/") or "index.html"
            if member.endswith("/"):
                member += "index.html"
            cached = self.archive.read(member)
            if cached is not None:
                pages[url] = cached
            else:
                pending[url] = member

        fetched: dict[str, bytes] = {}
        with ThreadPoolExecutor(max_workers=12) as executor:
            jobs = {
                executor.submit(self.fetch, Request(_fetch_url(url))): url
                for url in pending
            }
            for job in as_completed(jobs):
                url = jobs[job]
                try:
                    fetched[url] = job.result().body
                except Exception as exc:
                    LOGGER.warning("Could not retrieve HITB page %s: %s", url, exc)

        for url, body in fetched.items():
            self._archive_updates[pending[url]] = body
            pages[url] = body
        return pages


def _session_urls(html: bytes | str, source_url: str) -> list[str]:
    soup = BeautifulSoup(html, "html.parser")
    urls = {urljoin(source_url, link["href"]) for link in soup.find_all("a", href=True)
            if re.search(r"/sessions?/[^/?#]+", link["href"], re.I)}
    return sorted(urls)


def _speaker_urls(html: bytes | str, source_url: str) -> list[str]:
    soup = BeautifulSoup(html, "html.parser")
    urls = set()
    for link in soup.find_all("a", href=True):
        href = link["href"]
        absolute = urljoin(source_url, href)
        path_parts = [part for part in urlsplit(absolute).path.split("/") if part]
        if len(path_parts) >= 2 and path_parts[-2].casefold() in {"speaker", "speakers"}:
            urls.add(absolute)
    return sorted(urls)


def _fetch_url(url: str) -> str:
    """Use HITB's archive host for historic pages that still link to the live host."""
    parsed = urlsplit(url)
    match = re.search(r"hitbsecconf((?:19|20)\d{2})", parsed.path, re.I)
    if parsed.hostname == "conference.hitb.org" and match and int(match.group(1)) <= 2022:
        return parsed._replace(scheme="https", netloc="archive.conference.hitb.org").geturl()
    return url


def parse_hitb_session(html: bytes | str, source_url: str) -> list[tuple[str, str, str, str]]:
    soup = BeautifulSoup(html, "html.parser")
    title = ""
    title_meta = soup.find("meta", attrs={"property": "og:title"})
    if title_meta and title_meta.get("content"):
        title = " ".join(str(title_meta["content"]).split())
        title = re.split(r"\s+-\s+HITB(?:SecConf|20\d{2})", title, maxsplit=1, flags=re.I)[0].strip()
    if not title:
        title_node = soup.find("h1")
        title = " ".join(title_node.get_text(" ", strip=True).split()) if title_node else ""
    if not title:
        return []
    speakers: list[str] = []
    for link in soup.find_all("a", href=True):
        if not re.search(r"/speakers?/[^/?#]+", link["href"], re.I):
            continue
        name = " ".join(link.get_text(" ", strip=True).split())
        if name and name not in speakers:
            speakers.append(name)
    speaker_heading = next(
        (heading for heading in soup.find_all("h2")
         if heading.get_text(" ", strip=True).casefold() == "speakers"),
        None,
    )
    paragraph_nodes = (speaker_heading.find_all_previous("p")
                       if speaker_heading else soup.find_all("p"))
    paragraphs = [" ".join(p.get_text(" ", strip=True).split())
                  for p in reversed(paragraph_nodes)]
    paragraphs = [text for text in paragraphs if len(text) > 40]
    description = " ".join(paragraphs)
    if not description:
        meta = soup.find("meta", attrs={"property": "og:description"})
        if meta and meta.get("content"):
            description = " ".join(str(meta["content"]).replace("[&hellip;]", "").split())
    if not description:
        description = title
    return [(title, speaker, description, source_url) for speaker in speakers]


def _hitb_video_links(catalog: EnrichmentCatalog, title: str, year: int) -> tuple[dict[str, str], ...]:
    """Match HITB videos whose titles include schedule prefixes or speaker suffixes."""
    target = _title_words(title)
    if not target:
        return ()
    matches: dict[str, dict[str, str]] = {}
    for record in catalog.records:
        if record.get("assessor-id") != "hitb":
            continue
        video_title = str(record.get("title", ""))
        if year and record.get("conference") and str(record["conference"]) != str(year):
            continue
        candidate = _title_words(video_title)
        overlap = target & candidate
        if len(overlap) < 2:
            continue
        coverage = len(overlap) / max(1, min(len(target), len(candidate)))
        if coverage < 0.55 and len(overlap) < 4:
            continue
        url = record.get("url")
        if isinstance(url, str) and url.startswith(("http://", "https://")):
            matches[url] = {"title": video_title.strip(), "url": url}
    return tuple(matches[key] for key in sorted(matches))


def _merge_links(*groups: tuple[dict[str, str], ...]) -> tuple[dict[str, str], ...]:
    merged = {link["url"]: link for group in groups for link in group if link.get("url")}
    return tuple(merged[key] for key in sorted(merged))


def _title_words(value: str) -> set[str]:
    value = re.sub(r"^\s*#?HITB[^:â€“â€”-]*(?:[:â€“â€”-])?\s*", "", value, flags=re.I)
    value = re.sub(r"\s+-\s+[^-]{2,80}$", "", value)
    value = re.sub(r"[^a-z0-9]+", " ", value.casefold())
    return {word for word in value.split() if len(word) >= 4 and word not in {"with", "from", "into", "that", "this", "your", "about"}}




def parse_page(body: bytes | str, source_url: str = SOURCE_URL):
    return parse_hitb_session(body, source_url)
