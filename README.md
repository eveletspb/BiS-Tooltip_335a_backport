Backport of the addon BiS-Tooltip for 3.3.5a https://www.curseforge.com/wow/addons/bis-tooltip

Included BiS data:

- Classic Era: Pre-Bis and P1-P6.
- The Burning Crusade: Pre-Bis, T4, T5, T6, Zul'Aman and Sunwell Plateau.
- Wrath of the Lich King: Pre-Bis, T7, T8, T9, T10 and T10.5.

Select the expansion in the addon's `Data source` setting. Existing installations keep WotLK selected after upgrading.

Data source:

- All Classic Era, TBC and WotLK rankings, enchants and gems are generated exclusively from cached [wowtbc.gg](https://wowtbc.gg/) page data.
- Item IDs are resolved against the local AzerothCore 3.3.5 `item_template` only so the cached names can be displayed by the game client.

Regeneration:

```sh
python3 tools/generate_wowtbc_bislists.py
```

Downloaded page JSON is cached in `tools/cache/wowtbc` and reused on the next run. Use `--offline` to prohibit network access or `--refresh` to replace the cache from wowtbc.gg.
