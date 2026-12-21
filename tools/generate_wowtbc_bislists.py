#!/usr/bin/env python3
"""Generate Classic, TBC and WotLK BiS lists from cached wowtbc.gg pages.

Page JSON is cached under tools/cache/wowtbc. A normal run only downloads
missing pages. Use --refresh to replace the cache or --offline to forbid all
network access.
"""

from __future__ import annotations

import argparse
import csv
import json
import re
import ssl
import struct
import sys
import urllib.error
import urllib.request
from collections import defaultdict
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path
from typing import Any, NamedTuple


ROOT = Path(__file__).resolve().parents[1]
DEFAULT_CACHE = ROOT / "tools" / "cache" / "wowtbc"
DEFAULT_ITEM_SQL = (
    ROOT.parent.parent
    / "azerothcore-wotlk"
    / "data"
    / "sql"
    / "base"
    / "db_world"
    / "item_template.sql"
)
BASE_URL = "https://wowtbc.gg/page-data"
USER_AGENT = "BiS-Tooltip-335a wowtbc.gg cache generator/1.0"

try:
    import certifi
except ImportError:
    HTTPS_CONTEXT = ssl.create_default_context()
else:
    HTTPS_CONTEXT = ssl.create_default_context(cafile=certifi.where())

SPECS: dict[str, dict[str, list[tuple[str, str]]]] = {
    "classic": {
        "Druid": [("Balance", "balance-druid"), ("Feral tank", "feral-tank-druid"), ("Feral dps", "feral-dps-druid"), ("Restoration", "restoration-druid")],
        "Hunter": [("Marksmanship", "marksmanship-hunter")],
        "Mage": [("Arcane", "arcane-mage"), ("Fire", "fire-mage"), ("Frost", "frost-mage")],
        "Paladin": [("Holy", "holy-paladin"), ("Retribution", "retribution-paladin")],
        "Priest": [("Holy", "holy-priest"), ("Shadow", "shadow-priest")],
        "Rogue": [("Combat", "combat-rogue"), ("Combat daggers", "combat-daggers-rogue")],
        "Shaman": [("Elemental", "elemental-shaman"), ("Enhancement", "enhancement-shaman"), ("Restoration", "restoration-shaman")],
        "Warlock": [("Affliction", "affliction-warlock"), ("Destruction", "destruction-warlock")],
        "Warrior": [("Fury", "fury-warrior"), ("Fury protection", "fury-protection-warrior")],
    },
    "tbc": {
        "Druid": [("Balance", "balance-druid"), ("Feral tank", "feral-tank-druid"), ("Feral dps", "feral-dps-druid"), ("Restoration", "restoration-druid")],
        "Hunter": [("Beast mastery", "beast-mastery-hunter"), ("Marksmanship", "marksmanship-hunter"), ("Survival", "survival-hunter")],
        "Mage": [("Arcane", "arcane-mage"), ("Fire", "fire-mage"), ("Frost", "frost-mage")],
        "Paladin": [("Holy", "holy-paladin"), ("Protection", "protection-paladin"), ("Retribution", "retribution-paladin")],
        "Priest": [("Holy", "holy-priest"), ("Shadow", "shadow-priest")],
        "Rogue": [("Assassination", "assassination-rogue"), ("Combat", "combat-rogue"), ("Subtlety", "subtlety-rogue")],
        "Shaman": [("Elemental", "elemental-shaman"), ("Enhancement", "enhancement-shaman"), ("Restoration", "restoration-shaman")],
        "Warlock": [("Affliction", "affliction-warlock"), ("Demonology", "demonology-warlock"), ("Destruction", "destruction-warlock")],
        "Warrior": [("Arms", "arms-warrior"), ("Fury", "fury-warrior"), ("Protection", "protection-warrior")],
    },
    "wotlk": {
        "Death knight": [("Blood tank", "blood-tank-death-knight"), ("Blood dps", "blood-dps-death-knight"), ("Frost", "frost-death-knight"), ("Unholy", "unholy-death-knight")],
        "Druid": [("Balance", "balance-druid"), ("Feral tank", "feral-tank-druid"), ("Feral dps", "feral-dps-druid"), ("Restoration", "restoration-druid")],
        "Hunter": [("Beast mastery", "beast-mastery-hunter"), ("Marksmanship", "marksmanship-hunter"), ("Survival", "survival-hunter")],
        "Mage": [("Arcane", "arcane-mage"), ("Fire", "fire-mage"), ("Fire FFB", "fire-ffb-mage"), ("Frost", "frost-mage")],
        "Paladin": [("Holy", "holy-paladin"), ("Protection", "protection-paladin"), ("Retribution", "retribution-paladin")],
        "Priest": [("Discipline", "discipline-priest"), ("Holy", "holy-priest"), ("Shadow", "shadow-priest")],
        "Rogue": [("Assassination", "assassination-rogue"), ("Combat", "combat-rogue")],
        "Shaman": [("Elemental", "elemental-shaman"), ("Enhancement", "enhancement-shaman"), ("Restoration", "restoration-shaman")],
        "Warlock": [("Affliction", "affliction-warlock"), ("Demonology", "demonology-warlock"), ("Destruction", "destruction-warlock")],
        "Warrior": [("Arms", "arms-warrior"), ("Fury", "fury-warrior"), ("Protection", "protection-warrior")],
    },
}

PHASES = {
    "classic": ["Pre-Bis", "P1", "P2", "P3", "P4", "P5", "P6"],
    "tbc": ["Pre-Bis", "T4", "T5", "T6", "ZA", "SWP"],
    "wotlk": ["Pre-Bis", "T7", "T8", "T9", "T10", "T10.5"],
}

PHASE_KEYS = {
    "Pre-Bis": "pre-bis",
    "P1": "p1", "P2": "p2", "P3": "p3", "P4": "p4", "P5": "p5", "P6": "p6",
    "T4": "t4", "T5": "t5", "T6": "t6", "ZA": "za", "SWP": "swp",
    "T7": "t7", "T8": "t8", "T9": "t9", "T10": "t10", "T10.5": "t10.5",
}

# A few Classic labels on wowtbc.gg differ from the actual 3.3.5 client names.
# The aliases only resolve client IDs; the recommendation still comes from the
# cached wowtbc.gg list.
ITEM_NAME_ALIASES = {
    "Cloak of the Hakkari Worshipers": "Cloak of the Hakkari Worshippers",
    "Glyph of Ferocity": "Arcanum of Ferocity",
    "Glyph of Power": "Arcanum of Power",
    "Glyph of Renewal": "Arcanum of Renewal",
    "Glyph of the Defender": "Arcanum of the Defender",
    "Glyph of the Outcast": "Arcanum of the Outcast",
    "Lizardscale Eyepatch": "Foror's Eyepatch",
    "Shard of the Splithooves": "Shard of Afrasa",
}

# Distinct 3.3.5 items share these names. The site disambiguates them
# with a suffix, or describes the variant only in the equipment stats.
ITEM_VARIANTS = {
    "Warblade of the Hakkari (OH)": 19866,
    "Warglaive of Azzinoth (OH)": 32838,
    "Mark of the Champion (SP)": 23207,
    "Mark of the Champion-v2": 23206,
    "Signet Ring of the Bronze Dragonflight-v2": 21205,
    "Signet Ring of the Bronze Dragonflight-v3": 21210,
    "Band of Eternity": 29302,
    "Band of Eternity v2": 29298,
    "Atiesh, Greatstaff of the Guardian-v2": 22630,
    "Atiesh, Greatstaff of the Guardian-v3": 22631,
    "Atiesh, Greatstaff of the Guardian-v4": 22632,
    "Terokk's Quill": 29329,
    "The Saga of Terokk": 29330,
    "Mooncleaver": 28435,
    "Dark Matter": 46038,
    "Royal Seal of Eldre'Thalas (Rogue)": 18465,
    "Royal Seal of Eldre'Thalas (Warlock)": 18467,
    "Royal Seal of Eldre'Thalas (Mage)": 18468,
    "Royal Seal of Eldre'Thalas (Priest)": 18469,
    "Royal Seal of Eldre'Thalas (Druid)": 18470,
    "Royal Seal of Eldre'Thalas (Shaman)": 18471,
    "Royal Seal of Eldre'Thalas (Paladin)": 18472,
    "Royal Seal of Eldre'Thalas (Hunter)": 18473,
}

RUNE_SPELLS = {
    "Rune of Razorice": 53343,
    "Rune of the Fallen Crusader": 53344,
    "Rune of the Stoneskin Gargoyle": 62158,
}

SLOTS: list[tuple[str, tuple[str, ...]]] = [
    ("Head", ("head",)), ("Neck", ("neck",)), ("Shoulder", ("shoulder",)),
    ("Back", ("back",)), ("Chest", ("chest",)), ("Wrist", ("wrist",)),
    ("Hands", ("hands",)), ("Waist", ("waist",)), ("Legs", ("legs",)),
    ("Feet", ("feet",)), ("Finger", ("finger", "finger 1", "finger 2")),
    ("Trinket", ("trinket", "trinket 1", "trinket 2")),
    ("Weapon", ("weapon",)), ("Off hand", ("off hand", "off hand weapon")),
    ("Relic", ("relic", "ranged")),
]


def canonical(name: str) -> str:
    name = re.sub(
        r"\s*\((?:H|N|OH|SP|Druid|Hunter|Mage|Paladin|Priest|Rogue|Shaman|Warlock)\)$",
        "",
        name,
        flags=re.I,
    )
    name = re.sub(r"[ -]v\d+$", "", name, flags=re.I)
    if name == "Austered Earthsiege Diamond":
        name = "Austere Earthsiege Diamond"
    return re.sub(r"[^a-z0-9]", "", name.lower())


def lua_string(value: str) -> str:
    return '"' + value.replace("\\", "\\\\").replace('"', '\\"') + '"'


def cache_path(cache_dir: Path, expansion: str, slug: str) -> Path:
    return cache_dir / expansion / f"{slug}.json"


def page_url(expansion: str, slug: str) -> str:
    prefix = "" if expansion == "tbc" else f"/{expansion}"
    return f"{BASE_URL}{prefix}/bis-list/{slug}/page-data.json"


def download_page(expansion: str, slug: str, target: Path) -> None:
    target.parent.mkdir(parents=True, exist_ok=True)
    request = urllib.request.Request(page_url(expansion, slug), headers={"User-Agent": USER_AGENT})
    try:
        with urllib.request.urlopen(request, timeout=45, context=HTTPS_CONTEXT) as response:
            payload = response.read()
        parsed = json.loads(payload)
        if parsed.get("result", {}).get("pageContext", {}).get("spec") != slug:
            raise RuntimeError("unexpected page payload")
        temporary = target.with_suffix(".tmp")
        temporary.write_bytes(payload)
        temporary.replace(target)
    except (urllib.error.URLError, json.JSONDecodeError, RuntimeError) as error:
        raise RuntimeError(f"cannot download {page_url(expansion, slug)}: {error}") from error


def ensure_cache(cache_dir: Path, refresh: bool, offline: bool) -> None:
    missing: list[tuple[str, str, Path]] = []
    for expansion, classes in SPECS.items():
        for specs in classes.values():
            for _, slug in specs:
                target = cache_path(cache_dir, expansion, slug)
                if refresh or not target.exists():
                    missing.append((expansion, slug, target))
    if not missing:
        print(f"wowtbc cache: {cache_dir} (all pages reused)")
        return
    if offline:
        names = ", ".join(f"{expansion}/{slug}" for expansion, slug, _ in missing[:5])
        raise RuntimeError(f"offline mode: {len(missing)} cache pages missing ({names})")
    print(f"wowtbc cache: downloading {len(missing)} page(s)")
    with ThreadPoolExecutor(max_workers=6) as executor:
        futures = {executor.submit(download_page, *entry): entry for entry in missing}
        for index, future in enumerate(as_completed(futures), 1):
            future.result()
            if index % 10 == 0 or index == len(missing):
                print(f"  cached {index}/{len(missing)}")


def parse_sql_row(line: str) -> list[str] | None:
    stripped = line.strip()
    if not stripped.startswith("("):
        return None
    stripped = stripped[1:]
    if stripped.endswith(",") or stripped.endswith(";"):
        stripped = stripped[:-1]
    if stripped.endswith(")"):
        stripped = stripped[:-1]
    return next(csv.reader([stripped], delimiter=",", quotechar="'", escapechar="\\"))


class ItemIndex(NamedTuple):
    by_name: dict[str, list[tuple[int, int]]]
    spells: dict[str, int]
    inventory_types: dict[int, int]
    fallback: dict[int, tuple[str, str, str]]


def read_icons(path: Path) -> dict[int, str]:
    if not path.exists():
        raise RuntimeError(f"3.3.5 ItemDisplayInfo.dbc not found: {path}")
    data = path.read_bytes()
    magic, count, fields, size, _ = struct.unpack_from("<4s4I", data)
    if (magic, fields, size) != (b"WDBC", 25, 100):
        raise RuntimeError(f"not a 3.3.5 ItemDisplayInfo.dbc: {path}")
    strings = 20 + count * size
    icons = {}
    for offset in range(20, strings, size):
        display, index = struct.unpack_from("<I16xI", data, offset)
        start = strings + index
        # The client resolves texture paths without the legacy .tga suffix.
        icons[display] = data[start:data.index(b"\0", start)].decode("utf-8").removesuffix(".tga")
    return icons


def load_item_index(item_sql: Path, display_dbc: Path) -> ItemIndex:
    if not item_sql.exists():
        raise RuntimeError(f"item_template.sql not found: {item_sql}")
    locale_sql = item_sql.with_name("item_template_locale.sql")
    if not locale_sql.exists():
        raise RuntimeError(f"item_template_locale.sql not found: {locale_sql}")
    with locale_sql.open(encoding="utf-8") as source:
        russian = {int(row[0]): row[2] for line in source
                   if "'ruRU'" in line and (row := parse_sql_row(line)) and row[1] == "ruRU"}
    icons = read_icons(display_dbc)
    fallback = {}
    result: dict[str, list[tuple[int, int]]] = defaultdict(list)
    spells = {}
    inventory_types = {}
    with item_sql.open(encoding="utf-8", errors="replace", newline="") as source:
        for line in source:
            row = parse_sql_row(line)
            if row is None or len(row) <= 72:
                continue
            try:
                item_id, item_level = int(row[0]), int(row[15])
            except ValueError:
                continue
            inventory_types[item_id] = int(row[12])
            name = row[4].strip()
            fallback[item_id] = (name, russian.get(item_id) or name, icons.get(int(row[5]), ""))
            result[canonical(name)].append((item_id, item_level))
            # Scrolls cast the actual enchant. Ring enchants have a formula only.
            if name.startswith("Scroll of Enchant ") and int(row[65]):
                key = name.removeprefix("Scroll of Enchant ").replace("Bracers -", "Bracer -")
                spells[canonical(key)] = int(row[65])
            elif name.startswith("Formula: Enchant Ring -"):
                spells[canonical(name.removeprefix("Formula: Enchant "))] = int(row[72])
    print(f"item index: {sum(map(len, result.values()))} records from {item_sql}")
    return ItemIndex(result, spells, inventory_types, fallback)


def get_context(cache_dir: Path, expansion: str, slug: str) -> dict[str, Any]:
    with cache_path(cache_dir, expansion, slug).open(encoding="utf-8") as source:
        return json.load(source)["result"]["pageContext"]


def direct_ids(context: dict[str, Any]) -> dict[str, int]:
    result: dict[str, int] = {}
    for section in ("gearData", "gemsData"):
        for entry in context.get(section, []) or []:
            match = re.search(r"(?:item=|/item/)(\d+)", entry.get("url", ""))
            if match:
                result[entry["name"]] = int(match.group(1))
    return result


def metadata_by_name(context: dict[str, Any]) -> dict[str, dict[str, Any]]:
    return {entry["name"]: entry for entry in context.get("gearData", []) or []}


def resolve_item_id(
    name: str,
    context: dict[str, Any],
    ids_from_page: dict[str, int],
    item_index: ItemIndex,
) -> int | None:
    lookup_name = ITEM_NAME_ALIASES.get(name, name)
    if name in ids_from_page:
        return ids_from_page[name]
    if name in ITEM_VARIANTS:
        return ITEM_VARIANTS[name]
    candidates = item_index.by_name.get(canonical(lookup_name), [])
    if not candidates:
        # Random-suffix greens are stored in item_template under their base
        # name (for example "Adventurer's Belt"), while wowtbc.gg includes
        # the rolled suffix ("of Healing", "of the Tiger", etc.).
        base_name = re.sub(r"\s+of\s+.+$", "", lookup_name, flags=re.I)
        candidates = item_index.by_name.get(canonical(base_name), [])
    if not candidates:
        return None
    if len(candidates) == 1:
        return candidates[0][0]
    if context.get("isClassic"):
        classic = [(i, level) for i, level in candidates if level <= 99]
        if classic:
            candidates = [max(classic, key=lambda entry: entry[1])]
    elif not context.get("isWrath") and name.startswith(("General's ", "High Warlord's ")):
        candidates = [max(candidates, key=lambda entry: entry[1])]
    metadata = metadata_by_name(context).get(name, {})
    item_level = metadata.get("ilvl")
    if item_level is not None:
        exact = [item_id for item_id, level in candidates if level == int(item_level)]
        if exact:
            return min(exact)
    return min(item_id for item_id, _ in candidates)


def enhancements(
    data: dict[str, Any],
    context: dict[str, Any],
    page_ids: dict[str, int],
    item_index: ItemIndex,
    used: set[int],
) -> str:
    fields = []
    name = (data.get("enchant") or {}).get("name")
    if name:
        spell = RUNE_SPELLS.get(name) or item_index.spells.get(canonical(name))
        if spell:
            fields.append(f"spell = {spell}")
        elif name == "Lesser Arcanum of Voracity":
            # All five variants have the same name. The source leaves the stat open.
            fields.append("voracity = true")
        else:
            item_id = resolve_item_id(name, context, page_ids, item_index)
            if not item_id:
                raise RuntimeError(f"unknown enchant: {name}")
            fields.append(f"enchant = {item_id}")
            used.add(item_id)
    gems = []
    for gem in data.get("gems") or []:
        name = gem.get("name")
        if not name:
            continue
        gem_id = resolve_item_id(name, context, page_ids, item_index)
        if not gem_id:
            raise RuntimeError(f"unknown gem: {name}")
        used.add(gem_id)
        gems.append(str(gem_id))
    if len(fields) + len(gems) > 4:
        raise RuntimeError(f"too many enhancements for the 2x2 icon grid: {data}")
    if gems:
        fields.append("gems = {" + ", ".join(gems) + "}")
    return ", ".join(fields)


def item_sort_key(item: dict[str, Any], phase_key: str) -> tuple[int, float]:
    phase_data = item.get(phase_key) or {}
    is_bis = 1 if phase_data.get("bis") else 0
    value = item.get("final_value")
    if value is None:
        value = item.get("value")
    try:
        numeric_value = float(value)
    except (TypeError, ValueError):
        numeric_value = -1e30
    return (-is_bis, -numeric_value)


def build_slot(
    context: dict[str, Any],
    phase: str,
    slot_name: str,
    raw_slots: tuple[str, ...],
    item_index: ItemIndex,
    unresolved: dict[str, set[str]],
    used: set[int],
) -> tuple[list[int], int, list[str]]:
    phase_key = PHASE_KEYS[phase]
    candidates = [
        item for item in context["bisList"]
        if item.get("name")
        and item.get("slot") in raw_slots
        and phase in (item.get("phase") or [])
    ]
    candidates.sort(key=lambda item: item_sort_key(item, phase_key))
    page_ids = direct_ids(context)
    item_ids: list[int] = []
    ranked: list[dict[str, Any]] = []
    for item in candidates:
        item_id = resolve_item_id(item["name"], context, page_ids, item_index)
        if item_id is None:
            unresolved["gear"].add(item["name"])
            continue
        # Some alternatives in the source are main-hand only or necklaces
        # listed under rings. Never recommend them in an incompatible slot.
        inventory_type = item_index.inventory_types[item_id]
        if slot_name == "Off hand" and inventory_type == 21:
            continue
        if slot_name == "Finger" and inventory_type != 11:
            continue
        if item_id not in item_ids:
            item_ids.append(item_id)
            ranked.append(item)
        if len(item_ids) == 6:
            break

    # Keep the rank: two rings and multiple BiS choices can have different gems.
    bis_count = 0
    by_rank = []
    for rank, item in enumerate(ranked, 1):
        data = item.get(phase_key) or {}
        if data.get("bis"):
            bis_count += 1
        fields = enhancements(data, context, page_ids, item_index, used)
        if fields:
            by_rank.append(f"[{rank}] = {{ {fields} }}")
    return item_ids, bis_count, by_rank


def generate_expansion(
    expansion: str,
    cache_dir: Path,
    item_index: ItemIndex,
) -> tuple[str, dict[str, set[str]]]:
    used = set()
    prefix = f"Bistooltip_{expansion}"
    output = [
        "-- Generated exclusively from cached wowtbc.gg BiS pages.",
        "-- Regenerate with: python3 tools/generate_wowtbc_bislists.py --offline",
        f"{prefix}_bislists = {{}}",
        f"{prefix}_classes = {{}}",
        "",
    ]
    unresolved: dict[str, set[str]] = {"gear": set()}
    for class_index, (class_name, specs) in enumerate(SPECS[expansion].items(), 1):
        spec_names = ", ".join(lua_string(name) for name, _ in specs)
        output.append(f'{prefix}_bislists[{lua_string(class_name)}] = {{}}')
        output.append(f'{prefix}_classes[{class_index}] = {{ name = {lua_string(class_name)}, specs = {{ {spec_names} }} }}')
    phases = ", ".join(lua_string(phase) for phase in PHASES[expansion])
    output.extend(["", f"{prefix}_phases = {{ {phases} }}", ""])

    for class_name, specs in SPECS[expansion].items():
        for spec_name, slug in specs:
            context = get_context(cache_dir, expansion, slug)
            output.append(f'{prefix}_bislists[{lua_string(class_name)}][{lua_string(spec_name)}] = {{}}')
            for phase in PHASES[expansion]:
                output.append(f'{prefix}_bislists[{lua_string(class_name)}][{lua_string(spec_name)}][{lua_string(phase)}] = {{}}')
                for slot_index, (slot_name, raw_slots) in enumerate(SLOTS, 1):
                    item_ids, bis_count, by_rank = build_slot(
                        context, phase, slot_name, raw_slots, item_index, unresolved, used
                    )
                    used.update(item_ids)
                    enh_lua = ", ".join(by_rank)
                    items_lua = "".join(f", [{index}] = {item_id}" for index, item_id in enumerate(item_ids, 1))
                    output.append(
                        f'{prefix}_bislists[{lua_string(class_name)}][{lua_string(spec_name)}]'
                        f'[{lua_string(phase)}][{slot_index}] = '
                        f'{{ ["slot_name"] = {lua_string(slot_name)}, bis = {bis_count}, enhs = {{ {enh_lua} }}{items_lua} }}'
                    )
            output.append("")
    # Include both variants even if the ranking only names one faction.
    pairs = (ROOT / "Bistooltip_horde_to_ali.lua").read_text(encoding="utf-8")
    for a, h in re.findall(r"Bistooltip_horde_to_ali\[(\d+)\] = (\d+)", pairs):
        if int(a) in used or int(h) in used:
            used.update((int(a), int(h)))
    output.extend(["Bistooltip_items = Bistooltip_items or {}", 'local ru = GetLocale() == "ruRU"'])
    for item_id in sorted(used):
        en, ru, icon = item_index.fallback[item_id]
        if not icon or "questionmark" in icon.lower():
            raise RuntimeError(f"missing icon for {item_id} {en}")
        output.append(f"Bistooltip_items[{item_id}] = {{ name = ru and {lua_string(ru)} "
                      f"or {lua_string(en)}, icon = {lua_string(icon)} }}")
    return "\n".join(output).rstrip() + "\n", unresolved


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--cache-dir", type=Path, default=DEFAULT_CACHE)
    parser.add_argument("--item-sql", type=Path, default=DEFAULT_ITEM_SQL)
    parser.add_argument("--item-display-dbc", type=Path, default=DEFAULT_CACHE / "ItemDisplayInfo.dbc")
    parser.add_argument("--refresh", action="store_true", help="redownload every wowtbc.gg page")
    parser.add_argument("--offline", action="store_true", help="fail instead of using the network")
    args = parser.parse_args()
    if args.refresh and args.offline:
        parser.error("--refresh and --offline cannot be used together")

    try:
        ensure_cache(args.cache_dir, args.refresh, args.offline)
        item_index = load_item_index(args.item_sql, args.item_display_dbc)
        all_unresolved: dict[str, set[str]] = {"gear": set()}
        for expansion in ("classic", "tbc", "wotlk"):
            lua, unresolved = generate_expansion(expansion, args.cache_dir, item_index)
            target = ROOT / f"Bistooltip_{expansion}_bislists.lua"
            target.write_text(lua, encoding="utf-8")
            for kind, names in unresolved.items():
                all_unresolved[kind].update(names)
            print(f"generated {target.name}")
        # T7/T8 used to be a second generated fragment. Keep the TOC entry
        # harmless for existing installations while all phases now live above.
        (ROOT / "Bistooltip_wotlk_bislists_t7_t8.lua").write_text(
            "-- WotLK T7/T8 data is generated in Bistooltip_wotlk_bislists.lua.\n",
            encoding="utf-8",
        )
        report = {
            kind: sorted(names) for kind, names in all_unresolved.items() if names
        }
        report_path = args.cache_dir / "unresolved.json"
        report_path.parent.mkdir(parents=True, exist_ok=True)
        report_path.write_text(json.dumps(report, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
        if report:
            counts = ", ".join(f"{kind}={len(names)}" for kind, names in report.items())
            print(f"unresolved entries skipped ({counts}); see {report_path}", file=sys.stderr)
        return 0
    except RuntimeError as error:
        print(f"error: {error}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
