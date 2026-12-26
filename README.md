<h1 align="center">
  <img src="docs/branding/readme-header.png" alt="PokeMMO Companion" width="760">
</h1>

Plan teams, follow regional guides and keep reference tools open beside PokeMMO.

**Windows and Linux · x86-64 · English · Español · 简体中文**

[![Release](https://img.shields.io/github/v/release/haqzo/PokeMMO-Companion?style=flat-square)](https://github.com/haqzo/PokeMMO-Companion/releases) [![Downloads](https://img.shields.io/github/downloads/haqzo/PokeMMO-Companion/total?style=flat-square)](https://github.com/haqzo/PokeMMO-Companion/releases) [![Stars](https://img.shields.io/github/stars/haqzo/PokeMMO-Companion?style=flat-square)](https://github.com/haqzo/PokeMMO-Companion/stargazers)

[Downloads & installation](#installation) · [Getting started](#getting-started) · [Showcase](#showcase) · [PokeMMO Forums](https://forums.pokemmo.com/index.php?/topic/201960-tools-pokemmo-companion-your-all-in-one-pokemmo-companion-tool-080-alpha/) · [Discord](https://discord.gg/5Wbh28M3gu)

## Installation

| [Companion 1.0.0](https://github.com/haqzo/PokeMMO-Companion/releases/tag/v1.0.0) | First launch |
| --- | --- |
| [Windows portable ZIP](https://github.com/haqzo/PokeMMO-Companion/releases/download/v1.0.0/PokeMMO-Companion-1.0.0-windows-x86_64.zip) | Choose **Extract All**, then open `pokemmo-companion.exe`. Keep the extracted files together. |
| [Linux AppImage](https://github.com/haqzo/PokeMMO-Companion/releases/download/v1.0.0/PokeMMO-Companion-1.0.0-x86_64.AppImage) | Allow the file to execute in your file manager, then open it. |

No ROMs, dumps or separate Python installation are required.

<details>
<summary>Linux terminal instructions and FUSE fallback</summary>

From a Linux terminal, run the following in the download folder.

```bash
chmod +x PokeMMO-Companion-1.0.0-x86_64.AppImage
./PokeMMO-Companion-1.0.0-x86_64.AppImage
```

If FUSE is unavailable, launch with `--appimage-extract-and-run`.

</details>

Verify downloaded packages against [SHA256SUMS](https://github.com/haqzo/PokeMMO-Companion/releases/download/v1.0.0/SHA256SUMS) and its [Ed25519 signature](https://github.com/haqzo/PokeMMO-Companion/releases/download/v1.0.0/SHA256SUMS.sig). See the [release notes](docs/releases/1.0.0.md) for tested systems and known limitations.

> **Updating?** Back up your full profile first. Portable ZIP backups and JSON exports exclude local report history.

<details>
<summary>Database upgrades and restore options</summary>

Companion creates a SQLite safety copy before upgrading an older database. Portable ZIP backups and JSON exports exclude local report history. Keep the full profile or a SQLite safety copy to preserve it. Merge keeps your current settings. Replace restores archived settings and supported data. Both modes keep existing local report history.

</details>

## Getting started

The optional Welcome panel helps you choose a language and configure PokeMMO integration. Open supported tools using their separate-window icon, then select Compact, Standard or Expanded mode. Themes and performance profiles are available in Settings.

Use the built-in update controls to check for releases. Manual installation from verified downloads remains available. Your personal data is stored separately from the application. Create backups under **Settings → Backup & recovery** before updating.

[User guide, backups and troubleshooting](docs/closed-alpha.md)

## 1.0.0 Release

- **Personal Library** keeps notes, custom guides and pictures in your local profile. Transfer content between profiles with a Library ZIP.
- **Event Hub** checks the official Events RSS and updates, then caches announcements for offline access. Recognized schedules appear in local time and UTC. Check the original announcement for changes and rewards.
- **ShinyBoard** linking is optional.

![Companion home dashboard](showcase/1.0.0/01-home.png)

## Features

- **Pokédex & Location Explorer** — Normal and shiny sprites, Pokémon summaries, advanced filters, over 33,000 encounter records across five regions, and a searchable Item Library.
- **Storyline & Guides** — Five regional walkthroughs, independent character runs, custom guides, progress and timers.
- **Planning tools** — Team Builder, Breeding Planner, Type Matchups, Pokémon comparison, EV and horde planning, catch and stat calculators.
- **Live information** — Optional Alpha and Swarm feeds from [Alphapedia by FlaProGmr and LordDuskk](https://alpha.pokemmotools.org/), with incoming notifications and report history. Use [Report via Alphapedia](https://alpha.pokemmotools.org/help#tab-publish) for manual publishing instructions and Discord sign-in. Also includes an offline Unova Phenomena reference, Legendary rotations, Altering Cave and official news and events. Automatic live Phenomena reports and pictures are unavailable in this release. Reference material and provider links remain available.
- **Market Hub** — Item prices and history from [PokeMMO Hub](https://pokemmohub.com/), with source-dependent availability and integrated item summaries.
- **Personal workspace** — Notes, custom guides, My Pokémon, Shiny Showcase and reusable timers. Optional [ShinyBoard](https://shinyboard.net/) integration.
- **Dynamic Workspace** — Horizontal and vertical launchers, independent floating widgets and saved workspace pages.
- **Floating windows & customization** — Resizable tools, pinning where supported, opacity, themes, scaling and performance profiles.

The bundled references and most tools work offline. Signed seasonal catalogs are supported for future reference updates. The bundled seasonal catalog is empty. Reference listings are not a guarantee of current in-game availability.

## Showcase

**[Explore the complete 1.0 showcase →](showcase/1.0.0/)**

![Companion in action](showcase/1.0.0/00-companion-in-action.gif)

| Community integrations | Dynamic Workspace |
| --- | --- |
| [Alphapedia live reports](showcase/1.0.0/02-alpha-swarm-detail.png) · [ShinyBoard collection](showcase/1.0.0/04-shinyboard.png) | [Horizontal workspace](showcase/1.0.0/07-workspace-horizontal.png) · [Vertical workspace](showcase/1.0.0/08-workspace-vertical.png) |

![Market Hub — Amulet Coin historical observations](showcase/1.0.0/06-market-amulet-coin.png)

The market screenshot shows historical prices. Other 1.0 screenshots use demonstration profiles and reports. [Original showcase archive](showcase/).

## Development status & future improvements

The 1.0 release focuses on the existing desktop tools, reference data and workspace. Future improvements, including optional local chat-log integration, are not part of this release. Compatibility, translations, reference accuracy and community feedback remain ongoing priorities.

Hosted native Windows testing is not a guarantee of compatibility with every consumer Windows installation. Please report reproducible issues.

## Community

Join the discussion on the [official Companion forum thread](https://forums.pokemmo.com/index.php?/topic/201960-tools-pokemmo-companion-your-all-in-one-pokemmo-companion-tool-080-alpha/) for announcements, questions and community feedback.

Please report bugs, compatibility problems and translation feedback through [GitHub Issues](https://github.com/haqzo/PokeMMO-Companion/issues) or our [Discord](https://discord.gg/5Wbh28M3gu).

Companion does not read game memory, inject code, automate gameplay, count encounters or collect telemetry. Optional external feeds and update checks require connectivity. The Unova Phenomena reference credits MaToRiuKo and yuisigamy for contributing multilingual field notes.

[Changelog](CHANGELOG.md) · [Credits](CREDITS.md)

PokeMMO Companion is an independent fan-made application and is not affiliated with or endorsed by PokeMMO or its developers.

---

**More from Haqzo**  
[Better Default](https://github.com/haqzo/better-default) · [ROM Patch Manager](https://github.com/haqzo/Rom-Patch-Manager) · [Theme Extensions](https://github.com/haqzo/Haqzos-Theme-Extension) · [Better Items](https://github.com/haqzo/better-items-) · [Mixed ROM Patch](https://github.com/haqzo/No-Battle-Ground-Clean-TM-Background-Mixed-ROM-Patch)
