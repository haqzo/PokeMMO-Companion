# Product blueprint — review draft
9 December 2026. Owner supports cohesive main application and more accessible unified workspace, with strong prominent ShinyBoard integration. This is a design review draft, not permission to implement features.

## Agreed boundaries
- Published Alpha remains protected; native app only. Keep working tools and customization. Gameplay scenarios are not navigation modes/categories.
- One shared data and service layer; main application and independently usable floating workspace. W01 replaces the old individual popout system, never another competing system.
- ShinyBoard profile setup and connectivity are a strong part of the product. Use authorized supported APIs and existing identities, preserve offline/local use. Alphapedia remains source for its reports. Do not create competing public profiles, rankings or encounter tracking.
- All existing backlog entries remain candidates. Feature behavior, exact UI, scope and implementation order require owner agreement.

## Proposals to review, not approved
Keep recognizable Alpha navigation while improving it. Explore prominent profile/character selector, optional onboarding and local profile, connected collection/hunts/goals and contextual links throughout Home, Pokédex, Summary, locations, guides and workspace. Read-only integration first, inspect actual provider auth/scopes, data mapping, pagination/cache/disconnect; no credentials in repo. Later writes/team sharing separately approved. Avoid duplicate character identity or local collection records.
Workspace concept: compact launcher; simple tabs first, optional splits and saved pages; shared tool state; close/focus, collapse, resize, pin, opacity, accessible keyboard and responsive content; main-only/workspace-only/both. No arbitrary tool-count limit. Exact opening/navigation/splitting/geometry controls require owner signoff.
Shared design: common headers, filters, contextual action menus, cards, buttons, responsive behavior, theme tokens, accessibility and data source labels. Preserve existing Alpha themes and preferences.
Candidate sequence proposed only: Batch 00 audit/infrastructure (approved); connected foundation/profile/ShinyBoard; workspace replacement; connected reference/collection/Home; tools/guides/live; community expansion. The owner selects and agrees exact scope before each subsequent batch. No release without approval.
