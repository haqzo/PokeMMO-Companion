# Feature backlog — clean Alpha restart (9 December 2026)

This is the owner's review list, not authorization to implement everything. All items are candidates unless explicitly selected for the next batch. Features are development checklist entries, NOT app navigation categories. The working 0.8.2 Alpha already includes its own tools, data and settings; do not rebuild them merely to implement enhancements. Former Beta code is rejected as a base.

## Stage 5 owner selection — 12 December 2026

Personal Library implementation is approved across the existing Notes and Custom
Guides flows, including the core editor, recovery, preview, portable migration
and contextual-link requirements from the continuation handoff. Implement
practical additional formats and reference integrations within existing source
permissions. The full product audit and fixes are part of this selection. See the
[active checkpoint](01-ACTIVE-DEVELOPMENT-CHECKPOINT.md#active-stage-5-continuation--12-december-2026).

## Previously developed or discussed Beta features
- [ ] W01 Unified native floating workspace **replaces the old individual popout system**, not an additional competing system. All floating entry points use the workspace; main-only, workspace-only and both are possible. Define exact behavior before implementation.
- [ ] W02 Workspace tool launcher with icons, optional labels, vertical/horizontal orientation, compact/expanded states and overflow handling.
- [ ] W03 Interactive tiled tools: drag headers to split/swap, resize, equalize, reset; sensible minimum dimensions and dynamic layouts rather than squeezed desktop pages.
- [ ] W04 User-created workspace pages: start with one, add/remove up to six, rename, reorder, persist selected tools/layout.
- [ ] W05 Workspace appearance and controls: opacity, rounded corners, spacing, text/sprite preferences, keep-above by default where supported, lock, collapse/hide, launcher-only, close, shortcuts, saved startup/layout. Preserve existing Alpha customization; exact controls to be approved.
- [ ] W06 Live launcher: actual PokeMMO game clock (HH:MM, sun/moon, verified season and real countdown to next phase), shared compact rotating Alpha/Swarm sprite callouts in launcher toolbar including collapsed state, click-through and reduced-motion, source/freshness/expiry and estimated timing; reuse existing live service. Owner screenshot refinement in blueprint; verify rules before implementation. Include independent real-time estimated countdown rings (green/orange/red), active counts and access to all simultaneous reports without resetting timers or increasing toolbar height; documented timing evidence and proposed tests in blueprint.
- [ ] U01 Home layout improvements: better live/report and roamer cards, larger sprites, sensible space use, contextual widgets, no forced story or playstyle widgets.
- [ ] U02 Pokédex: visible-art optimization, configurable columns/card scale, compact filters, sprite animation/transparency/size controls.
- [ ] U03 Pokémon Summary (owner-approved refinement in Batch 01): compact header, three views (Overview/Moves/Locations), two-column stats/abilities/matchups and evolution/filtered moves, expandable full learnset, contextual personal actions, responsive stacking and preserved legacy deep links; native verification pending.
- [ ] U04 Type Matchups: optional horizontal badges/headers and useful comparison when sufficient space; maintain readability and existing chart functionality.
- [ ] U05 Location Explorer: clearer responsive layout, relevant species/collection/report links.
- [ ] U06 Guides: checkpoint usability, timer/team continuity, import preview/review/pagination, custom guide and creation package QoL.
- [ ] U07 Event Hub and Live: event discovery, filters, source links and alert history; upgrade existing event views. Owner-confirmed rewards: animated Pokémon with correct stated normal/shiny variant, multiple prizes per placement (including 2nd/3rd/4th), item icons and quantities, RP/currency and grouped/conditional rewards. See 12-PRODUCT-BLUEPRINT.md for details; preserve source wording for unknown rewards and respect motion/performance preferences.
- [ ] U08 Consistent theme, text/sprite scaling, layout, navigation and settings across the native application and unified workspace.
- [ ] P01 Optional first-run setup: main/workspace/both, existing service connection choices and optional tutorial; skippable; no compulsory playstyle selection.
- [ ] P02 Personal profile: ShinyBoard as main connected source, optional local profile/characters, avatar/banner presentation, manual playtime/progression/badges and league completion; verify actual provider data before designing.
- [ ] P03 ShinyBoard connection: secure scoped credentials, identity/character mapping, refresh, disconnect, offline cache; begin read-only, no duplicate account screens.
- [ ] P04 ShinyBoard collection: pagination/search/filter, catch details, totals and relevant Home/Pokédex/Summary/Location context; preserve manually curated local entries.
- [ ] P05 ShinyBoard hunts/goals: useful contextual information, no duplicate encounter counter; provider writes only as a later separately approved feature.
- [ ] P06 Teams/community: distinguish in-game community membership from battle team builder; authorized team summary/roster and private planning, then investigate actual sharing.
- [ ] P07 Official ShinyBoard leaderboards/Shiny Wars access via supported integration or official links; no competing rankings service.
- [ ] P08 Opt-in local activity/statistics and descriptive profile metrics, subject to verified permitted data sources; no automation.
- [ ] P09 Sharing and creation packages: local import/export, guide/creation drafts, safe review.

## Planned / research only (not confirmed implemented)
- [ ] R01 Firebase optional account and cross-device sync; research actual auth, permissions and privacy before approval. Not required for local use.
- [ ] R02 Genuine shared team spaces, announcements/events/reminders/resources, team chat or Discord bridge; membership and permissions must be designed first.
- [ ] R03 Permitted chat-log research: potential manual story progression, money/item/activity summaries; do not implement parsing until allowed scope and actual log evidence verified.
- [ ] R04 Manual GTL/money tools, costs/valuations and planning; no scraper or automated actions.
- [ ] R05 More raid/event utility, contextual reminders and other approved existing-tool improvements.
- [ ] R06 Universal search / cross-tool contextual navigation (later).
- [ ] R07 Experimental Android development, local profile/manual backup transfer; separate optional platform scope, not required for desktop.

## Evidence and limits
Source: [prior recovery inventory](https://github.com/haqzo/PokeMMO-Companion/blob/f8fe8a5d88977605388fff0d4ecb0394e157bafe/docs/roadmap/09-BETA-RECOVERY-INVENTORY.md), [prior gameplay research](https://github.com/haqzo/PokeMMO-Companion/blob/f8fe8a5d88977605388fff0d4ecb0394e157bafe/docs/roadmap/10-GAMEPLAY-FIRST-DIRECTION.md), and owner-stated requirements in the project conversation. These are historical references, not authority to restore their rejected UI. The exact final unpublished Beta tree (base 7667145ebc9ec7c68474a99316065b8f5b4dacc7 plus native V2/refinement) has not been recovered in this environment; the list is a documented inventory, not an exhaustive source diff or proof of working features. Any omitted feature can be added during owner review. Previous prototype tests are not release evidence.

## Owner direction — 9 December 2026
ShinyBoard profile setup and connectivity should be a strong, prominent part of Companion, utilizing existing ShinyBoard identities and supported data so existing users gain meaningful value. The owner responded positively to the proposed cohesive main application and accessible floating workspace direction. Exact onboarding, navigation, workspace behavior, API permissions, feature scope and implementation order remain for joint review. No implementation batch is approved by this note.

## Owner selection
Owner approved beginning Batch 01 Connected Companion (U01/U08/P01–P05 read-only scope). See 14-BATCH-01-CONNECTED.md for implementation progress and remaining coverage. Other feature batches remain unapproved. Keep this list simple and update agreed requirements here. Do not mark an item completed without real verification and owner acceptance.

## Owner continuation — 10 December 2026
Keep ShinyBoard as the primary connected profile source; local character progress complements it without pretending to be provider or game data. Firebase remains R01 research-only, optional for later Companion-owned features; no active service or credentials verified in the reviewed branch. Owner explicitly selects P02 gym badges and league progress now, then U07 PvP/catch events with sprites and actual published rewards. U07 uses existing Live/news and source/reward research, not a second feed or community database. Preserve approved Dynamic Workspace; main window is the full management/reference experience, floating workspace remains compact and keep-above where supported. Recover older feature ideas in small verified batches, not wholesale old Beta restoration. See historical Event Hub specification in docs/research/2026-11-27-LIVE-CATCH-RATE-AND-EVENTS.md and reward contract in 12-PRODUCT-BLUEPRINT.md.

## U07 owner-approved continuation — 10 December 2026
Full Event Hub in main window; independent optional compact event dock available through existing workspace menu and pin customization, not another permanent ticker. Main and workspace navigation must remain independent (e.g. Pokédex dock while main Notes is open). Extend existing NewsService event snapshot and routes rather than duplicate data. Source and category filters are independent. Structured multi-prize rendering with species/variant, RP, item/quantity when mapped and original wording for unknown/conditional rewards. Initial curated official forum indexed snapshots (topics 202099, 202147, 202118), checked 2026-12-10; direct forum pages inaccessible in retrieval environment. No claim of complete/live automated ingestion. Future approved-source access, cache/freshness, edits/cancellations and community coverage remain outstanding. Preserve accepted island design, no auto registration or public release.

## Owner priority — living information and Home redesign (10 December 2026)
- [ ] U01 follow-up: after badges/Event Hub and remaining accepted features, redesign Home as a customizable dashboard using existing home.sections/home.shortcuts; optional widgets with show/hide, ordering, responsive sizes, sensible defaults and reset. Candidate widgets: current live reports, game clock/rotations, upcoming events, official updates, ShinyBoard, regional progress, favorites, quick tools, active timers and notes; no forced widgets or new permanent island controls.
- [ ] D01 source/accuracy inventory: audit species/form stats, typing, abilities, learnsets, evolutions, encounters/hordes/held items, items, game-specific calculator formulas, guide changes, event schedules and rewards, rotations and supported live/provider integrations. Track field-level source, last successful check, effective patch, temporary vs permanent changes, uncertainty and conflicting evidence; never assume mainline Pokémon rules are PokeMMO rules.
- [ ] D02 automated discovery and impact: existing Updates RSS already polls every three hours by default and detects changes to descriptions; extend approved sources for announcements, edits, PTS (separate), events and relevant provider changes. Maintain daily/weekly research audits as maintainer input. Detect diffs and route impacted records/formulas to evidence-backed validation; no bypass of source restrictions.
- [ ] D03 independently delivered reference data: reuse existing signed ReferenceUpdater, whose REFERENCE_INDEX_URL and REFERENCE_PUBLIC_KEY are currently empty. Establish an approved index/publishing and secure signing process (no secrets in repository), schema/coverage/checksum/diff tests, atomic activation/rollback and offline last-known-good. Data-only refresh should not require a new executable release. Review high-risk mechanics and uncertain changes before distribution; no unreviewed auto-publication.
- [ ] D04 user-facing freshness: unobtrusive last-checked, cached/stale/error indicators, local/official/community attribution, and actionable change history. One shared low-overhead refresh service; main/independent workspace use shared data and don't each poll separately. No gameplay automation, invasive capture or duplicate provider databases.

- [ ] U09 startup app-update prompt and easy signed platform-specific update flow: once per applicable version/session, shared main/workspace notification, notes, progress/retry, safe restart and rollback, preserve profiles; verify offline and Windows/Linux. Mandatory vs postpone policy awaits explicit decision.
- [ ] R08 later release preparation: investigate optional sprite pack/lightweight installation, authorized user assets and accurate fallback; retain normal sprite experience by default. Not part of Event Hub batch.

## 0.9.0 completion direction (10 December, owner)
Current visuals acceptable for feature work; do not treat as final release acceptance. Complete remaining approved functionality in grouped batches, then owner-led page/widget/toolbar visual review. Retain all original checklist entries, including partially delivered U09 and D01–D04. Public Companion profile/search and future R items are feasibility work until authorization, architecture and privacy gates are settled; no invented provider API or public service. Final release requires exact verified candidate, owner visual approval, safe update/install evidence, provenance, migration/profile preservation and synchronized announcements. No version bump or publication until explicitly approved.
