local eventFrame = CreateFrame("Frame", nil, UIParent)
Bistooltip_phases_string = ""

local function specHighlighted(class_name, spec_name)
    return (BistooltipAddon.db.char.highlight_spec.spec_name == spec_name and
               BistooltipAddon.db.char.highlight_spec.class_name == class_name)
end

local function specFiltered(class_name, spec_name)
    if specHighlighted(class_name, spec_name) then
        return false
    end
    if IsAltKeyDown() then
        return false
    end
    if BistooltipAddon.db.char.filter_specs[class_name] then
        return not BistooltipAddon.db.char.filter_specs[class_name][spec_name]
    end
    return false
end

local function classNamesFiltered()
    if BistooltipAddon.db.char.filter_class_names then
        return true
    end
end

local function getFilteredItem(item)
    local filtered_item = {}

    for ki, spec in ipairs(item) do
        local class_name = spec.class_name
        local spec_name = spec.spec_name
        if (not specFiltered(class_name, spec_name)) then
            table.insert(filtered_item, spec)
        end
    end
    return filtered_item
end

local function printSpecLine(tooltip, slot, class_name, spec_name)
    local slot_name = slot.name
    local slot_ranks = slot.ranks
    local prefix = "   "
    if BistooltipAddon.db.char.filter_class_names then
        prefix = ""
    end
    local left_text = prefix .. "|T" .. Bistooltip_spec_icons[class_name][spec_name] .. ":14|t " .. BistooltipL(spec_name)
    if (slot_name == "Off hand" or slot_name == "Weapon" or slot_name == "Weapon 1h" or slot_name == "Weapon 2h") then
        left_text = left_text .. " (" .. BistooltipL(slot_name) .. ")"
    end
    tooltip:AddDoubleLine(left_text, slot_ranks, 1, 0.8, 0)
end

local function printClassName(tooltip, class_name)
    tooltip:AddLine(BistooltipL(class_name), 1, 0.8, 0)
end

-- The bundled table is keyed by Alliance IDs, despite its historical name.
local allianceToHorde = Bistooltip_horde_to_ali
local hordeToAlliance = {}
for alliance, horde in pairs(allianceToHorde) do
    hordeToAlliance[horde] = alliance
end
local factionItems = UnitFactionGroup("player") == "Horde" and allianceToHorde or hordeToAlliance

function BistooltipAddon:factionItem(id)
    return factionItems[id] or id
end

local function enhancementName(id)
    return GetItemInfo(id) or Bistooltip_items[id].name
end

function BistooltipAddon:addEnhancements(tooltip, data)
    local enchant
    if data.spell then
        enchant = GetSpellInfo(data.spell) or ("ID " .. data.spell)
    elseif data.enchant then
        enchant = enhancementName(data.enchant)
    elseif data.voracity then
        enchant = BistooltipL("Lesser Arcanum of Voracity (+8 to one attribute of your choice)")
    end
    if enchant then
        tooltip:AddLine(BistooltipL("Enchant") .. "  " .. enchant, 0.5, 1, 0.5, true)
    end
    for _, gem in ipairs(data.gems or {}) do
        tooltip:AddLine(BistooltipL("Gem") .. "  " .. enhancementName(gem), 0.5, 0.85, 1, true)
    end
end

function BistooltipAddon:addSelectedEnhancements(tooltip, id)
    if not IsShiftKeyDown() then return end
    local selected = BistooltipAddon.db.char
    local class = Bistooltip_classes[selected.class_index]
    local spec = class and class.specs[selected.spec_index]
    local phase = Bistooltip_phases[selected.phase_index]
    if not spec or not phase then return end
    for _, slot in ipairs(Bistooltip_bislists[class.name][spec][phase]) do
        for rank, data in pairs(slot.enhs) do
            if BistooltipAddon:factionItem(slot[rank]) == id then
                tooltip:AddLine(BistooltipL(class.name) .. " - " .. BistooltipL(spec) .. " - " ..
                    BistooltipL(phase) .. " - " .. BistooltipL(slot.slot_name), 1, 0.82, 0)
                BistooltipAddon:addEnhancements(tooltip, data)
                break
            end
        end
    end
end

function searchIDInBislistsClassSpec(structure, id, class, spec)
    local paths = {}
    local seen = {} -- To track unique phase labels

    -- Sort phases according to the selected data source.
    local sortedPhases = {}
    for _, phase in ipairs(Bistooltip_phases) do
        if structure[class] and structure[class][spec] and structure[class][spec][phase] then
            table.insert(sortedPhases, phase)
        end
    end

    -- Iterate over sorted phases
    for _, phase in ipairs(sortedPhases) do
        local items = structure[class][spec][phase]

        for index, itemData in pairs(items) do
            if type(itemData) == "table" and itemData[1] then
                for i, itemId in ipairs(itemData) do
                    if BistooltipAddon:factionItem(itemId) == id then
                        -- Determine the phase label based on the value of i
                        local phaseLabel
                        if i <= itemData.bis then
                            phaseLabel = BistooltipL(phase) .. " BIS"
                        else
                            phaseLabel = BistooltipL(phase) .. " " .. BistooltipL("alt") .. " " .. i
                        end

                        -- Add phase label to paths if not already seen
                        if not seen[phaseLabel] then
                            table.insert(paths, phaseLabel)
                            seen[phaseLabel] = true
                        end
                    end
                end
            end
        end
    end

    if #paths > 0 then
        return table.concat(paths, " / ")
    else
        return nil
    end
end

local function caseInsensitivePairs(t)
    local keys = {}
    for k in pairs(t) do
        table.insert(keys, k)
    end
    table.sort(keys, function(a, b)
        return a:lower() < b:lower()
    end)
    local i = 0
    return function()
        i = i + 1
        local k = keys[i]
        if k then
            return k, t[k]
        end
    end
end

-- Function to calculate the length of a string without color codes
local function getStringLength(str)
    return string.len(string.gsub(str, "|c%x%x%x%x%x%x%x%x", ""):gsub("|r", ""))
end

function table.contains(table, element)
    for _, value in pairs(table) do
        if value == element then
            return true
        end
    end
    return false
end

-- Initialize DataStore_Inventory as a local variable
local DataStore_Inventory = DataStore_Inventory or nil

local function GetItemSource(itemId)
    local source

    -- Function to replace specific instance names
    local function formatInstanceName(instance)
        -- Normalize instance name for comparison (if needed)
        local tmpInstance = string.lower(instance)

        -- Replace "The Obsidian Sanctum(Heroic)" with "The Obsidian Sanctum(25)"

        if tmpInstance == "the obsidian sanctum (heroic)" then
            instance = "The Obsidian Sanctum(25)"
        elseif tmpInstance == "the eye of eternity (heroic)" then
            instance = "The Eye Of Eternity (25)"
        elseif tmpInstance == "naxxramas (heroic)" then
            instance = "Naxxramas (25)"
        elseif tmpInstance == "ulduar (heroic)" then
            instance = "Ulduar (25)"
        end

        return instance
    end

    -- First, check the lootTable (assuming lootTable is defined somewhere)
    for zone, bosses in pairs(lootTable) do
        for boss, items in pairs(bosses) do
            if table.contains(items, itemId) then
                local formattedZone = formatInstanceName(zone)
                source = "|cFFFFFFFF" .. BistooltipL("Source:") .. "|r |cFF00FF00[" .. formattedZone .. "] - " .. boss .. "|r"
                break
            end
        end
        if source then
            break
        end
    end

    -- If not found in lootTable, fallback to DataStore_Inventory (example usage)
    if not source and DataStore_Inventory and DataStore_Inventory.GetSource then
        local Instance, Boss = DataStore_Inventory:GetSource(itemId)
        if Instance and Boss then
            local formattedInstance = formatInstanceName(Instance)
            source = "|cFFFFFFFF" .. BistooltipL("Source:") .. "|r |cFF00FF00[" .. formattedInstance .. "] - " .. Boss .. "|r"
        end
    end

    if not source and questSourceTable and questSourceTable[itemId] then
        local questSource = questSourceTable[itemId]
        source = "|cFFFFFFFF" .. BistooltipL("Source:") .. "|r |cFF00FF00[" .. questSource.source .. "] - " .. questSource.quest .. "|r"
    end

    return source
end

-- Function to handle item tooltip
local function OnGameTooltipSetItem(tooltip)
    local owner = tooltip:GetOwner()
    local widget = owner and owner.obj
    local inList = type(widget) == "table" and widget.GetUserData and widget:GetUserData("BistooltipGear")
    local ctrlRequired = BistooltipAddon.db.char.tooltip_with_ctrl and not IsControlKeyDown()
    if ctrlRequired and not inList then return end

    local _, link = tooltip:GetItem()
    if not link then
        return
    end

    local _, itemId, _, _, _, _, _, _, _, _, _, _, _, _ = strsplit(":", link)
    itemId = tonumber(itemId)

    if not itemId then
        return
    end

    local factionId = BistooltipAddon:factionItem(itemId)
    if inList then BistooltipAddon:addSelectedEnhancements(tooltip, factionId) end
    if ctrlRequired then return end

    -- -- Iterate through each class and specialization
    for class, specs in caseInsensitivePairs(Bistooltip_spec_icons) do
        for spec, icon in pairs(specs) do
            -- Skip the 'classIcon' entry
            if spec ~= "classIcon" then
                -- The item tooltip is built separately from the regular BIS
                -- list rendering, so apply the same spec filter here too.
                local foundPhases
                if not specFiltered(class, spec) then
                    -- Search for the item ID in the current class and spec
                    foundPhases = searchIDInBislistsClassSpec(Bistooltip_bislists, factionId, class, spec)
                end

                -- Only proceed if search function returns a non-nil value
                if foundPhases then
                    -- Create a single line with icon, class, spec, and found phases
                    local iconString = string.format("|T%s:18|t", icon) -- 18 is the size of the icon
                    local lineText = string.format("%s %s - %s", iconString, BistooltipL(class), BistooltipL(spec))
                    -- tooltip:AddLine(lineText, 1, 1, 1)
                    tooltip:AddDoubleLine(lineText, foundPhases, 1, 1, 0, 1, 1, 0)

                    -- Add spacing between entries
                    -- tooltip:AddLine(" ", 1, 1, 0)
                end
            end
        end
    end

    -- if Bistooltip_char_equipment and Bistooltip_char_equipment[itemId] ~= nil then
    --     tooltip:AddLine(" ", 1, 1, 0)
    --     if Bistooltip_char_equipment[itemId] == 2 then
    --         tooltip:AddLine("You have this item equipped", 0.074, 0.964, 0.129)
    --     else
    --         tooltip:AddLine("You have this item in your inventory", 0.074, 0.964, 0.129)
    --     end
    -- end

    -- tooltip:AddLine(" ", 1, 1, 0)
    -- tooltip:AddLine("Hold ALT to disable spec filtering", 0.6, 0.6, 0.6)

    -- Fetch item source information
    local itemSource = GetItemSource(itemId)

    -- Add item source information to tooltip if available
    if itemSource then
        tooltip:AddLine(" ", 1, 1, 0)
        tooltip:AddLine(itemSource, 1, 1, 1)
        tooltip:AddLine(" ", 1, 1, 0)
    end
end

function BistooltipAddon:initBisTooltip()
    eventFrame:RegisterEvent("MODIFIER_STATE_CHANGED")
    eventFrame:SetScript("OnEvent", function(_, _, e_key, _, _)
        if GameTooltip:GetOwner() then
            if GameTooltip:GetOwner().hasItem then
                return
            end

            if e_key == "RALT" or e_key == "LALT" then
                local _, link = GameTooltip:GetItem()
                if link then
                    GameTooltip:SetHyperlink("|cff9d9d9d|Hitem:3299::::::::20:257::::::|h[Fractured Canine]|h|r")
                    GameTooltip:SetHyperlink(link)
                end
            end
        end
    end)

    GameTooltip:HookScript("OnTooltipSetItem", OnGameTooltipSetItem)
    ItemRefTooltip:HookScript("OnTooltipSetItem", OnGameTooltipSetItem)
end
