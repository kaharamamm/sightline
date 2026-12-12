"""Ability ids (as GRID writes them) grouped the way coaches talk about utility.

The brief's priority order: placeable sentinel utility first, then recon,
smokes, reactive stall (mollies, slows, nades) and flashes.
"""
from __future__ import annotations

OTHER = {
    # Ultimates
    "annihilation", "armageddon", "bassquake", "convergent-paths", "dimensional-drift",
    "from-the-shadows", "hunter's-fury", "kill-contract", "lockdown", "neural-theft",
    "nightfall", "not-dead-yet", "null-cmd", "orbital-strike", "reckoning", "resurrection",
    "rolling-thunder", "showstopper", "steel-garden", "thrash", "tour-de-force", "viper's-pit",
    # Movement abilities
    "gatecrash", "high-gear", "light-speed", "refract", "shrouded-step", "tailwind", "updraft",
    # Healing, empowerment, and weapon abilities
    "devour", "double-tap", "harmonize", "headhunter", "healing-orb", "m-pulse", "pick-me-up", "regrowth",
}

CATEGORIES = {
    "placeable": {
        "trapwire", "spycam", "cyber-cage",                 # Cypher
        "alarmbot", "turret", "nanoswarm",                  # Killjoy
        "trademark", "rendezvous",                          # Chamber
        "barrier-orb", "slow-orb",                          # Sage
        "sonic-sensor", "barrier-mesh", "gravnet",          # Deadlock
        "razorvine", "shear", "arc-rose",                   # Vyse
        "crosscut", "chokehold", "interceptor",             # Veto
    },
    "recon": {
        "recon-bolt", "owl-drone",                          # Sova
        "haunt", "prowler",                                 # Fade
        "trailblazer", "seekers",                           # Skye
        "zero-point",                                       # KAY/O
        "wingman", "dizzy",                                 # Gekko
        "stealth-drone",                                    # Tejo
        "fakeout",                                          # Yoru
    },
    "smoke": {
        "dark-cover", "sky-smoke", "toxic-screen", "poison-cloud", "nebula", "stars", "nebula-dissipate",
        "cove", "high-tide", "cascade", "ruse", "waveform",
        "cloudburst", "fast-lane", "blaze", "contingency",   # vision-blocking smokes and walls
    },
    "stall": {
        "incendiary", "snake-bite", "hot-hands", "paint-shells", "mosh-pit", "fault-line", "aftershock",
        "nova-pulse", "gravity-well", "frag-ment", "shock-bolt", "seize", "special-delivery", "guided-salvo",
        "meddle", "boom-bot", "blast-pack", "stim-beacon", "undercut", "saturate",
    },
    "flash": {
        "flashpoint", "curveball", "guiding-light", "flash-drive", "paranoia", "blindside", "leer",
        "relay-bolt", "storm-surge",
    },
    "other": OTHER,
}
CATEGORY_ORDER = ["placeable", "recon", "smoke", "stall", "flash"]
ABILITY_CATEGORY = {a: c for c, s in CATEGORIES.items() for a in s}

NAMES = {
    "razorvine": "Razorvine", "shear": "Shear", "arc-rose": "Arc Rose", "steel-garden": "Steel Garden",
    "trapwire": "Trapwire", "spycam": "Spycam", "cyber-cage": "Cyber Cage", "alarmbot": "Alarmbot",
    "turret": "Turret", "nanoswarm": "Nanoswarm", "trademark": "Trademark", "rendezvous": "Rendezvous",
    "barrier-orb": "Barrier Orb", "slow-orb": "Slow Orb", "sonic-sensor": "Sonic Sensor",
    "barrier-mesh": "Barrier Mesh", "gravnet": "GravNet", "recon-bolt": "Recon Bolt", "owl-drone": "Owl Drone",
    "haunt": "Haunt", "prowler": "Prowler", "dark-cover": "Dark Cover", "toxic-screen": "Toxic Screen",
    "poison-cloud": "Poison Cloud", "sky-smoke": "Sky Smoke", "flashpoint": "Flashpoint", "curveball": "Curveball",
    "paranoia": "Paranoia", "snake-bite": "Snake Bite", "incendiary": "Incendiary", "stars": "Stars",
}


def category(ability: str | None) -> str:
    """Category of an ability id; unknown ids (a new agent or patch) count as "other" so the board
    keeps working. tests/test_core.py checks that the index holds no unclassified id."""
    return ABILITY_CATEGORY.get(ability or "", "other")


def unclassified(ids) -> list[str]:
    """Ability ids that are in no category, OTHER included."""
    return sorted({i for i in ids if i and i not in ABILITY_CATEGORY})


def name(ability: str | None) -> str:
    if not ability:
        return "?"
    return NAMES.get(ability) or ability.replace("-", " ").title()
