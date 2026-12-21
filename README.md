Backport of the addon BiS-Tooltip for 3.3.5a https://www.curseforge.com/wow/addons/bis-tooltip

Included BiS data:

- Classic Era: Pre-Bis and P1-P6.
- The Burning Crusade: Pre-Bis, T4, T5, T6, Zul'Aman and Sunwell Plateau.
- Wrath of the Lich King: Pre-Bis, T7, T8, T9, T10 and T10.5.

Select the expansion in the addon's `Data source` setting. Existing installations keep WotLK selected after upgrading.

Use `Tooltip phases` to choose which phases appear in item tooltips. All phases are enabled by default. Each character saves a separate selection for each expansion. The BiS list always includes every phase.

Open `/bistooltip` and choose a class, specialization and phase. The small icons show the first item's enhancements. Hold Shift before hovering over an item in the BiS list to see its own enchant and gems for the selected setup, including repeated gems. Alternatives only show recommendations supplied by the source. Blood DPS has full recommendations for T10 and T10.5 only.

Data source:

- All Classic Era, TBC and WotLK rankings, enchants and gems are generated exclusively from cached [wowtbc.gg](https://wowtbc.gg/) page data.
- The generator uses AzerothCore 3.3.5 `item_template` to resolve items, check slots and look up spell IDs from enchanting scrolls and formulas. The bundled faction table uses Alliance IDs as keys and Horde IDs as values.

Regeneration:

Place the 3.3.5 client file `ItemDisplayInfo.dbc` in `tools/cache/wowtbc/` or pass `--item-display-dbc`. Keep `item_template_locale.sql` beside AzerothCore's `item_template.sql` (select the latter with `--item-sql`). These supply icon paths and Russian and English item names when the server does not return a link. The client still supplies the full tooltip when available.

```sh
python3 tools/generate_wowtbc_bislists.py
```

Downloaded page JSON is cached in `tools/cache/wowtbc` and reused on the next run. Use `--offline` to prohibit network access or `--refresh` to replace the cache from wowtbc.gg.
