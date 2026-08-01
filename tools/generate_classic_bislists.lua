local inputPath, outputPath = ...

assert(inputPath, "usage: lua tools/generate_classic_bislists.lua <BiSData_Vanilla.lua> <output.lua>")
assert(outputPath, "missing output path")

dofile(inputPath)
assert(type(BiSData) == "table", "BiSData was not loaded")

local classOrder = {
    "Druid", "Hunter", "Mage", "Paladin", "Priest",
    "Rogue", "Shaman", "Warrior", "Warlock",
}

local specsByClass = {
    Druid = { "Balance", "Feral tank", "Feral dps", "Restoration" },
    Hunter = { "DPS" },
    Mage = { "DPS" },
    Paladin = { "Holy", "Protection", "Retribution" },
    Priest = { "Holy", "Shadow" },
    Rogue = { "Dagger", "Sword" },
    Shaman = { "Elemental", "Enhancement", "Restoration" },
    Warrior = { "Fury", "Protection" },
    Warlock = { "DPS" },
}

local phases = {
    "P1 PreRaid", "P2 PreRaid", "P3 MC", "P4 BWL",
    "P5 ZG", "P6 AQ", "P7 Naxx",
}

local slotDefinitions = {
    { "Head", { "Head" } },
    { "Neck", { "Neck" } },
    { "Shoulder", { "Shoulder" } },
    { "Back", { "Back" } },
    { "Chest", { "Chest" } },
    { "Wrist", { "Wrists" } },
    { "Hands", { "Hands" } },
    { "Waist", { "Waist" } },
    { "Legs", { "Legs" } },
    { "Feet", { "Feet" } },
    { "Finger", { "Finger", "RFinger" } },
    { "Trinket", { "Trinket", "RTrinket" } },
    { "Weapon", { "MainHand" } },
    { "Off hand", { "SecondaryHand" } },
    { "Relic", { "Relic" } },
}

local function phaseFromName(name)
    local phase = tonumber(name:match("p(%d)"))
    return phase and phases[phase]
end

local function specFromName(className, name)
    name = name:lower()

    if className == "Druid" then
        if name:find("balance", 1, true) then return "Balance" end
        if name:find("feral, bear", 1, true) then return "Feral tank" end
        if name:find("feral, cat", 1, true) then return "Feral dps" end
        if name:find("resto", 1, true) then return "Restoration" end
    elseif className == "Hunter" or className == "Mage" or className == "Warlock" then
        return "DPS"
    elseif className == "Paladin" then
        if name:find("holy", 1, true) then return "Holy" end
        if name:find("protection", 1, true) then return "Protection" end
        if name:find("retribution", 1, true) then return "Retribution" end
    elseif className == "Priest" then
        if name:find("holy", 1, true) then return "Holy" end
        if name:find("shadow", 1, true) then return "Shadow" end
    elseif className == "Rogue" then
        if name:find("dagger", 1, true) then return "Dagger" end
        if name:find("sword", 1, true) then return "Sword" end
    elseif className == "Shaman" then
        if name:find("elemental", 1, true) then return "Elemental" end
        if name:find("enhancement", 1, true) then return "Enhancement" end
        if name:find("resto", 1, true) then return "Restoration" end
    elseif className == "Warrior" then
        if name:find("fury", 1, true) then return "Fury" end
        if name:find("prot", 1, true) then return "Protection" end
    end
end

local lists = {}
for _, className in ipairs(classOrder) do
    lists[className] = {}
    for _, specName in ipairs(specsByClass[className]) do
        lists[className][specName] = {}
        for _, phaseName in ipairs(phases) do
            lists[className][specName][phaseName] = {}
        end
    end
end

for className, sourceLists in pairs(BiSData) do
    local sourceNames = {}
    for sourceName in pairs(sourceLists) do
        table.insert(sourceNames, sourceName)
    end
    table.sort(sourceNames)

    for _, sourceName in ipairs(sourceNames) do
        local specName = specFromName(className, sourceName)
        local phaseName = phaseFromName(sourceName)
        local sourceItems = sourceLists[sourceName]

        if specName and phaseName then
            local target = lists[className][specName][phaseName]
            for slotIndex, definition in ipairs(slotDefinitions) do
                local slot = target[slotIndex]
                if not slot then
                    slot = { slot_name = definition[1], enhs = {} }
                    target[slotIndex] = slot
                end

                for _, sourceSlot in ipairs(definition[2]) do
                    local itemId = sourceItems[sourceSlot]
                    if itemId and itemId > 0 then
                        local exists = false
                        for _, existingId in ipairs(slot) do
                            if existingId == itemId then
                                exists = true
                                break
                            end
                        end
                        if not exists and #slot < 6 then
                            table.insert(slot, itemId)
                        end
                    end
                end
            end
        end
    end
end

local output = assert(io.open(outputPath, "w"))
local function write(line)
    output:write(line, "\n")
end

write("-- Generated from Zentarg/BiSTracker Classic Era data.")
write("-- Regenerate with: lua tools/generate_classic_bislists.lua <BiSData_Vanilla.lua> Bistooltip_classic_bislists.lua")
write("Bistooltip_classic_bislists = {}")
write("Bistooltip_classic_classes = {}")
write("")

for classIndex, className in ipairs(classOrder) do
    write(string.format("Bistooltip_classic_bislists[%q] = {}", className))
    local specs = specsByClass[className]
    local quotedSpecs = {}
    for _, specName in ipairs(specs) do
        table.insert(quotedSpecs, string.format("%q", specName))
    end
    write(string.format(
        "Bistooltip_classic_classes[%d] = { name = %q, specs = { %s } }",
        classIndex, className, table.concat(quotedSpecs, ", ")
    ))
end

local quotedPhases = {}
for _, phaseName in ipairs(phases) do
    table.insert(quotedPhases, string.format("%q", phaseName))
end
write("")
write("Bistooltip_classic_phases = { " .. table.concat(quotedPhases, ", ") .. " }")
write("")

for classIndex, className in ipairs(classOrder) do
    for specIndex, specName in ipairs(specsByClass[className]) do
        write(string.format("Bistooltip_classic_bislists[%q][%q] = {}", className, specName))
        for _, phaseName in ipairs(phases) do
            local phaseData = lists[className][specName][phaseName]
            write(string.format("Bistooltip_classic_bislists[%q][%q][%q] = {}", className, specName, phaseName))
            for slotIndex, slot in ipairs(phaseData) do
                local itemValues = {}
                for itemIndex, itemId in ipairs(slot) do
                    table.insert(itemValues, string.format("[%d] = %d", itemIndex, itemId))
                end
                local suffix = #itemValues > 0 and ", " .. table.concat(itemValues, ", ") or ""
                write(string.format(
                    "Bistooltip_classic_bislists[%q][%q][%q][%d] = { slot_name = %q, enhs = {}%s }",
                    className, specName, phaseName, slotIndex, slot.slot_name, suffix
                ))
            end
        end
        if classIndex < #classOrder or specIndex < #specsByClass[className] then
            write("")
        end
    end
end

output:close()
