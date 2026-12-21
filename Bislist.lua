local AceGUI = LibStub("AceGUI-3.0")

local class = nil
local spec = nil
local phase = nil
local class_index = nil
local spec_index = nil
local phase_index = nil

local class_options = {}
local class_options_to_class = {}

local spec_options = {}
local spec_options_to_spec = {}
local spec_frame = nil
local main_frame = nil

local classDropdown = nil
local specDropdown = nil
local phaseDropDown = nil

local checkmarks = {}
local loader = CreateFrame("Frame")
local query = CreateFrame("GameTooltip", "BistooltipItemQuery", UIParent, "GameTooltipTemplate")
local pending = {}
local elapsed = 0
loader:Hide()

local function clearPending()
    loader:Hide()
    pending = {}
    elapsed = 0
end

local function itemString(id)
    return "item:" .. id .. ":0:0:0:0:0:0:0"
end

-- 3.3.5 can supply an icon before the server has returned the item link.
-- Query a few distinct IDs per tick without changing the player's tooltip.
loader:SetScript("OnUpdate", function(self, dt)
    elapsed = elapsed + dt
    if elapsed < 0.15 then return end
    elapsed = 0
    local requests = 0
    for id, entry in pairs(pending) do
        local _, link, _, _, _, _, _, _, _, icon = GetItemInfo(id)
        if link then
            pending[id] = nil
            for _, widget in ipairs(entry.widgets) do
                if icon then widget:SetImage(icon) end
                if GameTooltip:IsOwned(widget.frame) then widget:Fire("OnEnter") end
            end
        elseif entry.wait > 0 then
            entry.wait = entry.wait - 1
        elseif entry.attempts >= 3 then
            pending[id] = nil
        elseif requests < 4 then
            entry.attempts = entry.attempts + 1
            entry.wait = 20
            requests = requests + 1
            query:SetOwner(UIParent, "ANCHOR_NONE")
            query:SetHyperlink(itemString(id))
            query:Hide()
        end
    end
    if not next(pending) then self:Hide() end
end)

local function queueItem(id, widget)
    if not pending[id] then
        pending[id] = { widgets = {}, attempts = 0, wait = 0 }
    end
    if widget then table.insert(pending[id].widgets, widget) end
    loader:Show()
end

local function createIcon(size, texture)
    local widget = AceGUI:Create("Icon")
    widget:SetImageSize(size, size)
    widget:SetWidth(size + 4)
    widget:SetHeight(size + 5)
    widget:SetImage(texture)
    widget:SetCallback("OnLeave", function() GameTooltip:Hide() end)
    return widget
end

local function createItemFrame(id, size, gear)
    local _, link, _, _, _, _, _, _, _, icon = GetItemInfo(id)
    local widget = createIcon(size, icon or GetItemIcon(id) or "Interface\\Icons\\INV_Misc_PocketWatch_01")
    if not link then queueItem(id, widget) end
    if gear then
        widget:SetUserData("BistooltipGear", true)
        if Bistooltip_char_equipment[id] then
            local mark = widget.frame:CreateTexture(nil, "OVERLAY")
            mark:SetWidth(32)
            mark:SetHeight(32)
            mark:SetPoint("CENTER", 6, -8)
            mark:SetTexture("Interface\\AddOns\\Bistooltip\\checkmark-16.tga")
            table.insert(checkmarks, mark)
        end
    end
    widget:SetCallback("OnClick", function()
        local _, current = GetItemInfo(id)
        if current then SetItemRef(itemString(id), current, "LeftButton") end
    end)
    widget:SetCallback("OnEnter", function()
        GameTooltip:SetOwner(widget.frame, "ANCHOR_RIGHT")
        local _, current = GetItemInfo(id)
        if current then
            GameTooltip:SetHyperlink(current)
        else
            GameTooltip:AddLine(Bistooltip_enhancement_names[id] or ("ID " .. id), 1, 1, 1)
            GameTooltip:AddLine(BistooltipL("Waiting for item data"), 1, 0.82, 0)
            if gear then BistooltipAddon:addSelectedEnhancements(GameTooltip, id) end
            if not pending[id] then queueItem(id, widget) end
            GameTooltip:Show()
        end
    end)
    return widget
end

local function createEnchantFrame(data)
    if data.enchant then return createItemFrame(data.enchant, 16) end
    local spell = data.spell
    local icon = spell and select(3, GetSpellInfo(spell))
    local widget = createIcon(16, icon or "Interface\\Icons\\Trade_Engraving")
    widget:SetCallback("OnEnter", function()
        GameTooltip:SetOwner(widget.frame, "ANCHOR_RIGHT")
        if spell and GetSpellInfo(spell) then
            GameTooltip:SetHyperlink("spell:" .. spell)
        else
            BistooltipAddon:addEnhancements(GameTooltip, data)
            GameTooltip:Show()
        end
    end)
    if spell then
        widget:SetCallback("OnClick", function()
            local link = GetSpellLink(spell)
            if link then SetItemRef("spell:" .. spell, link, "LeftButton") end
        end)
    end
    return widget
end

-- AceGUI's Flow padding pushes the second pair of icons into the next row.
AceGUI:RegisterLayout("BisTooltipEnhancements", function(content, children)
    for i, child in ipairs(children) do
        child.frame:ClearAllPoints()
        child.frame:SetPoint("TOPLEFT", content, "TOPLEFT", ((i - 1) % 2) * 21, -math.floor((i - 1) / 2) * 21)
        child.frame:Show()
    end
end)

local function createEnhancementsFrame(data)
    if not data then return AceGUI:Create("Label") end
    local frame = AceGUI:Create("SimpleGroup")
    frame:SetLayout("BisTooltipEnhancements")
    frame:SetWidth(42)
    frame:SetHeight(42)
    frame:SetAutoAdjustHeight(false)
    if data.spell or data.enchant or data.voracity then
        frame:AddChild(createEnchantFrame(data))
    end
    for _, id in ipairs(data.gems or {}) do
        frame:AddChild(createItemFrame(id, 16))
    end
    return frame
end

local function drawItemSlot(slot)
    local f = AceGUI:Create("Label")
    f:SetText(BistooltipL(slot.slot_name))
    f:SetFont("Fonts\\FRIZQT__.TTF", 14, "")
    spec_frame:AddChild(f)
    spec_frame:AddChild(createEnhancementsFrame(slot.enhs[1]))
    for rank = 1, 6 do
        local id = slot[rank]
        if id then
            spec_frame:AddChild(createItemFrame(BistooltipAddon:factionItem(id), 40, true))
            local data = slot.enhs[rank]
            if rank > 1 and data then
                if data.enchant and not GetItemInfo(data.enchant) then queueItem(data.enchant) end
                for _, gem in ipairs(data.gems or {}) do
                    if not GetItemInfo(gem) then queueItem(gem) end
                end
            end
        else
            spec_frame:AddChild(AceGUI:Create("Label"))
        end
    end
end

local function drawTableHeader(frame)
    local f = AceGUI:Create("Label")
    f:SetText(BistooltipL("Slot"))
    f:SetFont("Fonts\\FRIZQT__.TTF", 14, "")
    local color = 0.6
    f:SetColor(color, color, color)
    frame:AddChild(f)
    local header = AceGUI:Create("Label")
    header:SetText(BistooltipL("Top 1 +"))
    header:SetColor(color, color, color)
    frame:AddChild(header)
    for i = 1, 6 do
        f = AceGUI:Create("Label")
        f:SetText(BistooltipL("Top") .. " " .. i)
        f:SetColor(color, color, color)
        frame:AddChild(f)
    end
end

local function saveData()
    BistooltipAddon.db.char.class_index = class_index
    BistooltipAddon.db.char.spec_index = spec_index
    BistooltipAddon.db.char.phase_index = phase_index
end

local function clearCheckMarks()
    for key, value in ipairs(checkmarks) do
        value:SetTexture(nil)
    end
    checkmarks = {}
end

local function drawSpecData()
    clearCheckMarks()
    clearPending()
    saveData()
    spec_frame:ReleaseChildren()
    local status = Bistooltip_source_to_url[BistooltipAddon.db.char.data_source]
    if class == "Death knight" and spec == "Blood dps" and phase ~= "T10" and phase ~= "T10.5" then
        status = BistooltipL("Blood DPS recommendations are available for T10 and T10.5 only.")
    end
    main_frame:SetStatusText(status)
    drawTableHeader(spec_frame)
    if not spec or not phase then
        return
    end
    local slots = Bistooltip_bislists[class][spec][phase] or {}
    for i, slot in ipairs(slots) do
        drawItemSlot(slot)
    end
end

local function buildClassDict()
    if not Bistooltip_classes or type(Bistooltip_classes) ~= "table" then
        return
    end

    class_options = {}
    class_options_to_class = {}
    for ci, class in ipairs(Bistooltip_classes) do
        local option_name = BistooltipL(class.name)
        table.insert(class_options, option_name)
        class_options_to_class[option_name] = {
            name = class.name,
            i = ci
        }
    end
end

local function buildSpecsDict(class_i)
    if not Bistooltip_classes or type(Bistooltip_classes) ~= "table" then
        return
    end

    spec_options = {}
    spec_options_to_spec = {}
    local class = Bistooltip_classes[class_i]
    for si, spec in ipairs(class.specs) do
        local option_name = "|T" .. Bistooltip_spec_icons[class.name][spec] .. ":14|t " .. BistooltipL(spec)
        table.insert(spec_options, option_name)
        spec_options_to_spec[option_name] = spec
    end
end

local function loadData()
    class_index = BistooltipAddon.db.char.class_index
    spec_index = BistooltipAddon.db.char.spec_index
    phase_index = BistooltipAddon.db.char.phase_index
    if class_index then
        class = class_options_to_class[class_options[class_index]].name
        buildSpecsDict(class_index)
    end
    if spec_index then
        spec = spec_options_to_spec[spec_options[spec_index]]
    end
    if phase_index then
        phase = Bistooltip_phases[phase_index]
    end
end

local function drawDropdowns()
    local dropDownGroup = AceGUI:Create("SimpleGroup")

    dropDownGroup:SetLayout("Table")
    dropDownGroup:SetUserData("table", {
        columns = {110, 180, 70},
        space = 1,
        align = "BOTTOMRIGHT"
    })
    main_frame:AddChild(dropDownGroup)

    classDropdown = AceGUI:Create("Dropdown")
    specDropdown = AceGUI:Create("Dropdown")
    phaseDropDown = AceGUI:Create("Dropdown")
    specDropdown:SetDisabled(true)

    phaseDropDown:SetCallback("OnValueChanged", function(_, _, key)
        phase_index = key
        phase = Bistooltip_phases[key]
        drawSpecData()
    end)

    specDropdown:SetCallback("OnValueChanged", function(_, _, key)
        spec_index = key
        spec = spec_options_to_spec[spec_options[key]]
        drawSpecData()
    end)

    classDropdown:SetCallback("OnValueChanged", function(_, _, key)
        class_index = key
        class = class_options_to_class[class_options[key]].name

        specDropdown:SetDisabled(false)
        buildSpecsDict(key)
        specDropdown:SetList(spec_options)
        specDropdown:SetValue(1)
        spec_index = 1
        spec = spec_options_to_spec[spec_options[1]]
        drawSpecData()
    end)

    classDropdown:SetList(class_options)
    phaseDropDown:SetList(BistooltipLocalizedList(Bistooltip_phases))

    dropDownGroup:AddChild(classDropdown)
    dropDownGroup:AddChild(specDropdown)
    dropDownGroup:AddChild(phaseDropDown)

    local fillerFrame = AceGUI:Create("Label")
    fillerFrame:SetText(" ")
    main_frame:AddChild(fillerFrame)

    classDropdown:SetValue(class_index)
    if (class_index) then
        buildSpecsDict(class_index)
        specDropdown:SetList(spec_options)
        specDropdown:SetDisabled(false)
    end
    specDropdown:SetValue(spec_index)
    phaseDropDown:SetValue(phase_index)
end

local function createSpecFrame()
    local frame = AceGUI:Create("ScrollFrame")
    frame:SetLayout("Table")
    frame:SetUserData("table", {
        columns = {{
            weight = 40
        }, {
            width = 44
        }, {
            width = 44
        }, {
            width = 44
        }, {
            width = 44
        }, {
            width = 44
        }, {
            width = 44
        }, {
            width = 44
        }},
        space = 1,
        align = "middle"
    })
    frame:SetFullWidth(true)
    frame:SetHeight(370)
    frame:SetAutoAdjustHeight(false)
    main_frame:AddChild(frame)
    spec_frame = frame
end

function BistooltipAddon:reloadData()
    buildClassDict()
    class_index = BistooltipAddon.db.char.class_index
    spec_index = BistooltipAddon.db.char.spec_index
    phase_index = BistooltipAddon.db.char.phase_index

    class = class_options_to_class[class_options[class_index]].name
    buildSpecsDict(class_index)
    spec = spec_options_to_spec[spec_options[spec_index]]
    phase = Bistooltip_phases[phase_index]

    if main_frame then
        phaseDropDown:SetList(BistooltipLocalizedList(Bistooltip_phases))
        classDropdown:SetList(class_options)
        specDropdown:SetList(spec_options)

        classDropdown:SetValue(class_index)
        specDropdown:SetValue(spec_index)
        phaseDropDown:SetValue(phase_index)

        drawSpecData()
    end
end

function BistooltipAddon:OpenDiscordLink()
    BistooltipAddon:closeMainFrame()
    StaticPopup_Show("DISCORD_LINK_DIALOG")
    StaticPopupDialogs["DISCORD_LINK_DIALOG"].preferredIndex = 4
end

StaticPopupDialogs["DISCORD_LINK_DIALOG"] = {
    text = BistooltipL("Join our Discord"),
    button1 = BistooltipL("Copy Link"),
    button2 = BistooltipL("Close"),
    OnShow = function(self)
        self.editBox:SetText("https://discord.gg/Xk8BKqSapd")
        self.editBox:SetFocus()
        self.editBox:HighlightText()
    end,
    timeout = 0,
    whileDead = true,
    hideOnEscape = true,
    preferredIndex = 4,
    hasEditBox = true,
    EditBoxOnEscapePressed = function(self)
        self:GetParent():Hide()
    end,
    EditBoxOnEnterPressed = function(self)
        self:GetParent().button1:Click()
    end,
    OnHide = function(self)
        self.data = nil
    end,
    EditBoxOnTextChanged = function(self, userInput)
        if userInput then
            self:SetText(self.data)
            self:HighlightText()
        end
    end,
    OnAccept = function(self)
        self.editBox:SetFocus()
        self.editBox:HighlightText()
        self.editBox:CopyText()
        self:Hide()
    end,
    OnCancel = function(self)
        self:Hide()
    end
}

function BistooltipAddon:createMainFrame()
    if main_frame then
        BistooltipAddon:closeMainFrame()
        return
    end

    main_frame = AceGUI:Create("Frame")
    main_frame:SetWidth(450)
    main_frame:SetHeight(550) -- Adjust the height here as needed
    main_frame.frame:SetMinResize(450, 300)
    main_frame.frame:SetMaxResize(800, 600)

    main_frame:SetCallback("OnRelease", function()
        clearPending()
        clearCheckMarks()
        spec_frame = nil
        main_frame = nil
    end)
    main_frame:SetCallback("OnClose", function(widget)
        AceGUI:Release(widget)
    end)
    main_frame:SetLayout("List")
    main_frame:SetTitle(BistooltipAddon.AddonNameAndVersion)

    drawDropdowns()
    createSpecFrame()
    drawSpecData()

    -- Create a container to hold the button and the note label
    local buttonContainer = AceGUI:Create("SimpleGroup")
    buttonContainer:SetFullWidth(true)
    buttonContainer:SetLayout("Flow")

    -- Create the reload button
    local reloadButton = AceGUI:Create("Button")
    reloadButton:SetText(BistooltipL("Reload Data"))
    reloadButton:SetWidth(120) -- Set a reasonable width for the button
    reloadButton:SetCallback("OnClick", function()
        BistooltipAddon:reloadData()
    end)

    -- Add the button to the container first
    buttonContainer:AddChild(reloadButton)

    -- Create the Discord button
    local discordButton = AceGUI:Create("Button")
    discordButton:SetText(BistooltipL("Join our Discord"))
    discordButton:SetWidth(140)
    discordButton:SetCallback("OnClick", function()
        BistooltipAddon:OpenDiscordLink()
    end)
    buttonContainer:AddChild(discordButton)

    -- Create the note label
    local noteLabel = AceGUI:Create("Label")
    noteLabel:SetText(BistooltipL("Hover over a ranked item for its enchants and gems. The icons on the left are for Top 1."))
    noteLabel:SetWidth(250) -- Adjust width to fit the note text

    -- Set font size and font type
    noteLabel:SetFont(GameFontNormal:GetFont(), 9)

    -- Create a spacer label to act as left margin
    local spacerLabel = AceGUI:Create("Label")
    spacerLabel:SetWidth(20) -- This sets the margin between button and label
    buttonContainer:AddChild(spacerLabel)

    -- Add the note label to the container
    buttonContainer:AddChild(noteLabel)

    -- Set the height of the noteLabel and align its text to the bottom
    noteLabel:SetHeight(reloadButton.frame:GetHeight())
    noteLabel:SetFullWidth(false)
    -- noteLabel:SetJustifyH("LEFT")

    -- Adjust the noteLabel's text frame to position it at the bottom
    noteLabel.label:SetPoint("BOTTOM")

    -- Add some space before the container to ensure it's at the bottom
    local spacer = AceGUI:Create("Label")
    spacer:SetFullWidth(true)
    spacer:SetText(" ")

    -- Add the spacer and button container to the main frame
    main_frame:AddChild(spacer)
    main_frame:AddChild(buttonContainer)
end

function BistooltipAddon:closeMainFrame()
    if main_frame then
        AceGUI:Release(main_frame)
        classDropdown = nil
        specDropdown = nil
        phaseDropDown = nil
        return
    end
end

function BistooltipAddon:initBislists()
    buildClassDict()
    loadData()
    LibStub("AceConsole-3.0"):RegisterChatCommand("bistooltip", function()
        BistooltipAddon:createMainFrame()
    end, persist)
end
