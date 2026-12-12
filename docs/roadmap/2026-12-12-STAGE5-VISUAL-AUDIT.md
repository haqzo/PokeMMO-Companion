# Stage 5 visual audit — 2026-12-12

Owner requested the latest Actions recordings, all main pages and widget refinements. Stage 5 only; no release approval; Personal Library v2 research only. Base 2e10cdde76a48f123e72ee522aa8baaea6fee9b2; public main e524478; isolated PC candidate 67e7ab2 remains unchanged.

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
