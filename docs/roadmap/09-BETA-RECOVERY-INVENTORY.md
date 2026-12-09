# Alpha to previous Beta — recovery inventory (9 December 2026)

This is the initial evidence-based inventory, not a new feature batch or a claim that the old Beta is ready. The owner chose Alpha as the new active baseline. Preserve useful feature work but reintroduce it one coherent, approved increment at a time.

## Sources and confidence

- Actual public Alpha code: v0.8.2 tag `1c0618f7572e9f73169ae11d88375642799b5dbf`. Main and pre-recovery develop share identical runtime Git trees. Alpha already has eight primary navigation entries (Home, Pokédex, Type Matchups, Notes, Collection, Tools, Live, Guides), configurable Home sections, individual native floating tools and sizing presets, six built-in/custom theme support, offline data, live sources, collection, guides, calculators, timers, notes, backups and signed update checks. Do not count these existing capabilities as new Beta features.
- Cumulative Round 7 patch: 73 changed paths against unpublished `7667145ebc9ec7c68474a99316065b8f5b4dacc7`. Rounds 2–6 are superseded by Round 7. V2 contains the same patch, an integration script, five connected-provider payload modules plus CSS, tests and scope notes. The subsequent native refinement script edits the V2 source and adds CSS/testing changes.
- Owner ran V2 and the refinement natively; recordings show layout, navigation and integration problems. Owner prefers Alpha usability and liked many of the new workspace capabilities. V2 recorded a real ShinyBoard collection in the visual review; that does not verify all provider or team flows.
- Exact unpublished base and final refined tree are not available in GitHub or this environment. Full base ZIP materialization failed due to inaccessible raw bytes. The table covers identifiable changes and prior owner decisions, not a complete file-level diff against the final Beta. The first subsequent recovery action must compare the exact local final Beta tree, including base-only changes and uncommitted work, before porting code. Audio feedback was not reliably transcribed; do not invent it.

## Feature candidates — not yet approved for a particular implementation batch

| Area | Alpha baseline | Previous Beta evidence / candidate difference | Recovery decision |
| --- | --- | --- | --- |
| Native launcher | Individual popouts and quick access, existing presets | Dock/Qt shell, launcher registry, rail fitting, horizontal/vertical orientations, Mini, expanded launcher, overflow | Preserve wanted capability; reimplement selectively against native Alpha. |
| Workspace tiling | Individual floating windows | Multiple tiles, drag-to-split/swap, equalize/reset, independent windows, saved layouts | Keep capability; verify minimum pane sizes, resize behavior, restoration, native focus and placement. |
| Workspace pages | Existing floating tool settings | On-demand multiple workspace pages (1–6), rename/reorder/remove, icon-only or optional labels, page/pin preferences | Keep as recovery candidate; verify all persisted settings and page transitions. |
| Workspace controls | Existing opacity/theme/text/sprite controls | Launcher thickness, positioning, keep-above, lock, collapse/hide, launcher-only, spacing, shortcuts, settings/presets | Preserve useful controls, no clutter or loss of Alpha preferences. |
| Live launcher | Existing reports and time indicators | Separate clock, rounded countdown rings, active report cap/overflow, rotation slot, expiry and previews, alert history | Salvage behavior, review exact visual design; five-slot cap/6.5s interval were implementation choices, not fixed owner requirements. |
| Home | Existing customizable sections, live/roaming information | Interest-based dashboard defaults, additional widgets, connected collection, character, dex progress, guides, community | Extend Alpha layout without forcing extra cards or story-heavy defaults. |
| Pokédex | Existing catalog, filters, sprite controls and summaries | Prior owner-approved card columns/animation/visible-art refinements and compact filters; connected species context | Compare full base for exact improvements; no gratuitous redesign. |
| Pokémon summary | Existing summary and calculator/reference links | Prior improved two-column summary, personal collection/hunt/goal context | Retain approved layout improvements; test all widths. |
| Type Matchups / compare | Working 17-type chart, focus, checkers, comparison and responsive floating views | Round 7 optional floating comparison and new layout changes; Beta recording unreadable at narrow width | Preserve Alpha chart behavior and readability first; optional comparison only when sufficient room. |
| Locations | Existing Location Explorer | Responsive card refinements, contextual connected routes; Beta layout issues | Preserve Alpha usability; reintroduce only verified improvements. |
| Guides / import | Five regional walkthroughs, custom guides, timers | Import preview/pagination/review, sharing/creation packages, guide routine/QoL changes | Recover useful import and guide workflows; no duplicates. |
| Events and Live | Existing news, seasonal/live information and reports | Event discovery hub, ranked reward parsing, prize art and filters, alert history | Consolidate logically; do not create extra destinations without need. |
| Setup | Existing skippable welcome/setup | Interest-based recommendations, optional connected identity, workspace preferences, character choice and progression | Extend existing setup; optional, integrated, no duplicate onboarding. |
| Personal trainer | Existing local collection/manual progress | Profile, characters, avatar/banner crop/reposition, stats, playtime baseline, badges/league completion | One coherent experience; retain privacy, per-character isolation and migration safety. |
| ShinyBoard account | No production personal connector in Alpha source | Read-scoped personal API, account/character mapping, cached data, session credentials, optional refresh; legacy association coexistence | Recover connector with a single account model, secure credential storage and user control; no duplicate account screens. |
| ShinyBoard collection | Existing manual My Pokémon/Shiny Showcase | Paginated read-only collection, character/search filters, catch detail, cached totals, Home/species context | Integrate into existing collection/profile/reference surfaces. Preserve local entries. |
| ShinyBoard hunts/goals | Existing manual notes/planning | Read existing hunts/goals and show contextual species links | Keep as integration, not another encounter counter. Writes and full cross-tool interactions remain unqualified. |
| Teams/community | Existing team builder and resource links | Local private team/recruitment records, authorized read-only provider team summary/roster | Distinguish battle teams, community membership, private planning and authorized external data. Actual shared membership/collaboration not implemented by private records. |
| Leaderboards/Shiny Wars | Resource links | Official service in isolated native dialog or official link fallback | Complement official service; no competing rankings database. Check authorization and site compatibility. |
| Activity/statistics | Existing local data and notes | Opt-in local activity review, parser, descriptive totals, profile metrics | Keep privacy and evidence limits; no game automation or raw chat publication. |
| Sharing/creation | Existing local import/export | Creation packages, guide import review, draft sharing | Recover selectively; no remote publishing or unapproved cloud service. |
| Settings / theme | Existing rich theme editor and scaling | More workspace/personalization controls, stylesheet overrides, route changes | Restore shared Alpha styling; verify all surfaces, actual dimensions and text scaling. |
| Architecture | Native Qt + existing embedded UI | Connected module/API/routes/state/native prompt, navigation registry, compatibility routes, additional CSS | Reuse safe service logic and tests after reviewing full base; do not reapply whole patches, duplicate services, or port rejected navigation as-is. |

## Known rejected behavior and incomplete implementation

- Owner rejects the Beta's overall UI experience: excessive overlapping pages, navigation layers, inconsistent theming, wrong page routing, unintuitive sizing, unreadable tools and desktop content squeezed into floating panes. Do not narrowly treat this as one menu bug.
- Previous refinement explicitly retained secondary sidebar links and tests expecting them. That does not meet the owner's feedback. The original Beta tests are evidence, not the new acceptance contract.
- Session-only connector supplemented a legacy association; production secure credential unification, migration and single service not qualified. Provider writes, live goal/report cross-matching and online team collaboration not complete. Do not advertise them as complete.
- Prior fixtures/syntax/backend checks do not prove native responsiveness or functionality. Verify the actual app against Alpha before owner acceptance. No web prototypes.
- Alpha remains released. No version bump or feature batch in this recovery checkpoint.

## Acceptance record template (update this file and the active checkpoint for every increment)

Record owner-approved scope and unchanged Alpha behavior; exact starting and resulting commits; changed files and reasons; actual native main/popup views tested at default/minimum/expanded sizes; navigation, resizing, tiling, theming, settings persistence, offline/online/error cases and regression checks as relevant; actual test commands and counts, real native screenshots when available, limitations and rollback instructions. Label evidence as implemented, automated-tested, native-tested, or owner-accepted. Unverified is never marked verified. Use develop as the only active development branch. Before reintroducing features, review full final Beta source and reconcile this table; no arbitrary port order imposed.


## Owner clarification — 9 December 2026

Gameplay activities are not UI categories or modes. Prior Beta interest-based dashboard/setup/preset ideas are not automatically approved. Personalization means optional user control of existing useful views and contextual integration, not requiring a player to select a playstyle. [Current gameplay-first direction](10-GAMEPLAY-FIRST-DIRECTION.md) supersedes conflicting proposals.
