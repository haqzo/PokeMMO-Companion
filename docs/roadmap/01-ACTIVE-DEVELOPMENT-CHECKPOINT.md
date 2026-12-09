# Active development checkpoint — 9 December 2026

## Authoritative decision

Haqzo has chosen to restart active feature development from the **working 0.8.2 Alpha**, incrementally recovering the features he wants from the previous Beta. The Beta's feature ideas remain valuable, but its navigation, responsiveness, theming, integration and dynamic sizing were rejected. Do not continue fixing that candidate or replace the stable Alpha wholesale. ChatGPT Web only; no Codex or Claude. Native app tests only as the owner deliverable. See [AGENTS.md](../../AGENTS.md).

## Verified foundation

- Public prerelease: [v0.8.2 Alpha](https://github.com/haqzo/PokeMMO-Companion/releases/tag/v0.8.2), tag resolves to `1c0618f7572e9f73169ae11d88375642799b5dbf`.
- Public main: `e524478a2dce2250aa2f75f5ed43fb936db79081`; relative to the tag, only README.md changed.
- Pre-recovery develop: `d7ad1132e0c34e5879c754267f1ac8e9af95ac4a`. Recursive Git tree comparison verified **all shared files match main except README.md**. Runtime directories are identical: companion tree `56303d2f07eda9589ae52781cd3b29b31b358646`, ui tree `d85313917c0f1b95e1f8785e8a9d45c990b0010c`. Develop also retains 214 development-only files, including 58 tests. Main alone has RELEASE-SOURCE. Therefore develop is already the correct Alpha application baseline; no source reset, force push or branch recreation is needed.
- The previous long-form checkpoint (release, research, QA evidence) is preserved [in Git history](https://github.com/haqzo/PokeMMO-Companion/blob/d7ad1132e0c34e5879c754267f1ac8e9af95ac4a/docs/roadmap/01-ACTIVE-DEVELOPMENT-CHECKPOINT.md). It is historical where it conflicts with these instructions.

## Beta source and comparison status

[Recovery inventory](09-BETA-RECOVERY-INVENTORY.md) records the available evidence, baseline differences, feature candidates, rejected implementation and limitations. The exact complete unpublished source `7667145ebc9ec7c68474a99316065b8f5b4dacc7`, prepared Connected Native V2 and subsequent Native Refinement are on the owner workstation, not the current public develop tree. The uploaded cumulative Round 7 and V2 payload plus refinement script are available for inspection; the full base archive could not be retrieved from the Library. Do not claim an exhaustive source comparison or release qualification until the actual full source is recovered and compared. Preserve existing local recovery refs and worktrees. Never push personal profiles or credentials. No additional feature is authorized merely by being listed in the inventory.

## Branch policy and archival

The only active branches are intended to be main and develop. The old showcase head `1a4a1dd26a7beb663c13f3155df848d73145ad13` is already an ancestor of main. The old Windows hotfix head `929011f9fc1a5e7ac1f09f4db354d2a54705cc41` and research head `6f160ef7cc4400cb55b1d00d35d92119b02384fc` have unique history. Preserve their tips through history-only merge ancestry, without importing their old code or reverting the released TLS fix. Verify each tip is reachable before deleting its remote branch. The current connector cannot delete branch refs; deletion remains pending until safely performed in GitHub or Git. Do not create additional archival branches.

## Gameplay-first product direction — owner clarification

Read [gameplay-first direction and research](10-GAMEPLAY-FIRST-DIRECTION.md). Companion is for during play, complementing PokeManager; native optional side-panel above game or on another monitor; ShinyBoard main connected profile source, optional local profile, Firebase exploratory. Gameplay activities are examples/test scenarios, **not categories, modes, menus, required onboarding choices or prescribed presets**. Preserve Alpha navigation and useful tools, connect them via shared context. Proposed starting increment is native side-panel foundation reusing Alpha popouts, after source recovery; no implementation approved in this research-only checkpoint.

## Next action

Finish the exact Alpha-versus-final-Beta feature and file inventory once the complete local source is available. The next implementation scope is to be chosen with Haqzo, incrementally, based on the inventory. Preserve the Alpha design. In particular, keep the desired upgraded floating workspace capabilities, but require a native, responsive, theme-consistent integration when reintroducing them. Do not select or implement an unapproved feature batch. Use the existing canonical HDD checkout and develop; deliver actual native test builds, not web prototypes. No owner PC action is required for this documentation/branch-history checkpoint.

## Verification and release

Git tree comparison and archive/source-payload inspection are evidence for this checkpoint, not a new native application test. No application changes, version bump, release publication or main change in this checkpoint. Existing approved v0.8.2 release remains unchanged. Current Windows desktop acceptance and any future feature regression gates must be recorded with real evidence.
