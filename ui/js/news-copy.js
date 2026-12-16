import { t } from './i18n.js';

// The snapshot summaries are authored by Companion. Exact source matching prevents stale translations when a news item is revised.
const SNAPSHOT_KEYS = new Map([
  ["Independently written summaries of official PokeMMO posts. Full forum posts are not reproduced. 'provenance' says how each summary was checked: 'official-direct' = read from the official post, 'official-via-research' = official URL recorded in the project's Phase 3 research (docs/research/phase-3), 'secondary-crosscheck' = official URL plus details confirmed through an independent community news site (PikaMMO). The official forum blocked automated access during this build, so no item is marked official-direct. The December 16 article was independently summarized using the indexed official changelog; original article provenance is retained.","newsui.dec16_00"],
  ["Changelog — December 16th, 2026","newsui.dec16_01"],
  ["The official update expands theme support and refines the game interface, fixes incorrect Sweet Scent horde encounter behavior, and restores missing alternate-form artwork in client exports.","newsui.dec16_02"],
  ["Gameplay reference","newsui.dec16_03"],
  ["Sweet Scent encounter behavior was corrected.","newsui.dec16_04"],
  ["Client exports","newsui.dec16_05"],
  ["Missing alternate-form battle artwork is available in the new export.","newsui.dec16_06"],
  ["Desktop and mobile theme support changed; earlier full theme mods may need an update.","newsui.dec16_07"],
  ["The December 16 reference refresh changes 48 Sweet Scent rows across 26 species and retains explicit client form sprite identities.","newsui.dec16_08"],
  ["The private importer accepts the updated dump names. Existing PokeMMO Hub price and history mappings remain unchanged.","newsui.dec16_09"],
  ["Other battle, Alpha Dex and costume changes require individual verification before changing Companion formulas or availability.","newsui.dec16_10"],
  ["HM Defog can now be found as a field item in four more regions, newly created GTL listings start private to the seller as Pending with a countdown, and a batch of Android, UI-scaling, audio and battle fixes landed.","newsui.dec16_11"],
  ["Automated OverUsed tournament. Signup opens 15 minutes before the start.", "newsui.ou_signup"],
  ["Show off your performance, my disciples!", "newsui.disciples"],
  ["A perfect bouquet", "newsui.bouquet"],
  ["Our future king of the seas!", "newsui.king_title"],
  ["One hour of catching, then ten minutes to submit. Score combines IV total, species bonus and nature bonus.", "newsui.king_score"],
  ["Catch on any channel. Submit one entry per player. Highest three scores win the first three places. Lowest score wins fourth.", "newsui.king_entry"],
  ["Modest +2 · Adamant −2", "newsui.king_nature"],
  ["Gift; selectable nature, two moves and three IVs; remaining three IVs are 28.", "newsui.king_gift"],
  [
    "Independently written summaries of official PokeMMO posts. Full forum posts are not reproduced. 'provenance' says how each summary was checked: 'official-direct' = read from the official post, 'official-via-research' = official URL recorded in the project's Phase 3 research (docs/research/phase-3), 'secondary-crosscheck' = official URL plus details confirmed through an independent community news site (PikaMMO). The official forum blocked automated access during this build, so no item is marked official-direct.",
    "newsui.snapshot_000"
  ],
  [
    "Changelog — November 19th, 2026",
    "newsui.snapshot_001"
  ],
  [
    "Latest stable patch found as of this snapshot. HM Defog can now be found as a field item in four more regions, newly created GTL listings start private to the seller as Pending with a countdown, and a batch of Android, UI-scaling, audio and battle fixes landed.",
    "newsui.snapshot_002"
  ],
  [
    "Items & exploration",
    "newsui.snapshot_003"
  ],
  [
    "HM Defog is now a field item in Kanto (Lavender Town's tower, 1F), Hoenn (Rusturf Tunnel), Johto (Route 28) and Unova (Celestial Tower rooftop). Sinnoh already had its own Defog acquisition.",
    "newsui.snapshot_004"
  ],
  [
    "GTL",
    "newsui.snapshot_005"
  ],
  [
    "New listings are first visible only to the seller and marked Pending with a countdown; the seller can cancel or reprice during that window.",
    "newsui.snapshot_006"
  ],
  [
    "Client & fixes",
    "newsui.snapshot_007"
  ],
  [
    "Android, UI scaling, import, audio and battle fixes.",
    "newsui.snapshot_008"
  ],
  [
    "Theming support for the new HUD has not been released yet, so custom themes cannot restyle those widgets.",
    "newsui.snapshot_009"
  ],
  [
    "Guides: the bundled milestone outline lists the four new Defog pickups as optional steps (placement in the route order still needs in-game verification).",
    "newsui.snapshot_010"
  ],
  [
    "Your imported walkthroughs for Kanto, Hoenn, Johto and Unova contain no Defog mention (Phase 3 research, file 10).",
    "newsui.snapshot_011"
  ],
  [
    "Changelog — November 13th, 2026",
    "newsui.snapshot_012"
  ],
  [
    "Audio and controls patch: a new GBA audio quality option, battle and DS sounds closer to the originals, safer key-binding conflict handling, a Dowsing MCHN fix and restored GTL over-valuation flags.",
    "newsui.snapshot_013"
  ],
  [
    "Audio",
    "newsui.snapshot_014"
  ],
  [
    "New GBA Audio Quality option: Auto, Fast, High, Ultra. Fast keeps the older sound and suits low-end machines.",
    "newsui.snapshot_015"
  ],
  [
    "Battle sound effects and DS audio are closer to the original games; ledge hops get their own sound.",
    "newsui.snapshot_016"
  ],
  [
    "Controls",
    "newsui.snapshot_017"
  ],
  [
    "If two actions share one button, both are reset at launch with a message naming the conflict.",
    "newsui.snapshot_018"
  ],
  [
    "Every action, including the GTL, can now be bound.",
    "newsui.snapshot_019"
  ],
  [
    "Fixes",
    "newsui.snapshot_020"
  ],
  [
    "Dowsing MCHN no longer points at hidden items on a neighbouring map.",
    "newsui.snapshot_021"
  ],
  [
    "Grouped GTL listings priced above an item's valuation are flagged again.",
    "newsui.snapshot_022"
  ],
  [
    "No Companion data changes required.",
    "newsui.snapshot_023"
  ],
  [
    "Mysterious Balls will not count towards scores in future Shiny Wars",
    "newsui.snapshot_024"
  ],
  [
    "The events team announced that shinies obtained from Mysterious Balls (for example the Halloween Mysterious Dusk Balls) will not earn team points in future Shiny Wars, to discourage stockpiling them. No specific edition or date is named; other rules may change with each edition's announcement.",
    "newsui.snapshot_025"
  ],
  [
    "Informational only.",
    "newsui.snapshot_026"
  ],
  [
    "Changelog — November 5th, 2026",
    "newsui.snapshot_027"
  ],
  [
    "Quality-of-life patch: money is shown on the HUD under the clock, the mobile battle interface was reworked, weather haze returned for sandstorm and hail, and two notable bugs were fixed.",
    "newsui.snapshot_028"
  ],
  [
    "Interface",
    "newsui.snapshot_029"
  ],
  [
    "Money now appears on the HUD beneath the clock.",
    "newsui.snapshot_030"
  ],
  [
    "'Search in GTL' from a costumed Pokémon enables the costume filter automatically.",
    "newsui.snapshot_031"
  ],
  [
    "Mobile battle interface reworked (mainly for PvP). Emoji limited to team and link chat.",
    "newsui.snapshot_032"
  ],
  [
    "Balance & visuals",
    "newsui.snapshot_033"
  ],
  [
    "Reaper's Wrath (Pumpking's signature move) gains +1 priority.",
    "newsui.snapshot_034"
  ],
  [
    "Painted Skull can be recoloured without a dye.",
    "newsui.snapshot_035"
  ],
  [
    "Sandstorm and hail visual haze shows again.",
    "newsui.snapshot_036"
  ],
  [
    "Fainting no longer sends Sinnoh/Johto players to Pallet Town instead of their healing spot.",
    "newsui.snapshot_037"
  ],
  [
    "Battles no longer freeze when a Pokémon has no usable moves left.",
    "newsui.snapshot_038"
  ],
  [
    "Changelog — 30/10/2026 (weather, new HUD, balance)",
    "newsui.snapshot_039"
  ],
  [
    "Large update: dynamic regional weather, a fully redesigned HUD (including the game's own Encounter Tracker), GTL search for breeding partners, Hail and Snowscape split again, Lickitung's catch rate raised, and some Altering Cave species temporarily removed.",
    "newsui.snapshot_040"
  ],
  [
    "Weather",
    "newsui.snapshot_041"
  ],
  [
    "Weather now varies across all five regions with seasonal, region-specific climates and gradual transitions; some areas have local weather (lake mist, Unova fog, Desert Resort sandstorms).",
    "newsui.snapshot_042"
  ],
  [
    "Current weather is shown next to the clock and season.",
    "newsui.snapshot_043"
  ],
  [
    "HUD fully redesigned (party, hotbar, Encounter Tracker, active effects, Esc menu); gamepad, HUD and chat positions were reset.",
    "newsui.snapshot_044"
  ],
  [
    "GTL: right-click 'Search in GTL' finds compatible breeding partners; advanced search can filter by costume.",
    "newsui.snapshot_045"
  ],
  [
    "Dowsing MCHN shows a radar of nearby hidden items; mailbox lets you choose what to claim.",
    "newsui.snapshot_046"
  ],
  [
    "Balance",
    "newsui.snapshot_047"
  ],
  [
    "Hail and Snowscape are separate moves again: Hail damages non-Ice Pokémon each turn, Snowscape summons snow. TM07 teaches Hail; a Snowscape TM is sold where TM07 is.",
    "newsui.snapshot_048"
  ],
  [
    "Abomasnow and Snover can have a second, hail-summoning ability. Snow Cloak lowers encounter rate in every kind of snow.",
    "newsui.snapshot_049"
  ],
  [
    "Lickitung's catch rate rises from 45 to 75.",
    "newsui.snapshot_050"
  ],
  [
    "Altering Cave: some species temporarily removed for rebalancing.",
    "newsui.snapshot_051"
  ],
  [
    "EV-lowering berries can raise happiness when that EV is already 0.",
    "newsui.snapshot_052"
  ],
  [
    "Other",
    "newsui.snapshot_053"
  ],
  [
    "Costumed Pokémon breed normally (fix). Black/White gym leaders and Elite Four speak in battle.",
    "newsui.snapshot_054"
  ],
  [
    "Name Change Contract; battle music toggle; Android client is now native; iOS needs 15+.",
    "newsui.snapshot_055"
  ],
  [
    "Companion never adds an encounter counter — the game now has its own.",
    "newsui.snapshot_056"
  ],
  [
    "Pokédex: imported dump shows Lickitung catch rate 75 (matches this patch). Snowscape learnset entries lack move metadata in the dump and are shown as 'details awaiting verification'.",
    "newsui.snapshot_057"
  ],
  [
    "Live › Altering Cave: older community species pools are treated as stale.",
    "newsui.snapshot_058"
  ],
  [
    "Black 2 / White 2 expansion — in development (Public Test Server)",
    "newsui.snapshot_059"
  ],
  [
    "The PokeMMO team confirmed a Black 2 / White 2 expansion in development. A 48-hour public preview ran on a separate test server (19–21 September, progress not saved) and a second PTS release followed on 27 October. No release date has been announced. PTS content is NOT part of the live game and is never mixed into Companion availability data.",
    "newsui.snapshot_060"
  ],
  [
    "PTS data is kept separate; nothing from the test client is treated as live.",
    "newsui.snapshot_061"
  ],
  [
    "Shiny Wars 2026 follow-up fixes (31 July)",
    "newsui.snapshot_062"
  ],
  [
    "Follow-up to the 29 July update: Zorua's wild encounter was restored and minor encounter-table corrections were made, so 29 July data alone is not sufficient.",
    "newsui.snapshot_063"
  ],
  [
    "Pokédex: Zorua (Lostlorn Forest) appears in the dump with rate '???', shown as Unknown rate — never 0% or 100%.",
    "newsui.snapshot_064"
  ],
  [
    "Changelog — Shiny Wars 2026 (29 July)",
    "newsui.snapshot_065"
  ],
  [
    "One of the largest updates in years: every encounter table in all five regions was rebuilt, the in-game Wild Locations Dex now shows exact percentages by time and season, Altering Cave began rotating daily, costumes were introduced and the desktop client became a native application.",
    "newsui.snapshot_066"
  ],
  [
    "Encounters",
    "newsui.snapshot_067"
  ],
  [
    "Encounter tables rebalanced in Kanto, Johto, Hoenn, Sinnoh and Unova; seasons now drive encounters in all regions.",
    "newsui.snapshot_068"
  ],
  [
    "Sweet Scent-exclusive hordes added in many areas; Trophy Garden and Great Marsh get semi-random daily spawns; Johto Safari Zone randomisation improved; wild encounters on Sky Pillar 2F/4F.",
    "newsui.snapshot_069"
  ],
  [
    "Altering Cave inhabitants and Pickup rewards rotate every in-game day.",
    "newsui.snapshot_070"
  ],
  [
    "Features",
    "newsui.snapshot_071"
  ],
  [
    "Costumed Pokémon introduced (cosmetic; inherited through breeding).",
    "newsui.snapshot_072"
  ],
  [
    "Gym puzzles can be skipped; the desktop client no longer needs Java.",
    "newsui.snapshot_073"
  ],
  [
    "Temporary (ended)",
    "newsui.snapshot_074"
  ],
  [
    "The +10% wild shiny bonus and 7-day season rotation applied only during the Shiny Wars event and are not current.",
    "newsui.snapshot_075"
  ],
  [
    "Pokédex locations come from your imported dump; its extraction date is unknown, so rates are labelled DUMP_ONLY until checked in game.",
    "newsui.snapshot_076"
  ],
  [
    "Live › Altering Cave never derives the current rotation from the dump (it holds only two static Unown rows).",
    "newsui.snapshot_077"
  ],
  [
    "Halloween 2026",
    "newsui.snapshot_078"
  ],
  [
    "End time 23:59 UTC as recorded in project research; start time not stated.",
    "newsui.snapshot_079"
  ],
  [
    "Seasonal world event: costumed kids and Spirits of Halloween gave candy to challenge Pumpking (including Hard Mode) near five towns, swarms were more frequent, Wisps unlocked seasonal alphas, and seven Halloween raids led to Newmoon Island. Leftover candy could be redeemed until 16 November.",
    "newsui.snapshot_080"
  ],
  [
    "Participation",
    "newsui.snapshot_081"
  ],
  [
    "Defeat costumed kids/Spirits of Halloween for candy; challenge Pumpking near Lavender Town, Fallarbor Town, Solaceon Town, Driftveil City and Ecruteak City.",
    "newsui.snapshot_082"
  ],
  [
    "Rewards",
    "newsui.snapshot_083"
  ],
  [
    "Goodie Bags (2026 cosmetics), exclusive bags and particle effect for Hard Mode, costumed Pokémon chance in swarms, Pumpcat cosmetic.",
    "newsui.snapshot_084"
  ],
  [
    "Permanence",
    "newsui.snapshot_085"
  ],
  [
    "Event spawns, boosts and raids are historical. The Reaper's Wrath balance change (5 Nov) is a normal patch item.",
    "newsui.snapshot_086"
  ],
  [
    "Black 2 / White 2 public preview weekend (PTS)",
    "newsui.snapshot_087"
  ],
  [
    "Times not recorded.",
    "newsui.snapshot_088"
  ],
  [
    "48-hour preview on a separate test server to test storyline balance; progress was not saved. Test-server only — not live content.",
    "newsui.snapshot_089"
  ],
  [
    "Server",
    "newsui.snapshot_090"
  ],
  [
    "Public Test Server (separate from live)",
    "newsui.snapshot_091"
  ],
  [
    "Shiny Wars 2026",
    "newsui.snapshot_092"
  ],
  [
    "Times announced in UTC.",
    "newsui.snapshot_093"
  ],
  [
    "Third annual team shiny-hunting competition: teams of 25–30 players scored points for wild shinies caught during the month. Registration ran 23–29 July. Costume prizes introduced this year remain in the game as a permanent feature.",
    "newsui.snapshot_094"
  ],
  [
    "Format",
    "newsui.snapshot_095"
  ],
  [
    "Team competition, 25–30 players per team",
    "newsui.snapshot_096"
  ],
  [
    "Registration",
    "newsui.snapshot_097"
  ],
  [
    "23–29 July 2026 (official forum thread)",
    "newsui.snapshot_098"
  ],
  [
    "Temporary bonuses",
    "newsui.snapshot_099"
  ],
  [
    "+10% wild shiny bonus during the event only (ended)",
    "newsui.snapshot_100"
  ],
  ["Are you a Shuckle?", 'newsui.snapshot_101'],
  ["Love is in the water", 'newsui.snapshot_102'],
  ["The Armored Duelist", 'newsui.snapshot_103'],
  ["Announced UTC time; local display is converted by Companion.", 'newsui.snapshot_104'],
  ["Entry", 'newsui.snapshot_105'],
  ["Nature bonus", 'newsui.snapshot_106'],
  ["Impish +5", 'newsui.snapshot_107'],
  ["Clauses and bans", 'newsui.snapshot_108'],
  ["Automated NeverUsed tournament. Signup opens 15 minutes before the start.", 'newsui.snapshot_109'],
  ["Use Tournament Signup in the in-game PvP menu; one account per player.", 'newsui.snapshot_110'],
  ["Check the tournament menu for the current rules and banned Pokémon.", 'newsui.snapshot_111'],
  ["No advance signup; catching on any channel is allowed.", 'newsui.snapshot_112'],
  ["One hour to catch eligible Pokémon, followed by ten minutes for submissions. Score is IV total plus species bonus.", 'newsui.snapshot_113'],
  ["One hour of catching, then ten minutes to submit. Score combines IV total, species bonus and nature bonus.", 'newsui.snapshot_114'],
  ["One eligible, unevolved Pokémon caught during the event at the announced location; original trainer only. Submit to staff by whisper. Top three scores and lowest score for fourth place; ties go to earliest catch. One character per player.", 'newsui.snapshot_115']
]);
export function newsText(value) {
  return SNAPSHOT_KEYS.has(value) ? t(SNAPSHOT_KEYS.get(value)) : value;
}
