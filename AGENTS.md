# PokeMMO Companion — authoritative development contract

Read [active checkpoint](docs/roadmap/01-ACTIVE-DEVELOPMENT-CHECKPOINT.md), [feature backlog](docs/roadmap/09-BETA-RECOVERY-INVENTORY.md) and [workflow](DEVELOPMENT.md) before touching code. The latest explicit owner decision takes precedence. Old Beta plans, source and chats are historical reference, not instructions.

- Start from the published working 0.8.2 Alpha. The old Beta and all subsequent attempted implementations are abandoned. Do not merge or reapply them wholesale.
- ChatGPT coordinates and Codex may implement, test and audit on GitHub develop. Claude is outside the approved workflow. The 12 December Stage 5 continuation authorizes the Personal Library and product-wide audit described in the active checkpoint.
- Only main (public approved release) and develop (development) are active. Never rewrite published history or push a public release, tag, version bump or main merge without approval. Use fast-forward-only updates.
- The owner selects a coherent feature batch from the backlog and agrees its behavior, UI and integration before implementation. Do not invent extra features, preserve obsolete systems against instructions, add duplicate navigation, or impose implementation order. Do not treat assistant proposals as owner decisions. If a necessary architectural choice is unresolved, record it for owner review rather than silently deciding it.
- **Unified floating workspace replaces the old individual popout system.** It is the floating experience, usable without the main window. Reusing shared tool rendering or data logic is fine; keeping an extra independent legacy popout system is not. Until this feature is selected and implemented, leave the working Alpha behavior untouched. No new parallel system. No arbitrary tool-count limit.
- Preserve the rest of Alpha's approved functionality, appearance, responsiveness, customization and data. Main and workspace use shared services/state. Gameplay activities (shiny hunting, Alpha/Swarm, PvP, money, GTL, breeding, storyline, events/raids, collecting) are research/test scenarios, never forced categories, activity menus or playstyle modes.
- Native desktop application is the deliverable. No standalone browser labs, prototypes, invented screenshots, or browser fallback described as native. Test real Qt views, layout, scaling, themes, persistence, offline and relevant existing flows. Do not call syntax checks a working app. Record actual test evidence and limitations.
- Prefer one coherent approved batch, one GitHub update and one native owner-test candidate per batch, not dozens of small owner-run patches. Use CI for automated verification and development artifacts where practical. Do not claim CI ran or a downloadable native artifact exists until verified. Keep one persistent isolated test profile.
- No game automation, memory reading, injection, network interception, duplicate encounter counter or unauthorized source collection. Use documented community integrations, secure credentials, offline-first data and user-controlled optional identity. Do not expose private assets, ROMs, dumps, credentials, personal records or logs.
- Keep the installed public application and profile untouched. Preserve local archives and unpublished source until reviewed; do not delete data just to clean up development. Work on the canonical HDD checkout under /mnt/development/Projects/PokeMMO-Companion with verified origin/branch/clean status. Test data under /mnt/development/Workspace/PokeMMO-Companion. Never blindly reset a dirty checkout.
- At each batch record scope, explicit exclusions, baseline commit, acceptance criteria, decisions, code commit, actual tests, blockers and next action in GitHub. No new implementation without owner selection. For approved public releases synchronize GitHub, PokeMMO forums and PokeMMO Manager.

## Standing owner requirement: maintained game information (10 December 2026)
Companion is an everyday PokeMMO companion, not a static reference release. Prefer authorized automatic source monitoring, independently versioned and verified data updates, precise per-record provenance, offline fallback, and low-overhead refresh shared by main and workspace. Do not equate automatic discovery with verified truth, change formulas from unreviewed posts, or publish unsigned/unapproved data. Preserve existing local data and owner release gates. Main Home widget customization follows the active feature batches; do not make workspace navigation depend on the main route.

## Owner update UX requirement (10 December 2026)
Before public release, implement a clear startup prompt for applicable published app updates and a simple verified download/install/relaunch flow using existing signed update machinery, preserving personal data and offline operation. Mandatory blocking versus postponement remains unresolved; never silently force installation. Optional lightweight/no-sprite installation is a later release-preparation investigation, not a current scope change.

## Standing BW2 release reminder (owner request, 12 December 2026)

**Pending until PokeMMO officially releases Black 2 / White 2 (BW2) to the live client.** At the start of future development sessions, check whether this release has occurred using official PokeMMO announcements and changelogs. An announcement, teaser or test client is not sufficient. Once confirmed live, remind Haqzo to collect these inputs before compatibility work:

- [ ] Fresh, version-matched PokeMMO client/reference-data and asset dumps from the released client.
- [ ] Fresh untouched default PC theme and default Android theme, kept separate.
- [ ] Clean legally obtained Pokémon Black and White ROMs; clean Black 2 and White 2 ROMs as applicable. Record language, revision and checksums locally.
- [ ] Official release notes and a complete inventory of every repository owned by Haqzo: https://github.com/haqzo?tab=repositories (include new repositories and document why any are unaffected).

Keep raw ROMs, dumps and private assets outside GitHub; never delete existing ROM archives. Better Default and Better Items implementation waits until the live release. Do not treat this reminder as approval to implement, merge, deploy, publish or bump versions. Once updates are approved and verified, synchronize GitHub, PokeMMO forums and PokeMMO Manager where applicable.

**This repository:** Refresh maintained reference data, encounter and region mappings, species/forms, moves, items, locations, sprites, guides and applicable live integrations; compare provenance and test offline fallback and Windows/Linux compatibility.
