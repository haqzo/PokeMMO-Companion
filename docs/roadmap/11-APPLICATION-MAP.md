# Living application map — 0.8.2 Alpha
Date: 9 December 2026. Runtime baseline: published tag v0.8.2 (1c0618f7572e9f73169ae11d88375642799b5dbf); develop d0ee4dea2adb75efeaa86908041ac9ab4b27fc5d. This describes the current native application, not the rejected Beta or an approved redesign.

## Evidence and coverage
Verified the two supplied packages against GitHub release asset SHA-256 values; launched the Linux AppImage extracted, with a persistent isolated synthetic profile, Qt 6.10.2/xcb in Xvfb/Openbox, 1600×1000 software-rendered desktop. Native screen captures, local Qt renderer control inspection, UI input and native window manager resize/close. 47 main route visits, all 16 Settings sections, all 17 popouts in each of 3 modes (51 render cases), 9 Charizard detail tab/chip openings, and 14 representative action checks. These are rendering and sampled interaction results, not exhaustive functionality passes. Some route visits preserve the preceding tab (news/events, breeding); explicit All and Preview actions confirmed those content views. Expanded My Guides, Locations, Calculator and Timers required a longer content-ready wait and passed on retry. External feed disabled, no PokeMMO process, no authenticated services. No user profile touched. Raw captures and inventories retained in the ChatGPT conversation evidence archive, not published in the repository.

## Navigation and existing behavior
| Destination | Current surface and routes | Preserve / investigate |
|---|---|---|
| Home | #/home; customizable cards, monthly roamers, live reports, official news/events, quick access, optional guide and favourites. #/news and #/events share an archive/filter; article/event detail. | Keep dashboard configuration, source age and uncertainty; improve card proportions and context (U01/U07). |
| Pokédex | #/pokedex; search, Gen I–V, sorting, filters, density, normal/shiny/static/animated, favourites, availability report; #/pokedex/6 opens modal. 649 reference species, not in-game owned count. | Keep reference/availability distinction; preserve controls; U02. |
| Pokémon detail | Summary, Moves, Base Stats, Wild Locations, Evolution Tree, Type Matchups; registration, Breeding, Notes & Box chips; favourite, pin, popout. | U03/P04/P05; existing contextual links first, no duplicated summary. |
| Type matchups | #/tools/typechart; full/focus, orientation, attack/defense, comparison. Same route accessed from main sidebar and Tools. | U04; keep chart calculations and alternate view. |
| Notes | #/tools/notes; active/archive/trash, editor, tags, links, markdown, colour, pin, duplicate/export/popout. | Keep local content and contextual links; note creation/save/reopen tested. |
| Collection | #/collection and #/collection/showcases; local My Pokémon/Box and showcase editor. Legacy tool routes redirect. | P02/P04/P05; do not overwrite local entries with imported ShinyBoard data. |
| Tools | #/tools; cards grouped Battle & Stats, Breeding, Planning & Hunting, Collection & notes; recent teams/plans; pin and popout actions. | Preserve grouping as current baseline, not a future playstyle model; reduce duplicate visible entry points if approved. |
| Live | #/live/reports, /phenomena, /legendaries, /cave; report history/filter, source state, estimated timers, test notification, Phenomena reference, monthly rotations/caught per character, cave manual observations. | U07/W06; keep attribution, opt-in and uncertainty. No live confirmation in this environment. |
| Guides | #/guides; All guides, Storyline and My Guides. #/guides/storyline; per-character runs, browse without run, region progress; #/guides/mine custom checklist/editor/import. | U06/P02/P09; extend existing character-run identity instead of duplicate profile records. |
| Settings | #/settings/<section> (16 sections below). | U08/W05/P01/P03; consolidate only after agreement, preserve preferences. |

Sidebar is Home, Pokédex, Type matchups, Notes, Collection, Tools, Live, Guides, Quick Access, Settings. Alt+1–8 follow main destinations; Ctrl+, opens Settings. Quick Access pins/reorders tools, pages and species; current guide step can be pinned. Existing popout footer Open in main is a handoff, not independent workspace navigation. Navigation includes shared routes rather than duplicate data stores.

## Tools inventory
| Route under #/tools | Existing purpose |
|---|---|
| typechart | 17-type chart and offensive/defensive calculations; Pokémon comparison |
| natures | 25 natures; stat filter |
| stats | Species, level, nature, IVs/EVs → calculated stats |
| breeding | Preview parents/offspring, Plan tree/costs, Egg Moves; saved pairings/plans, import/export |
| team | Six-slot battle team editor and coverage, saved teams |
| ev | EV and horde planning, regional species/results |
| catch | Species, HP/status/time/ball conditions → estimated capture chances |
| calculator | Arithmetic and keyboard input |
| timers | Named countdowns, presets, repeat, sound, notifications |
| items | Item Library, filters/search, item detail; 2,087 items displayed in tested default data |
| notes | Local tagged and linked notes |
| box / showcase | Redirect to Collection |
| locations | Regional location directory, encounters, filters, location detail/map |
| links | Categorized websites/bookmarks, opens external browser |
| damage (legacy) | Removed-route notice, redirects; not a current tool |

## Floating windows
The current POPOUT_TOOLS registry has storyline, pokedex, reports, phenomena, typechart, breeding, legendaries, cave, natures, notes, items, showcase, customguide, locations, box, calculator, timers. All 17 opened in Compact, Standard and Expanded in real Qt; standard resized to 480×650 outer pixels, other modes resized to listed preset dimensions. Window manager geometry was controlled; natural preset sizing on KDE remains unverified. Title bar pin/mode/window opacity/lock/minimize/close; body footer background opacity/text scale/open in main. Per-tool mode and geometry saved. Storyline, notes, guides and collection have meaningful empty states; real synthetic character/note content visible in later mode passes. Compact and expanded forms do not all present identical controls: preserve useful purpose-built responsive bodies, not miniature copies of full pages. Unified workspace must replace these independent windows once approved; no change in Batch 00.

## Settings inventory
| Section | Current purpose |
|---|---|
| appearance | Six built-in themes, custom color groups, save/import/export, contrast/reduced motion/stat bars |
| layout | Text/interface scale, weight, density, padding/gaps, borders/corners |
| sprites | Global motion and per-context normal/shiny/animation/size preferences |
| performance | Lightweight/Balanced/Full/Custom controls |
| home | Enable/reorder sections and community link |
| language | English, Spanish, Simplified Chinese and language-button preference |
| startup | Game launch detection, startup/exit/watch integration |
| windows | Qt capability report, backend, close behavior and per-tool modes/sizes/pin/lock/background/window/text |
| shortcuts | Configurable local shortcuts and capability explanation |
| notifications | Per-report delivery, toast placement/duration/opacity, history |
| sources | Alphapedia opt-in, source/timing/history/news controls |
| guides | Active character run, run management and walkthrough import |
| updates | Official news/reference/application update settings and checks |
| backup | Backup/export/restore settings and saved backups |
| data | Optional private imports and artwork/data diagnostics |
| about | Version, runtime, credits, support, diagnostics and policy |

## Observed strengths and design questions
- Alpha already has shared local data, linked notes, character runs, saved battle teams/plans, customizable navigation and theme tokens. Do not rebuild these systems.
- Dashboard card density varies with content; empty states differ across tools. Some large main views have deliberately compact content and unused space. Evaluate at multiple sizes rather than force fill.
- Pokémon detail uses tabs/chips and a modal, not the proposed two-column future summary. Preserve underlying information and actions.
- Local My Pokémon/Showcases, per-character guide progress and legendary tracking have no prominent shared personal identity; connected profile should reuse existing records.
- Several Tools cards duplicate routes already reachable in sidebar or Collection; this is a discoverability/design question, not necessarily duplicate backend functionality.
- Existing native window controls are powerful but spread across per-tool preferences. Future W01–W06 must preserve equivalent functionality and establish a simpler interaction contract.
- Feed-off and unknown-data states are explicit. Do not fill empty or stale data with speculative values. ShinyBoard connectivity is not tested yet.

## Next audit coverage
Functional matrix for every control, valid/invalid calculations, save/edit/delete/restore/import/export with synthetic fixtures, detail routes and cross-links, theme and language combinations, keyboard/focus, all native geometry/pin/opacity/restart behaviors, populated and error states, performance, Windows/KDE and actual gameplay context. No claim these are all passed. See the Batch 00 record for test evidence and delivery limitations.
