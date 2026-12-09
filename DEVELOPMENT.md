# PokeMMO Companion development

Current source foundation: published 0.8.2 Alpha, with the full development/test tree on `develop`. Follow [AGENTS.md](AGENTS.md), [active checkpoint](docs/roadmap/01-ACTIVE-DEVELOPMENT-CHECKPOINT.md) and [Beta recovery inventory](docs/roadmap/09-BETA-RECOVERY-INVENTORY.md). Older development notes are [preserved in history](https://github.com/haqzo/PokeMMO-Companion/blob/d7ad1132e0c34e5879c754267f1ac8e9af95ac4a/DEVELOPMENT.md).

## Workflow

Develop directly on develop, keep main and public release artifacts unchanged until owner-approved publication. ChatGPT Web exclusively for the current recovery. Record each accepted decision, source change, evidence and blocker in GitHub. No browser prototypes, repeated patch ZIPs or additional development branches. Work incrementally from the Alpha, not the rejected Beta UI.

Use the existing canonical owner checkout at /mnt/development/Projects/PokeMMO-Companion; verify mounted drive, origin, branch and clean status before updating. Fast-forward only, never reset away local work. The native source launcher is `./run.sh` (Linux) and existing Windows launcher `run.ps1`. The existing `scripts/setup-venv.sh` installs the native dependencies into .venv; verify Qt imports and native launch, since the current launcher can otherwise fall back to a browser. Use isolated data directories for tests, not the installed profile. See [packaging runbook](packaging/README.md) for official packaging and signature gates. Never change public package or signing settings for a development test.

Run relevant backend and real embedded-UI tests with existing requirements-dev.txt; do not confuse browser-based automation or fixtures with native application verification. Record actual test commands, pass/fail/skip counts, native environment, dimensions, and limitations in the checkpoint. Each development candidate must correspond to an exact Git commit and retain approved functionality. Do not claim the old Beta is complete or silently reapply it.
