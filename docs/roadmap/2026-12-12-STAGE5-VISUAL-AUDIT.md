# Stage 5 visual audit — 2026-12-12

Owner requested the latest Actions recordings, all main pages and widget refinements. This entry records the earlier visual-audit checkpoint. The owner subsequently approved [Personal Library implementation](01-ACTIVE-DEVELOPMENT-CHECKPOINT.md#active-stage-5-continuation--12-december-2026). Base 2e10cdde76a48f123e72ee522aa8baaea6fee9b2; public main e524478; isolated PC candidate 67e7ab2 remains unchanged.

## Evidence at base
- Full native showcase 49008762710: success; Linux xcb synthetic fixture 110 passing surface cases, 732 valid screenshots, 462 recorded actions. Main and toolbar recordings plus Hub workflow artifact.
- Windows desktop capture 49008762524: success; Windows synthetic fixture 108 surface cases, 691 screenshots, 449 recorded actions.
- Gameplay 49008762523: Windows and Linux each 5 failed, 53 passed, 8 skipped. Native preflight Linux workspace failed at 360px report-name width; other surface capture succeeded. Independent widget Windows passed, Linux pending at initial check.

## This batch (CI required)
- Keep icons-only default; explicitly exercise auto sidebar preference. Location responsive assertion measures actual explorer width; compact Summary art test uses actual frame while preserving form/shiny checks.
- Share species art renderer without importing the Pokédex grid from Home. Prune detached artwork observers; event list/home/compact only fetch displayed primary reward art, detail still loads targets and all prizes. Keep cached Pokédex list test and bounded Home detail requests. No new provider traffic.
- Reduce horizontal narrow-toolbar padding/gaps and art size only at 336–390px, preserving larger art elsewhere, count/ring/clock and shortcut. Existing native >=35px name assertion retained. Align Event Hub card actions without modifying widgets.
- Fresh regression and native CI required; do not promote or publish on the basis of previous artifacts.

## Additional captured defect
- The original main-23-tools-market.png shows a literal null below the disconnected dashboard: native DOM append converts null to text. Omit the absent history node instead. Add a browser regression against the stray text. Hub QA requested on this follow-up; no external provider fetches introduced. Windows captures over a busy runner background show glass readability needs owner testing at intended opacity; do not silently change the approved preference.

## Next owner review
Review main pages, Settings toggles, independent horizontal/vertical modes, real menu sizing, synthetic vs connected state, profile banner fallback, collection/notes empty states, market graph history and footer contrast. Broader layout redesign, extra news/event widgets and Personal Library concepts are not implemented. Full native/packaged and owner PC evidence remain required.

## Follow-up after exact CI results
- 6b5e58b gameplay run 49014169966: 97 passed/2 skipped then 55 passed/8 skipped/3 failed on each OS. Location resize and Summary size tests now pass; the remaining cache test reaches the actual filter-reuse assertion, and Home no longer imports the Dex module. The sidebar test polled before DOM mount. Linux native workspace step now passes; Windows native workspace step failed, full surface jobs still in progress (Windows log not yet available).
- 2994443 Hub QA 49014443540 passed both OS (stray null regression included).
- This follow-up retains cached card DOM only when connected marks are unchanged; actual route exit still clears card cache. Guard late ShinyBoard callbacks; avoid loading character lists from sidebar if no active character; refresh after actual settings sync. Real sidebar button toggle regression uses mounted DOM and restores fixture settings. Respect OS reduced-motion preference for live report rotation and test pure rotation guards. No new launcher, news categories, Personal Library implementation or provider requests. Re-run gameplay and full native/market gates on exact follow-up revision. PC candidate unchanged. 

## Adaptive toolbar follow-up
The narrow information-first ticker previously expanded over the normal shortcut area, changing the clickable report region as the pointer entered. Measure the actual normal horizontal layout, then keep the single report callout anchored at its measured width on idle; do not change native geometry, existing rail behavior, label settings or widget placement. Add a native 430px context-menu resize + idle/reveal bounds check, alongside the existing 660px multi-report check. Run the independent clock/rotation test in the gameplay matrix. Guard a late ShinyBoard result by the actual grid identity, allowing live marks to update even when the same grid is behind a Summary. No optional headline renderer selected; the research interaction remains undecided. Current CI and native media must be rechecked before candidate promotion.

### Native tour fixture correction
The previous Windows tour failed its late three-report glance assertion. Its second synthetic swarm was seeded 18 minutes old against a 20-minute default lifetime, making that assertion time-dependent after two minutes. Both synthetic swarms now start fresh (60/120 seconds old); normal expiry behavior is unchanged and remains tested separately. Timeout diagnostics record counts, viewport, glance state and focus. Re-run native preflight; do not infer Windows readiness until the exact runtime and test revision pass.
