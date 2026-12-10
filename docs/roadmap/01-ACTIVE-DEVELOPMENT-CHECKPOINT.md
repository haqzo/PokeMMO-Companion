# Active checkpoint — clean restart, 9 December 2026

## Current state
Owner requested a complete restart from the working published 0.8.2 Alpha, discard the rejected Beta implementation and review a simple list of its features before selecting batches. Do not restart the old Beta refinement or create a parallel workspace system. The first proposed workspace commit 8fc4fc15d5b3d4f8b962c07d8cbeb1b06765531b was never attached to develop or main; do not adopt it.

## Verified baseline
- Release tag v0.8.2 resolves to 1c0618f7572e9f73169ae11d88375642799b5dbf.
- main e524478a2dce2250aa2f75f5ed43fb936db79081 is unchanged.
- Previous develop f8fe8a5d88977605388fff0d4ecb0394e157bafe: recursive tree comparison against main (both complete) shows all shared files identical except README.md. Main alone has RELEASE-SOURCE. Develop retains 215 additional development-only files. Runtime trees companion 56303d2f07eda9589ae52781cd3b29b31b358646 and ui d85313917c0f1b95e1f8785e8a9d45c990b0010c are identical. Therefore no runtime rollback or force push is needed; retain the development tests.
- This restart commit updates only the authoritative instructions, workflow and feature backlog; no runtime changes or version bump. Read AGENTS.md, DEVELOPMENT.md and 09-BETA-RECOVERY-INVENTORY.md. Old gameplay-first document is superseded; previous research remains accessible in Git history.

## Next action
Owner approved beginning Batch 01 Connected Companion. Read [Batch 01 contract and status](14-BATCH-01-CONNECTED.md). First runtime slice in development; no candidate promotion or public release. Batch 00 owner-device and full-size transfer checks remain outstanding. Read [living application map](11-APPLICATION-MAP.md), [review blueprint](12-PRODUCT-BLUEPRINT.md) and [Batch 00 evidence and blockers](13-BATCH-00-RECORD.md). Owner strongly favors ShinyBoard profile and connectivity, and responded positively to cohesive main/workspace direction; see backlog. Linux packaged Alpha audit executed in isolated native Qt environment; all 17 popouts in all three modes opened and 47 main routes captured. Further functional audit and reusable owner-test verification remain. No runtime changes. Unified workspace must replace old popouts only after specific feature approval.

## Outstanding limitations
Exact final old Beta source unavailable remotely; earlier materialization failed. Backlog is based on documented feature inventory and owner requests, not a complete source comparison. No access to owner PC: old local build/test folders and archives were not deleted; preserve them outside active work until owner can inspect. Only main and develop are active; obsolete showcase, hotfix and research branch refs remain visible because GitHub connector cannot delete refs. Their history is retained (showcase ancestor of main; hotfix and research ancestors of develop via 340ff88b9971e34cb6cf44bf1b8afeffae78b14b). Do not remove branches without verifying unchanged tips. No native test performed for this docs-only reset. No public release or announcement.

## Batch 00 follow-up (9 December 2026)
Native CI and isolated Linux owner-launcher smoke passed in run 48342118949; small GitHub artifact transfer into ChatGPT verified. Completed 47-route 1280×720 sampled-control sweep (1,485 checks). See Batch 00 record for remaining limitations. Owner desktop verification still pending. No new product feature batch approved.

## Current Batch 01 refinement
Prior connected foundation passed complete native CI run 48396277640. Owner approved U03 three-view main-window Summary consolidation; see Batch 01 record. Current revision is in development; no promoted candidate or public release.

## Current P03 implementation
Summary polish native CI 48401497403 passed. Owner requested continuation. Implemented optional OS-vault authorization and startup restoration as part of Batch 01; native and actual isolated Linux wallet tests pending. No main/release changes or candidate promotion. See Batch 01 record.

## Current integrated verification
Authorization revision a03e267 passed full native CI 48402638954, 74 backend tests and actual isolated Linux wallet smoke. Owner requested continuation. Follow-up credential failure handling and broader Windows/backend regression pending. See Batch 01 record. Owner candidate remains unpromoted; actual authorized provider and desktop/package verification outstanding.

## Owner test readiness gate
Latest integrated Linux CI passed (85 backend tests, native UI and wallet); Windows wallet/clean install passed but regression failed (301 passed, 8 failed, 8 skipped). Targeted follow-up to preserve layout/drop-zone and correct test assumptions is underway; candidate remains original Alpha pin. See Batch 01 record. Owner approved guided hands-on test after verification. No public changes.

## Current Linux-only owner review
Owner installed PokeMMO Companion Dev. Linux retry 48414545116 passed; Windows retry 48414545200 reached 308 passed, 8 skipped, 1 CSP-incompatible test-harness failure. Corrected the polling assertion without weakening CSP. Pinned exact Linux-tested runtime 952627d9c7fecb20394aee1fd0b333c8e7db2d2c for isolated owner review only; not cross-platform readiness or Batch 01 completion. New pointer launch smoke, Windows regression retry, actual KDE/Wayland and authorized ShinyBoard review remain gates. No public release or Batch 02 implementation.

## Owner feedback received
Exact Linux candidate preparation and actual desktop launch succeeded; initial owner review positive. Real ShinyBoard identity connected and UI reported wallet save. Restart restoration remains unverified. Exact candidate launcher CI passed; Windows retry remains one Quick Access ordering test (308 pass, 8 skip); adjust expectation to actual drop position and persistence. Owner requests Settings consolidation and accessible side workspace; see blueprint for proposed combined Batch 02 scope, awaiting explicit agreement. Candidate unchanged. No runtime edits or public release.

## Workspace live-strip refinement
Owner likes proposed workspace and requests Alphapedia-style actual game clock and live Alpha/Swarm sprite ticker in marked launcher space, also relevant to main Companion. Recorded refined W06 and optional U07 Home/Live overview in blueprint; no implementation or new candidate. Existing live data source and release boundaries preserved. Await agreed Batch 02 contract.

## Batch 02 implementation started
Owner approved slim compact toolbar and workspace/settings direction, with shorter live strip. First native slice changes actual Qt floating entry points into one dockable workspace; reuses existing tool renderers. See 15-BATCH-02-WORKSPACE.md for scope, tests, limitations and remaining work. Batch 01 owner candidate remains pinned and published Alpha untouched. No new candidate yet.

## Batch 02 verification and Settings slice
First backend/clock tests passed; native failed waiting for the focused Type Matchups matrix. Follow-up tests actual focus switch, captures and audits all 17 tools and 48 main routes; six Settings groups with old deep links and compact workspace configuration. See Batch 02 record. Retry pending, no previews verified yet, no candidate promotion.

## Native review and corrective pass
Workspace native interaction passed, 17/17 tool render checks and 45/48 main checks. Actual captures retrieved; two Dex inventory timeouts and intentional damage route redirect handled in retry. Compact ticker counts/sprite/footer and closing explanation refined. Expanded safe action checks added. No promoted candidate; remaining workspace features and full verification pending.

## Owner handoff and compact launcher correction
Recovered owner context from the complete prior transcript, four supplied references and the 52-second screenshot-review recording. Owner rejects the current native launcher styling, prefers the earlier compact concept: readable sprite/species, secondary location hint when space allows, short bounded ticker with independent ring and integrated Alpha/Swarm totals, Alphapedia-like clock on the right, no thicker toolbar. Keep 32px/430px nominal standard targets, hide lower-priority shortcuts before clipping persistent status, all 17 tools still reachable. This corrective slice is a design interpretation, not owner approval or a verified preview. Native run 48432871078 passed backend, wallet, clock and workspace interactions but all 65 broad audit cases failed immediately; likely raw QWebEngine numeric result passed to Python range, now explicitly converted and failures printed with types. Add actual element-bound and name-width assertions. Previous Windows run 48431134917: 307 passed, 2 failed, 8 skipped; latest retry still in progress at review. Remaining pages 1–6, orientation, customization, theme-aware Qt chrome, restore, native/Windows and KDE owner review remain gates. No changes to main, release, or pinned 952627d owner candidate.

## Integrated Batch 02 experience pass
Owner approved integrating dynamic modernization into Batch 02 and subsequent existing batches. Earlier 91e4a94 Linux native and Windows regression green (Windows 309 passed/8 skipped). ba08018 adaptive timers/saved arithmetic verification started; follow-up unified startup, 95% default workspace opacity, app-wide independently configurable notifications and compact native toast layout. Preserve public main and owner candidate; new verification pending. See Batch 02 record for exact remaining work.

## Dynamic integrated alerts
5656cb6 passed Linux native and Windows regression; captured real integrated Alpha/Swarm test notifications, temporary expansion, queue, independent routes, report opening, hidden fallback. Follow-up adds collapsed activity animation, concise elided labels and layout persistence safeguards. Continue Batch 02 pages, adaptive sizing and personalization after verification. Main and owner candidate unchanged.

## P02 regional badges — owner-selected continuation
Baseline c2410ad (compact Showcase native/Windows verification in progress when work began). Complete recursive tree inventory returned 4,895 entries, not truncated; reviewed current profile/run/backup/API sources, active roadmap and targeted historical build/design/research documents; not a line-by-line audit of all bundled data/assets or the unrecovered old Beta. Existing regional milestone outlines contain 40 gym names. Add a main-window Profile progression section for the selected local run, five regions, 8 explicit badges per region and independently marked league completion. No automatic inference from walkthrough steps, ShinyBoard or game account; no new profile/account system. Add schema v10 with isolated character marks, duplicate/backup/merge remapping and strict API validation. Badge artwork not verified in the tree; generic numbered/check progress markers are deliberately not presented as official artwork. Native audit exercises actual clicks and video; backend tests cover isolation and backup. Owner requests U07 next after badges, not implementation yet. No promotion or public release; new revision pending verification.

## Owner priority: living data and customizable Home
Owner approves Event Hub direction and requests a complete customizable Home redesign after current features, plus continuous PokeMMO accuracy and as much safe automatic data updating as practical without executable releases. See D01–D04 and U01 follow-up in backlog. Audited actual NewsService, ReferenceUpdater, AppUpdateChecker, existing Home section preferences and source register. News polling exists (default 3h; title/date/link and description hash only); signed data update machinery exists but is disabled by empty approved index/key constants; Home already supports section/shortcut selection. These are foundations, not proof of complete live accuracy. Event Hub commit 80b789485e3feb9de1f5dd09b20d844d74015a11 exists but was not attached to develop at inspection; preserve it for review/integration. No runtime changes, release, or candidate promotion in this requirement-only checkpoint.
