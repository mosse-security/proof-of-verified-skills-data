# Usage and operations

## Standard run

Run capture, then merge:

```powershell
python -m scrapers --overwrite --workers 1
python -m scrapers.individuals --assessors-dir data/assessors --output-dir data/individuals
```

The capture command rebuilds each successful assessor's local snapshot. The
merge command deletes and rebuilds `data/individuals` from those snapshots.
Assessor-local JSON is generated output and is ignored by Git.

Run one assessor with `--assessor <id>`. Repeat the option to select several.
Use `--workers 1` when debugging deterministic archive behavior; higher values
are safe for independent archive pages when execution time matters.

## Review outputs

- `data/stats.json` — most recent capture status and counts.
- `data/assessors/<id>/stats.json` — assessor-specific capture state.
- `data/assessors/<id>/individuals/` — local generated snapshots.
- `data/individuals/` — canonical committed records.
- `data/assessors/<id>/individuals-not-validated.txt` — names awaiting review.
- `data/assessors/<id>/parsing-errors.txt` — assessor-local names rejected as parsing errors.

Before publishing, inspect parser errors, unknown names, and the generated
canonical records. Video-audit warnings are coverage diagnostics; they do not
mean local page capture failed.

The website's `/stats/` section summarizes coverage for each assessor from
canonical individual records, including unclassified domains, unknown event
locations, missing separate work links, and yearly counts. Records are counted
per individual, so a co-authored work can appear more than once. Capture status
and the review queue counts come from the saved assessor-local status and text
files; they do not measure the completeness of the underlying sources. Check
the dashboard calculations from the `website` directory with
`node tests/assessor-stats.test.mjs`.

Each assessor's cyber domain breakdown counts endorsements once per classified
domain. An endorsement assigned to multiple domains contributes to each one;
unclassified endorsements are shown separately. Subspecialties are not counted.

Assessor detail pages list archive URLs from `links.processUrls` and count
published individual records whose source URL matches each page, ignoring URL
fragments. When no published records match, the page shows the record count
from the latest successful capture. Links to individual talks may prevent a
published-record match, so these counts can be incomplete. Where needed, archived index-to-work links are stored in each
assessor's `page-source-links.json`; regenerate them with `python -m scripts.generate_page_source_links`
after updating the archives, source lists, or published records. Ambiguous links
appearing on multiple configured pages are not attributed to either page.
These derived files contain only separate record URLs linked from a configured
index page; direct page matches do not need an entry. They do not modify
endorsement records and cannot prove that a page without a match was parsed.
Standard page scrapers also save
the number of endorsements returned by each parser before validation. Older
runs and collection scrapers do not provide per-page results, so their status
is unknown; an unknown status does not imply that a page was never parsed.
These results describe the last saved run, not the full capture history.

USENIX Security's configured year-by-year program pages currently cover every
available symposium edition from 1992–2026: 1992, 1993, 1995–1996, and
1998–2026. There was no symposium edition in 1994 or 1997. The 1988 and 1990
predecessor events were workshops, not Security Symposium editions, so they
are outside this source list. Legacy pages use different markup; their parser
output must be inspected and validated by edition before publishing records.

HITB source coverage is configured per conference edition/location in
`data/assessors/hitb/hitb.json`. The source list currently spans the archived
HITBSecConf editions from 2003 through 2024 and includes separate city editions
where HITB held multiple events in a year. Several legacy pages use older
speaker/session layouts: a page marked parsed with zero extracted records means
the current parser did not extract records from its captured HTML; it does not
mean the event had no talks. Review those editions before treating the source
list as complete. The 2024 Abu Dhabi conference page was unreachable during the
2026-11-30 capture (HTTP 503), so its count is unknown. Collection run details
and per-page extraction counts are saved in `data/assessors/hitb/stats.json`.

## Optional enrichment

External video collection is separate from page capture:

```powershell
python -m scrapers.enrichment_cli --list
python -m scrapers.enrichment_cli --enricher <id> --overwrite
python -m scrapers.enrichment_cli --overwrite
```

If network access is unavailable, retain and use existing local enrichment
archives. Do not treat a failed external refresh as a parser failure.

## Temporary data

Use `tmp/` for transient endorsement, profile, and debugging output. It is
ignored by Git. Do not use `.endorsements` or `.profiles` in the repository
root.

## Public contact discovery

The helper searches public web results for LinkedIn, X, and personal websites.
Copy `.env.example` to `.env` and add `SERPER_API_KEY`. The `.env` file is
ignored by Git; never commit it. Existing Google Custom Search JSON API users
can instead provide `GOOGLE_CSE_API_KEY` and `GOOGLE_CSE_ID`.

Run a small test, then increase the limit:

```powershell
python scripts/discover_public_contacts.py --assessor black-hat --limit 5 --output tmp/public-contacts-test.json
python scripts/discover_public_contacts.py --assessor black-hat --limit 1000 --output tmp/public-contacts-black-hat-1000.json --auto-apply --workers 4
```

`--assessor` selects people currently lacking a LinkedIn contact. To search an
existing fixed cohort, use `--sample <audit.json>` instead. Without
`--auto-apply`, no contacts are written. `--workers` controls concurrency
(1–16; default 8). Each person may require two provider queries.

The pass writes a contact only if a search result identifies the person and
mentions a substantial portion of a title from their records. Personal websites
must be name-based homepages; social links must point to a personal profile or
identifiable post. Added contacts carry `"source":
"povs-public-contact-discovery"`. The heuristic may miss genuine profiles or
misidentify people, so inspect the audit before publishing.

The output is checkpointed after each completed person. Reuse the same output
path to skip completed slugs; failed searches can be retried. The `--assessor`
cohort is recalculated from current contacts, so it can change between runs;
use `--sample` when an exact fixed cohort matters. The audit is in ignored
`tmp/` and is not shared through Git.

The local Black Hat 1,000-person run stopped after 714 completed searches when
the provider reported exhausted credits. It added 19 links; inspect
`tmp/public-contacts-black-hat-1000.json` before publishing. After replenishing
credits, rerun the 1,000-person command above to continue; the recalculated
cohort may differ from the original selection.

To find further leads without spending search credits, compare saved results
with other named results in the same audit:

```powershell
python scripts/review_public_contact_candidates.py tmp/public-contacts-black-hat-1000.json --output tmp/public-contact-corroboration-queue.json
```

Shared terms are clues, not verified identities: the queue can contain
namesakes, reposts, generic terms, and incorrectly attributed biographies.
Manually corroborate the person, account, and organization against reliable
sources before writing any of these candidates into contact records.

### Older LinkedIn-only workflow

LinkedIn links are optional profile contact information, not evidence. The
project does not scrape LinkedIn. The discovery helper requests public result
metadata from a search provider using the simple query
`site:linkedin.com "PERSON NAME" AND "Cyber"`. It is assessor-scoped rather
than tied to any individual conference.

1. Copy `.env.example` to `.env` and add `SERPER_API_KEY` (recommended). The
   `.env` file is ignored by Git and must never be committed. The script also
   supports `GOOGLE_CSE_API_KEY` and `GOOGLE_CSE_ID` for existing Google Custom
   Search JSON API accounts.
2. Generate candidates with `python scripts/discover_linkedin_profiles.py --assessor grrcon --limit 5`.
3. Corroborate those candidates with `python scripts/corroborate_linkedin_sample.py tmp/linkedin-candidates-grrcon.json --output tmp/linkedin-corroborated-grrcon.json --auto-apply`.

Do not rely on the older discovery helper's `--auto-apply` option for identity
verification: its name-and-uniqueness rule has produced a false positive.

Use `--limit N --offset M` to select batches for the older helper. Its output
is rewritten on each run, so use separate output paths for separate batches.

Every link written by this tool has `"source": "povs-linkedin-discovery"` in
its contact entry. This identifies links written by the tool; it does not
guarantee that a match was independently verified.

The older helper's automatic criteria require a sole full-name LinkedIn result
with a cybersecurity signal, but that alone does not establish identity. For a
lower-confidence candidate, a maintainer may still explicitly approve one
returned candidate URL and apply it with:

```powershell
python scripts/discover_linkedin_profiles.py --assessor grrcon --apply tmp/linkedin-candidates-grrcon.json
```

Google's Custom Search JSON API is closed to new customers. For a new setup,
use a provider such as Serper that supplies Google search results.

## CVE processing

See [`cve.md`](cve.md) for the CVE data model and
[`cve-operations.md`](cve-operations.md) for yearly processing, resumability,
the unattended 1999-2025 runner, verification, and disk cleanup. 2026 is
currently excluded.
