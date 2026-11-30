from __future__ import annotations

from scrapers import BaseCollectionScraper, CollectionScraperContext, CollectionScraperResult
from scrapers.assessors.usenix_security import UsenixSecurityScraper


class UsenixSecurityArchiveScraper(BaseCollectionScraper):
    assessor_id = "usenix-security"
    scraper_id = "usenix-security-papers"
    overwrite_by_default = True

    def run(self, context: CollectionScraperContext) -> CollectionScraperResult:
        results = UsenixSecurityScraper(
            assessor_file=context.assessors_directory / "usenix-security" / "usenix-security.json",
            html_directory=context.html_directory / "usenix-security.zip",
            output_directory=context.output_directory / "usenix-security",
            profile_directory=context.profile_directory / "usenix-security",
            overwrite=context.overwrite if context.overwrite is not None else True,
            timeout=context.timeout, retries=context.retries,
        ).run()
        return CollectionScraperResult(
            pages=len(results), endorsements=sum(r.endorsements for r in results),
            created=sum(r.error is None for r in results),
            output_files=tuple(r.output for r in results if r.output is not None),
            page_results=tuple({
                "url": r.source,
                "status": "failed" if r.error else "parsed",
                "records": None if r.error else r.endorsements,
                **({"error": r.error} if r.error else {}),
            } for r in results),
            error=("; ".join(f"{r.source}: {r.error}" for r in results if r.error) or None),
        )
