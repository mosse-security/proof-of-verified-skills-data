"""Standalone parser for archive page https://www.usenix.org/legacy/publications/library/proceedings/security95/index.html."""
from __future__ import annotations

# This file owns exactly one archived page; do not broaden its URL scope.
PAGE_ID = 'page-003-legacy-publications-library-proceedings-security95-index-html'
SOURCE_URL = 'https://www.usenix.org/legacy/publications/library/proceedings/security95/index.html'
YEAR = 1995

"""USENIX Security technical-session and paper parser."""

import json
import re
from dataclasses import dataclass
from pathlib import Path
from urllib.parse import urljoin, urlsplit

from bs4 import BeautifulSoup, NavigableString, Tag

from scrapers.archives import ArchiveStore
from scrapers.domains import detect_domains
from scrapers.enrichment import EnrichmentCatalog
from scrapers.http import HttpClient
from scrapers.models import Request
from scrapers.schema import AssessorMetadata, build_endorsement_record


@dataclass(frozen=True, slots=True)
class UsenixSecurityResult:
    source: str
    endorsements: int
    output: Path | None
    error: str | None = None


def _year(source_url: str) -> int:
    if re.search(r"/sec4(?:/|$)", urlsplit(source_url).path, re.IGNORECASE):
        # USENIX's proceedings path uses the symposium number for 1993.
        return 1993
    match = re.search(r"usenixsecurity(\d{2})", source_url, re.IGNORECASE)
    if match:
        return 2000 + int(match.group(1))
    match = re.search(r"(?:sec|security)(\d{2,4})(?:/|\.|$)", source_url, re.IGNORECASE)
    if not match:
        return 0
    value = int(match.group(1))
    if value >= 1000:
        return value
    return 1900 + value if value >= 90 else 2000 + value


def _subtitle(year: int) -> str:
    return f"USENIX Security '{year % 100:02d}" if year else "USENIX Security"


def _authors(article: Tag) -> list[str]:
    field = article.select_one(".field-name-field-paper-people-text")
    if not field:
        return []
    names: list[str] = []
    for paragraph in field.select("p") or [field]:
        for child in paragraph.children:
            if isinstance(child, Tag) and child.name == "em":
                continue
            if isinstance(child, str):
                for value in re.split(r"\s*,\s*|\s+\band\b\s+", child, flags=re.IGNORECASE):
                    value = _clean_author(value)
                    if _valid_author(value):
                        names.append(value)
    if not names:
        text = " ".join(field.get_text(" ", strip=True).split())
        names = [_clean_author(part) for part in text.split(";") if _valid_author(_clean_author(part))]
    return list(dict.fromkeys(names))


def _clean_author(value: str) -> str:
    """Remove list-conjunctions that belong to the author separator."""
    value = " ".join(value.split())
    value = re.sub(r"^(?:speaker|presenter)\s*:\s*", "", value, flags=re.IGNORECASE)
    return re.sub(r"^and\s+", "", value, flags=re.IGNORECASE).strip(" ,;\n\t")


def _valid_author(value: str) -> bool:
    value = " ".join(value.split())
    lowered = value.casefold()
    return bool(
        value and len(value) < 120 and re.search(r"[A-Za-z]", value)
        and not lowered.startswith((
            "originally presented", "proceedings", "abstract", "program chair",
            "session chair", "chair:", "track chair",
        ))
        and not value.endswith((".", ":"))
    )


_AFFILIATION_MARKERS = (
    " university", " universities", " institute", " laboratory", " laboratories",
    " labs", " corporation", " corp", " inc", " incorporated", " ltd", " limited",
    " company", " systems", " center", " centre", " college", " department",
    " school of", " consulting", " consultant", " technologies", " technology",
    " research", " government", " ministry", " agency", " association", " services",
    " network", " at&t", " ibm", " mit", " nasa", " bell labs", " computer science",
    " caida", " epfl", " parc", " cisco", " microsoft", " google", " kleiner perkins",
    " california secretary", " security team", " security leader", " security strategist",
    " assessment team", " communications", " whitehat",
)
_NON_WORK_LINK_LABELS = {
    "paper", "full paper", "full text", "slides", "video", "mp3", "audio",
    "presentation", "abstract", "program", "technical sessions", "home",
    "listen", "download", "proceedings", "proceedings errata slip", "errata",
    "corrigendum", "table of contents", "pdf",
}


def _names_from_legacy_author_text(value: str) -> list[str]:
    """Extract likely author names from a legacy author/affiliation line."""
    value = " ".join(value.replace("\xa0", " ").split())
    value = re.sub(r"\bSession\s+Chair\s*:\s*.*$", "", value, flags=re.IGNORECASE)
    value = re.sub(r"\b(?:Program|Track)\s+Chair\s*:\s*.*$", "", value, flags=re.IGNORECASE)
    groups = re.split(r"\s*;\s*", value)
    names: list[str] = []
    for group in groups:
        parts = re.split(r"\s*,\s*", group)
        author_parts: list[str] = []
        for part in parts:
            folded = f" {part.casefold()}"
            if any(marker.strip() in folded for marker in _AFFILIATION_MARKERS):
                break
            # Affiliations often start with a role followed by "at".
            if re.search(r"\b(?:professor|engineer|director|scientist|researcher)\s+at\b", part, re.I):
                break
            if re.search(r"\b(?:senior|chief|lead|principal)\s+(?:security\s+)?(?:engineer|scientist|researcher|officer|architect)\b", part, re.I):
                break
            author_parts.append(part)
        author_text = ", ".join(author_parts)
        for candidate in re.split(r"\s*(?:,|\band\b|&)\s*", author_text, flags=re.IGNORECASE):
            candidate = _clean_author(candidate)
            role_or_org = re.search(
                r"\b(?:security|engineer|manager|leader|officer|strategist|analyst|"
                r"consultant|editor|columnist|director|scientist|researcher|chair|"
                r"president|secretary|team|services|technologies|communications)\b",
                candidate, re.IGNORECASE,
            )
            all_caps_affiliation = any(re.fullmatch(r"[A-Z]{3,}", token) for token in candidate.split())
            if not role_or_org and not all_caps_affiliation and _valid_author(candidate) and len(candidate.split()) >= 2:
                names.append(candidate)
    return list(dict.fromkeys(names))


def _looks_like_person_title(title: str) -> bool:
    words = title.split()
    common_title_words = {
        "security", "network", "systems", "system", "data", "attack", "privacy",
        "internet", "protocol", "password", "software", "browser", "program",
        "conference", "analysis", "design", "using", "against", "with", "from",
        "for", "the", "and", "of", "to", "in", "on",
    }
    return (
        2 <= len(words) <= 3
        and all(word[:1].isupper() for word in words)
        and not any(word.casefold() in common_title_words for word in words)
    )


def _text_after_title(node: Tag, boundary: Tag) -> str:
    """Collect the adjacent author line, stopping at the next program item."""
    pieces: list[str] = []
    cursor: Tag | None = node
    while cursor is not None and cursor is not boundary:
        for sibling in cursor.next_siblings:
            if isinstance(sibling, Tag):
                if sibling.name in {"p", "dt", "h1", "h2", "h3"}:
                    return " ".join(pieces)
                if sibling.name in {"a", "b", "strong"} and len(sibling.get_text(" ", strip=True)) >= 8:
                    return " ".join(pieces)
                text = " ".join(sibling.get_text(" ", strip=True).split())
            else:
                text = " ".join(str(sibling).split())
            if text:
                pieces.append(text)
        cursor = cursor.parent
    return " ".join(pieces)


def _legacy_author_text(anchor: Tag, title: str, source_url: str) -> str:
    """Read the author line paired with a title in USENIX's older HTML formats."""
    dt = anchor.find_parent("dt")
    if dt:
        dd: Tag | None = None
        for following in dt.next_elements:
            if isinstance(following, Tag) and following.name == "dt":
                break
            if isinstance(following, Tag) and following.name == "dd":
                dd = following
                break
        if dd:
            return _definition_text_until_next_item(dd)
        return ""

    block = anchor.find_parent("p")
    if block:
        return _text_after_title(anchor, block)

    # A few early pages use definition lists without wrapping the title in <p>.
    return ""


def _definition_text_until_next_item(dd: Tag) -> str:
    parts: list[str] = []
    for node in dd.descendants:
        if isinstance(node, Tag) and node.name == "dt":
            break
        if isinstance(node, NavigableString):
            text = " ".join(str(node).split())
            if text:
                parts.append(text)
    return " ".join(parts)


def _parse_usenix_legacy(soup: BeautifulSoup, source_url: str, year: int) -> list[tuple[str, str, str, str, int]]:
    rows: list[tuple[str, str, str, str, int]] = []
    seen: set[tuple[str, str]] = set()

    # 1992–2001 proceedings/program pages use a definition-list or paragraph
    # per paper. For later pre-2012 pages, paper titles are linked from the
    # technical-session schedule and author names follow the link.
    for anchor in soup.select("a[href]"):
        title = " ".join(anchor.get_text(" ", strip=True).split())
        href = str(anchor.get("href", ""))
        folded_title = title.casefold().strip(" :.-")
        if (len(title) < 8 or folded_title in _NON_WORK_LINK_LABELS
                or any(label in folded_title for label in ("keynote", "opening remarks", "session chair", "program chair"))
                or folded_title in {"complete proceedings", "full proceedings", "proceedings errata slip"}
                or href.startswith(("#", "mailto:", "javascript:"))):
            continue
        path = urlsplit(href).path.casefold()
        if not (path.endswith((".html", ".htm", ".pdf")) or "/conference/" in path):
            continue
        if "techspeakers" in path or "speaker" in path:
            continue
        if any(token in folded_title for token in ("listen to", "download the", "complete proceedings", "proceedings front matter")):
            continue
        author_text = _legacy_author_text(anchor, title, source_url)
        authors = _names_from_legacy_author_text(author_text)
        url = urljoin(source_url, href)
        for name in authors:
            key = (title.casefold(), name.casefold())
            if key not in seen:
                seen.add(key)
                rows.append((title, name, title, url, year))

    # From 2007 onward, many schedule pages use bold, unlinked titles inside
    # paragraph blocks. The author line follows the title in the same block.
    for title_node in soup.select("p b, p strong"):
        if title_node.find_parent("a") or title_node.select_one("a"):
            continue
        title = " ".join(title_node.get_text(" ", strip=True).split())
        folded_title = title.casefold().strip(" :.-")
        if (len(title) < 10 or folded_title in _NON_WORK_LINK_LABELS
                or _looks_like_person_title(title)
                or any(label in folded_title for label in (
                    "keynote", "opening remarks", "session chair", "program chair",
                    "awarded", "technical sessions", "proceedings", "poster session",
                    "errata", "corrigendum",
                ))):
            continue
        block = title_node.find_parent("p")
        if not block:
            continue
        author_text = _text_after_title(title_node, block)
        authors = _names_from_legacy_author_text(author_text)
        for name in authors:
            key = (title.casefold(), name.casefold())
            if key not in seen:
                seen.add(key)
                rows.append((title, name, title, source_url, year))

    # Some 1993–1996 papers are not linked. Their title and author line are
    # paired in <dt>/<dd> entries, so include those records as well.
    if 1993 <= year <= 1996:
        for dt in soup.select("dt"):
            title_node = dt.select_one("a, strong, b")
            if not title_node:
                continue
            title = " ".join(title_node.get_text(" ", strip=True).split())
            if len(title) < 8 or title.casefold() in _NON_WORK_LINK_LABELS:
                continue
            dd = None
            for following in dt.next_elements:
                if isinstance(following, Tag) and following.name == "dt":
                    break
                if isinstance(following, Tag) and following.name == "dd":
                    dd = following
                    break
            if not dd:
                continue
            author_text = _definition_text_until_next_item(dd)
            authors = _names_from_legacy_author_text(author_text)
            href = title_node.get("href") if title_node.name == "a" else ""
            url = urljoin(source_url, href) if href else source_url
            for name in authors:
                key = (title.casefold(), name.casefold())
                if key not in seen:
                    seen.add(key)
                    rows.append((title, name, title, url, year))
    return rows


def parse_usenix_security(html: bytes | str, source_url: str) -> list[tuple[str, str, str, str, int]]:
    soup = BeautifulSoup(html, "html.parser")
    year = _year(source_url)
    rows: list[tuple[str, str, str, str, int]] = []
    # USENIX renders these as div.node.node-paper, not semantic <article> tags.
    # Keep the broader selector for annual pages that use either wrapper.
    for article in soup.select(".node.node-paper, article.node-paper"):
        title_link = article.select_one("h2 a[href]")
        if not title_link:
            continue
        title = " ".join(title_link.get_text(" ", strip=True).split())
        description_field = article.select_one(".field-name-field-paper-description-long")
        description = " ".join(description_field.get_text(" ", strip=True).split()) if description_field else title
        url = urljoin(source_url, title_link.get("href", ""))
        for name in _authors(article):
            rows.append((title, name, description, url, year))
    if rows or year >= 2012:
        return rows
    return _parse_usenix_legacy(soup, source_url, year)


class UsenixSecurityScraper:
    assessor_id = "usenix-security"
    scraper_id = "usenix-security-papers"

    def __init__(self, *, assessor_file=Path("data/assessors/usenix-security/usenix-security.json"),
                 html_directory=Path("data/archives/html/usenix-security.zip"),
                 output_directory=Path("tmp/endorsements/usenix-security"),
                 profile_directory=Path("tmp/profiles/usenix-security"), overwrite=True,
                 timeout=30, retries=2):
        self.assessor_file = Path(assessor_file)
        self.assessor = AssessorMetadata.from_file(self.assessor_file)
        data = json.loads(self.assessor_file.read_text(encoding="utf-8"))
        self.sources = data["links"].get("processUrls", [])
        self.archive = ArchiveStore(Path(html_directory))
        self.output_directory = Path(output_directory)
        self.profile_directory = Path(profile_directory)
        self.overwrite = overwrite
        self.catalog = EnrichmentCatalog.from_directory(Path("data/enrichments"))
        self.fetch = HttpClient(assessor_id=self.assessor_id, scraper_id=self.scraper_id,
                                timeout=timeout, retries=retries).fetch

    def run(self) -> list[UsenixSecurityResult]:
        results: list[UsenixSecurityResult] = []
        for source in self.sources:
            year = _year(source)
            try:
                member = urlsplit(source).path.strip("/")
                body = self.archive.read(member)
                if body is None:
                    body = self.fetch(Request(source)).body
                    self.archive.write(member, body)
                subtitle = _subtitle(year)
                rows = parse_usenix_security(body, source)
                records = []
                names: dict[str, dict[str, object]] = {}
                for title, name, description, url, row_year in rows:
                    records.append(build_endorsement_record(
                        name=name, label=title, description=description,
                        endorsement_type="presentation", assessor=self.assessor,
                        subtitle=subtitle, url=url, year=row_year,
                        domains=detect_domains(title, description),
                        evidence_links=self.catalog.links_for(
                            assessor_id=self.assessor.id, label=title, subtitle=subtitle),
                    ))
                    names[name] = {"name": name, "biography": "", "contact": []}
                output = self.output_directory / f"usenix-security-{year}.json"
                output.parent.mkdir(parents=True, exist_ok=True)
                if self.overwrite or not output.exists():
                    output.write_text(json.dumps(records, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
                self.profile_directory.mkdir(parents=True, exist_ok=True)
                (self.profile_directory / output.name).write_text(
                    json.dumps(list(names.values()), ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
                results.append(UsenixSecurityResult(source, len(records), output))
            except Exception as exc:
                results.append(UsenixSecurityResult(source, 0, None, f"{type(exc).__name__}: {exc}"))
        return results




def parse_page(body: bytes | str, source_url: str = SOURCE_URL):
    return parse_usenix_security(body, source_url)
