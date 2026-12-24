# DC Catalog Builder

[Download the catalog](https://josephsouthern.github.io/dc-pull-box-catalog/catalog.json) or read the [coverage report](https://josephsouthern.github.io/dc-pull-box-catalog/report.json).

GitHub Actions refreshes the catalog on Wednesdays at 9:07 a.m. Chicago time. Two backup checks at 16:13 and 20:37 UTC retry if the published report lacks that Wednesday’s validated update. Scheduled runs can be delayed. Manual runs always refresh. Use Actions → Publish catalog → Run workflow for an immediate refresh. Pushes to main test and publish the committed snapshot. Failed validation stops deployment and leaves the last good Pages version available.

Run locally from this repository with Python 3.8+ and curl.

```sh
python3 builder.py --incremental
python3 -m unittest
```

Incremental builds reuse the committed history, recheck recent weeks and fetch missing Wednesdays. Run without --incremental for a full backfill.

## Results

- [catalog.json](catalog.json) contains the single-issue records. No user reading state is stored here.
- [report.json](report.json) tracks the issue count by Wednesday, unresolved direct links, the Ultra check date, unmatched Ultra entries including collections, and any missing previous IDs. A rejected build can produce a diagnostic report without replacing the app catalog.
- The lunar field is the distributor product code for the selected issue. Use the print date in the [Lunar release selector](https://www.lunardistribution.com/) to check it. The cache JSON stores the precise workbook URL. [DCUI book sitemaps](https://www.dcuniverseinfinite.com/sitemap.xml) supply canonical HTTPS links. [Ultra Latest Releases](https://www.dcuniverseinfinite.com/collections/new-to-read-dcu-row-ultra) supplies dated availability checks. These checks do not establish the day an issue was first added.
- Rebuild cached data with `python3 builder.py --offline`. Add `--preview` to write cache/preview.json instead of updating the app. Use `--through YYYY-MM-DD` for an earlier preview. Cache files are disposable. Leave seed.json in place to preserve the original IDs and curated notes.

## Selection and review

Use US DC Comics numbered singles from Lunar, including one-shots, annuals and MAD. Use Wednesday as the box label. December 26, 2024 was a Thursday shipment. May 3, 2025 includes the new All In FCBD special. [December 31, 2025](https://comicbookclublive.com/2025/12/01/top-11-dc-comics-for-december-2025/) had no new DC singles. If a Wednesday has no DC rows the builder also checks Thursday when available. Check other exceptional dates manually and add confirmed extra dates to sources.collect. The builder does not survey every non-Wednesday or digital-only publication.

The importer skips collected editions, cover variants, retailer bundles, facsimiles, later printings, special reissues and samplers. Consolidate by UPC family and issue number. Editorial overrides belong in names.json and seed.json. Run IDs and links use different keys so a new DCUI URL does not reset reading status. A direct URL requires a matching public issue slug and number or a curated seed link. Series punctuation, imprints and run years are inferred and should be reviewed for relaunches. Absence of a link does not prove unavailability.

Before publishing, review unexpected count changes, missing matches and new series. The builder refuses missing previous IDs, duplicate records, malformed URLs, absent Wednesday files, unexpected empty weeks and an entirely unmatched Ultra snapshot. It replaces catalog.json atomically. A changed product code needs explicit ID reconciliation. Keep the old ID in seed.json when correcting a record.


## Crossover checklists

On Wednesdays the workflow runs `python3 builder.py --incremental` then `python3 crossovers.py`. The latter can run alone against an existing catalog. It scans Comics in Order's DC All In event index, tracked guides, DCUI collections and the available Lunar weekly files. Incremental runners only have recent Lunar files. A missing guide produces a warning and leaves reviewed data intact. No login or AI key is used.

Inspect crossover-review.json for proposed new lists, unmatched titles, and extra issues. DCUI collections may be grouped by series. Verify the sequence against published chapter numbering before copying proposals into reading-orders.json. Each event has a stable name used for follows, sources, and ordered [catalog ID, role] pairs. Only core is required. Other roles are prologue, lead-in, tie-in and epilogue. Include guide and collection slugs to watch those sources. A label and ordered upcoming titles allow automatic continuation after each title ships with the matching Lunar label. New events and changes to reviewed order or roles require editorial review. A change to a previously reviewed guide triggers a fresh proposal. After reviewing, update guideSignature from the proposal. Unresolved Lunar tags persist across incremental runs. Untagged events can still be missed.

After editing run `python3 crossovers.py` and `python3 -m unittest`. Commit both reports, reading-orders.json and catalog.json. Multiple memberships use alsoIn alongside the primary event, keeping a single issue ID. The reports count distinct issues separately from chapter appearances.

### Recording a crossover decision

Append one entry to `review-decisions.json` for each reviewed issue and event pair. Record the ISO date, exact event name, stable issue ID, title, decision (`approve` or `exclude`), reason and source URLs. Keep prior entries. The last entry for the pair wins. To reverse a decision append a new entry explaining the change.

For approvals, place the chapter in `reading-orders.json` with its reviewed role and position. For exclusions, omit it from that event only. The builder checks consistency and filters excluded IDs from distributor matches, carried reviews, guide proposals, DCUI additions and automatic continuations. Guide signatures use the filtered sequence. Run `python3 crossovers.py` and `python3 -m unittest` before committing the log and updated data. The log is public and contains editorial decisions only.

## 7.3 · Catalog reliability

The December 16 snapshot includes 12 reviewed direct links. The review on December 22 used DC issue listings and the [DC W.I.P. series](https://www.dcuniverseinfinite.com/comics/series/dc-wip-2025/646bf378-712f-4c54-955e-3b341f9d445b). Where digital and print dates disagree, keep the Lunar release date. A listing is evidence of identity only. It does not establish subscription access, iOS routing, cover availability or reuse rights.

### Link review

Append decisions in link-decisions.json, distinct from the event decisions. Preserve id, lunar, series, number, ISO review date, reason and decision. The latest dated entry for the ID wins. Use link with a verified direct HTTPS url or watch to leave a missing issue unresolved until new evidence emerges. The builder checks all four identity fields. It refuses to change a previously published UUID or silently attach a guessed link to a watched record. A watch does not revoke an existing link.

Inspect report.json under health after each refresh.

- pending covers missing links under 30 days without conflicting evidence.
- watching lists reviewed gaps without a new candidate. This does not imply unavailability.
- review lists new older gaps and ambiguous or held candidates. Verify series, edition, issue number and destination, then add a decision. A watched item with a candidate stays visible for manual review. If the same false candidate persists, it will continue to alert.
- ultraHistory preserves firstSeen and lastSeen by stable issue ID. The initial 13 first observations came from the December 15 baseline (0127ee0). These are observation dates only. The app continues using confirmed for the most recent observation. ultraCurrent lists records observed on the check date. Unknown older issues are not backdated.
- warnings include a repeated Ultra set on a later date, fewer than half the prior matches, mostly unmatched Ultra entries or a Wednesday with just one or two singles. A quiet week may be legitimate.

Invalid identity, stale inputs, losing more than 5% of known URLs in the sitemap, duplicate UUIDs, unsupported gaps in print weeks and empty Ultra matches fail before publication. Preview mode writes cache/preview-report.json and cache/preview.json only. Offline replay requires the matching date and complete caches. Do not manufacture an observation date to get past the checks.

### Monitoring

Run `python3 -m unittest` and `python3 monitor.py .` before packaging. The checksum is over catalog.json bytes. Rebuilding crossovers also updates it. The deploy workflow rejects a report that does not correspond to the catalog. The separate Wednesday catalog health workflow runs at 22:47 UTC after the scheduled retries. It downloads the actual Pages catalog, report and crossover review, checks freshness, and fails for inaccessible, stale, malformed or inconsistent data. Review findings remain visible in the successful job summary. Run it manually with workflow_dispatch to check Pages at any time after deployment.

GitHub Actions failures signal operational or integrity problems. A separate Wednesday Codex check reads the published review files and reports new link, Ultra and crossover findings in the owner’s thread. It needs no write access to GitHub. Running monitor.py with --live enforces freshness even when a review queue is open.

For ongoing series, a recent preceding issue with an exact title and numbered volume slug anchors the next issue to that same run in the DCUI index. This also applies beyond the incremental date window. Previously published UUIDs and manual reviews remain protected. An Ultra observation still requires collection membership and matching UUID.
