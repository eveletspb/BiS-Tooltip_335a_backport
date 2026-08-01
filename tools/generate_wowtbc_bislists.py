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
import sys
import urllib.error
import urllib.request
from collections import defaultdict
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path
from typing import Any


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
        r"\s*\((?:H|N|OH|SP|Druid|Hunter|Paladin|Priest|Rogue|Shaman|Warlock)\)$",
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


def load_item_index(item_sql: Path) -> dict[str, list[tuple[int, int]]]:
    if not item_sql.exists():
        raise RuntimeError(f"item_template.sql not found: {item_sql}")
    result: dict[str, list[tuple[int, int]]] = defaultdict(list)
    with item_sql.open(encoding="utf-8", errors="replace", newline="") as source:
        for line in source:
            row = parse_sql_row(line)
            if row is None or len(row) <= 15:
                continue
            try:
                item_id, item_level = int(row[0]), int(row[15])
            except ValueError:
                continue
            result[canonical(row[4])].append((item_id, item_level))
    print(f"item index: {sum(map(len, result.values()))} records from {item_sql}")
    return result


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
    item_index: dict[str, list[tuple[int, int]]],
) -> int | None:
    lookup_name = ITEM_NAME_ALIASES.get(name, name)
    if name in ids_from_page:
        return ids_from_page[name]
    candidates = item_index.get(canonical(lookup_name), [])
    if not candidates:
        # Random-suffix greens are stored in item_template under their base
        # name (for example "Adventurer's Belt"), while wowtbc.gg includes
        # the rolled suffix ("of Healing", "of the Tiger", etc.).
        base_name = re.sub(r"\s+of\s+.+$", "", lookup_name, flags=re.I)
        candidates = item_index.get(canonical(base_name), [])
    if not candidates:
        return None
    metadata = metadata_by_name(context).get(name, {})
    item_level = metadata.get("ilvl")
    if item_level is not None:
        exact = [item_id for item_id, level in candidates if level == int(item_level)]
        if exact:
            return min(exact)
    return min(item_id for item_id, _ in candidates)


def enchant_description(context: dict[str, Any], name: str) -> str:
    for entry in context.get("enchantsData", []) or []:
        if entry.get("name") == name:
            return entry.get("description") or entry.get("use") or entry.get("equip") or ""
    return ""


def enhancement_for_enchant(
    enchant: dict[str, Any],
    context: dict[str, Any],
    ids_from_page: dict[str, int],
    item_index: dict[str, list[tuple[int, int]]],
) -> dict[str, Any] | None:
    name = enchant.get("name")
    if not name:
        return None
    if not enchant.get("recipe"):
        item_id = resolve_item_id(name, context, ids_from_page, item_index)
        if item_id:
            return {"type": "item", "id": item_id}
    return {
        "type": "text",
        "name": name,
        "description": enchant_description(context, name),
    }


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
    item_index: dict[str, list[tuple[int, int]]],
    unresolved: dict[str, set[str]],
) -> tuple[list[int], list[dict[str, Any]]]:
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
        if item_id not in item_ids:
            item_ids.append(item_id)
            ranked.append(item)
        if len(item_ids) == 6:
            break

    enhancements: list[dict[str, Any]] = []
    chosen_raw_slots: set[str] = set()
    for item in ranked:
        raw_slot = item.get("slot", "")
        phase_data = item.get(phase_key) or {}
        if not phase_data.get("bis") or raw_slot in chosen_raw_slots:
            continue
        chosen_raw_slots.add(raw_slot)
        enchant = enhancement_for_enchant(phase_data.get("enchant") or {}, context, page_ids, item_index)
        if enchant:
            enhancements.append(enchant)
        for gem in phase_data.get("gems") or []:
            gem_id = resolve_item_id(gem["name"], context, page_ids, item_index)
            if gem_id:
                enhancements.append({"type": "item", "id": gem_id})
            else:
                unresolved["gems"].add(gem["name"])
    return item_ids, enhancements


def format_enhancement(enhancement: dict[str, Any]) -> str:
    if enhancement["type"] == "item":
        return f'{{ ["type"] = "item", ["id"] = {enhancement["id"]} }}'
    return (
        '{ ["type"] = "text", ["name"] = '
        + lua_string(enhancement["name"])
        + ', ["description"] = '
        + lua_string(enhancement.get("description", ""))
        + " }"
    )


def generate_expansion(
    expansion: str,
    cache_dir: Path,
    item_index: dict[str, list[tuple[int, int]]],
) -> tuple[str, dict[str, set[str]]]:
    prefix = f"Bistooltip_{expansion}"
    output = [
        "-- Generated exclusively from cached wowtbc.gg BiS pages.",
        "-- Regenerate with: python3 tools/generate_wowtbc_bislists.py --offline",
        f"{prefix}_bislists = {{}}",
        f"{prefix}_classes = {{}}",
        "",
    ]
    unresolved: dict[str, set[str]] = {"gear": set(), "gems": set()}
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
                    item_ids, enhancements = build_slot(
                        context, phase, slot_name, raw_slots, item_index, unresolved
                    )
                    enh_lua = ", ".join(format_enhancement(entry) for entry in enhancements)
                    items_lua = "".join(f", [{index}] = {item_id}" for index, item_id in enumerate(item_ids, 1))
                    output.append(
                        f'{prefix}_bislists[{lua_string(class_name)}][{lua_string(spec_name)}]'
                        f'[{lua_string(phase)}][{slot_index}] = '
                        f'{{ ["slot_name"] = {lua_string(slot_name)}, ["enhs"] = {{ {enh_lua} }}{items_lua} }}'
                    )
            output.append("")
    return "\n".join(output).rstrip() + "\n", unresolved


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--cache-dir", type=Path, default=DEFAULT_CACHE)
    parser.add_argument("--item-sql", type=Path, default=DEFAULT_ITEM_SQL)
    parser.add_argument("--refresh", action="store_true", help="redownload every wowtbc.gg page")
    parser.add_argument("--offline", action="store_true", help="fail instead of using the network")
    args = parser.parse_args()
    if args.refresh and args.offline:
        parser.error("--refresh and --offline cannot be used together")

    try:
        ensure_cache(args.cache_dir, args.refresh, args.offline)
        item_index = load_item_index(args.item_sql)
        all_unresolved: dict[str, set[str]] = {"gear": set(), "gems": set()}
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
