/*
    BenCGN RenamePro 1.2.0
    Run this single file with Scripting > Run Script in 3ds Max.
    HB_301_N = HB_ + floor 3 + item 01 + _N.
    HB_2301_N = HB_ + floor 23 + item 01 + _N.
    Shift floor: preview existing names, then apply in one Undo step.
    Floor by Z: selected HB at the same level share one floor name.
    Leave Room/xx empty for HB_2, HB_3; use xx for HB_2xx, HB_3xx.
    Height uses world-space geometry bounds, not the object's pivot.
*/

global BenCGN_RenamePro
global BenCGN_RenamePro_UI

struct BenCGN_RenameProRow (node, oldName, newName, issue = "", heightZ = undefined, sharedFloorName = false)

struct BenCGN_RenameProCore
(
    fn shiftedName sourceName prefix itemDigits offset =
    (
        if prefix == "" do throw "Enter a prefix, for example HB_."
        if itemDigits < 1 or itemDigits > 6 do throw "Item digits must be between 1 and 6."
        if offset == 0 do throw "Floor offset must not be zero."
        if sourceName.count <= prefix.count do return undefined
        if (substring sourceName 1 prefix.count) != prefix do return undefined

        local firstDigit = prefix.count + 1
        local cursor = firstDigit
        while cursor <= sourceName.count do
        (
            if (findString "0123456789" (substring sourceName cursor 1)) == undefined then exit
            cursor += 1
        )
        local numberLength = cursor - firstDigit
        if numberLength == 0 do return undefined
        local suffix = if cursor <= sourceName.count then substring sourceName cursor -1 else ""
        if suffix != "" and (substring suffix 1 1) != "_" do return undefined
        if numberLength <= itemDigits do return #("", "Missing floor digits")

        local floorLength = numberLength - itemDigits
        if floorLength > 9 do return #("", "Floor value too large")
        local floorText = substring sourceName firstDigit floorLength
        local floorNumber = floorText as integer
        local newFloor = floorNumber + offset
        if floorNumber < 1 do return #("", "Source floor must be >= 1")
        if newFloor < 1 do return #("", "New floor must be >= 1")
        local newFloorText = newFloor as string
        -- Preserve explicit zero padding, but allow 9 -> 10 and 10 -> 9.
        if floorLength > 1 and (substring floorText 1 1) == "0" do
            while newFloorText.count < floorLength do newFloorText = "0" + newFloorText
        local itemText = substring sourceName (firstDigit + floorLength) itemDigits
        #(prefix + newFloorText + itemText + suffix, "")
    ),

    fn markIssues rows =
    (
        local included = dotNetObject "System.Collections.Hashtable"
        local targets = dotNetObject "System.Collections.Hashtable"
        local outsideNames = dotNetObject "System.Collections.Hashtable"
        for i = 1 to rows.count do
        (
            local row = rows[i]
            if not (isValidNode row.node) then row.issue = "Object no longer exists"
            else
            (
                local handle = (getHandleByAnim row.node) as string
                included.set_Item handle true
                if row.node.name != row.oldName do row.issue = "Source name changed"
            )
            if row.newName != "" and not row.sharedFloorName do
            (
                local key = toLower row.newName
                if targets.ContainsKey key then
                (
                    local previous = rows[targets.Item[key] as integer]
                    if previous.issue == "" do previous.issue = "Duplicate target"
                    if row.issue == "" do row.issue = "Duplicate target"
                )
                else targets.Add key i
            )
        )
        for n in objects do
        (
            if not (included.ContainsKey ((getHandleByAnim n) as string)) do
                outsideNames.set_Item (toLower n.name) true
        )
        for row in rows where row.issue == "" and not row.sharedFloorName do
            if outsideNames.ContainsKey (toLower row.newName) do row.issue = "Name already exists"
        rows
    ),

    fn buildPlan nodes prefix itemDigits offset =
    (
        shiftedName "" prefix itemDigits offset -- Validate settings even with no nodes.
        local rows = #()
        local included = dotNetObject "System.Collections.Hashtable"
        for n in nodes where isValidNode n do
        (
            local handle = (getHandleByAnim n) as string
            if not (included.ContainsKey handle) do
            (
                included.Add handle true
                local changed = shiftedName n.name prefix itemDigits offset
                if changed != undefined do append rows (BenCGN_RenameProRow node:n oldName:n.name newName:changed[1] issue:changed[2])
            )
        )
        markIssues rows
    ),

    fn compareHeight a b =
    (
        if a[1] < b[1] then -1 else if a[1] > b[1] then 1
        else if a[2] < b[2] then -1 else if a[2] > b[2] then 1 else 0
    ),

    fn buildHeightPlan nodes prefix startFloor roomCode suffix tolerance =
    (
        if prefix == "" do throw "Enter a name prefix, for example HB_."
        if startFloor < 1 do throw "Start floor must be >= 1."
        if tolerance <= 0 do throw "Height tolerance must be positive."
        roomCode = trimLeft (trimRight (roomCode as string))
        if (toLower roomCode) == "xx" then roomCode = "xx"
        else if roomCode != "" then
        (
            if roomCode.count > 2 do throw "Room/xx: leave empty, use xx, or enter 00..99."
            for i = 1 to roomCode.count do
                if (findString "0123456789" (substring roomCode i 1)) == undefined do
                    throw "Room/xx: leave empty, use xx, or enter 00..99."
            if roomCode.count == 1 do roomCode = "0" + roomCode
        )
        local entries = #()
        local included = dotNetObject "System.Collections.Hashtable"
        for n in nodes where isValidNode n do
        (
            local handle = (getHandleByAnim n) as string
            if not (included.ContainsKey handle) do
            (
                included.Add handle true
                local bounds = nodeGetBoundingBox n (matrix3 1)
                local z = (bounds[1].z + bounds[2].z) / 2.0
                append entries #(z, (getHandleByAnim n) as integer64, n)
            )
        )
        qsort entries compareHeight
        local rows = #()
        local floorNumber = startFloor - 1
        local anchorZ = undefined
        for entry in entries do
        (
            if anchorZ == undefined or (entry[1] - anchorZ) > tolerance then
            (
                floorNumber += 1
                anchorZ = entry[1]
            )
            local n = entry[3]
            local row = BenCGN_RenameProRow node:n oldName:n.name newName:(prefix + (floorNumber as string) + roomCode + suffix) heightZ:entry[1] sharedFloorName:true
            append rows row
        )
        markIssues rows
    ),

    fn samePlan firstRows secondRows =
    (
        if firstRows.count != secondRows.count do return false
        local lookup = dotNetObject "System.Collections.Hashtable"
        for i = 1 to firstRows.count do
        (
            if not (isValidNode firstRows[i].node) do return false
            lookup.set_Item ((getHandleByAnim firstRows[i].node) as string) i
        )
        for row in secondRows do
        (
            local handle = (getHandleByAnim row.node) as string
            if not (lookup.ContainsKey handle) do return false
            local old = firstRows[lookup.Item[handle] as integer]
            if row.oldName != old.oldName or row.newName != old.newName or row.issue != old.issue do return false
        )
        true
    ),

    fn applyPlan rows =
    (
        markIssues rows
        for row in rows where row.issue != "" do throw (row.oldName + ": " + row.issue)
        local changed = for row in rows where row.oldName != row.newName collect row
        if changed.count == 0 do return 0
        local guid = (dotNetClass "System.Guid").NewGuid()
        local tempPrefix = "__RenamePro_" + (guid.ToString "N") + "_"
        try
        (
            -- Free all old names before assigning targets: 3 -> 4 -> 5 is valid.
            for i = 1 to rows.count do rows[i].node.name = uniqueName (tempPrefix + (i as string))
            for row in rows do
            (
                row.node.name = row.newName
                if row.node.name != row.newName do throw ("Could not rename " + row.oldName)
            )
        )
        catch
        (
            for row in rows where isValidNode row.node do try (row.node.name = row.oldName) catch ()
            throw()
        )
        changed.count
    )
)

BenCGN_RenamePro = BenCGN_RenameProCore()

try (destroyDialog BenCGN_RenamePro_UI) catch ()

rollout BenCGN_RenamePro_UI "BenCGN | RenamePro"
(
    local previewRows = #()
    local uiReady = false
    local heightMode = false

    dotNetControl modeTabs "System.Windows.Forms.TabControl" pos:[8,8] width:364 height:26
    editText prefixField "Prefix:" text:"HB_" pos:[4,43] width:182 height:20
    spinner itemDigitsField "Item digits:" pos:[202,46] width:168 fieldWidth:42 range:[1,6,2] type:#integer
    editText suffixField "Suffix:" text:"" pos:[192,43] width:180 height:20 visible:false tooltip:"Optional, for example _N or _S."
    spinner offsetField "Floor +/-:" pos:[8,77] width:178 fieldWidth:54 range:[-999,999,1] type:#integer
    radioButtons scopeField "" labels:#("Selected", "Scene") default:1 columns:2 pos:[198,69] width:174
    spinner startFloorField "Start floor:" pos:[8,77] width:178 fieldWidth:54 range:[1,9999,2] type:#integer visible:false
    editText roomField "Room/xx:" text:"" pos:[192,74] width:180 height:20 visible:false tooltip:"Empty: HB_2. xx: HB_2xx. All HB on the same level share one name."
    label hintLabel "Keep the item number and suffix." pos:[8,104] width:364 height:17
    button previewButton "Preview" pos:[8,127] width:176 height:27
    button applyButton "Apply shift" pos:[196,127] width:176 height:27 enabled:false
    dotNetControl previewList "System.Windows.Forms.ListView" pos:[8,164] width:364 height:138
    label summaryLabel "Select objects, then press Preview." pos:[8,310] width:364 height:30
    label exampleLabel "301 = 3 | 01     2301 = 23 | 01     Ctrl+Z: Undo" pos:[8,347] width:364 height:17

    fn sourceNodes = (if heightMode or scopeField.state == 1 then selection as array else objects as array)

    fn currentPlan =
    (
        if heightMode then
            BenCGN_RenamePro.buildHeightPlan (sourceNodes()) prefixField.text startFloorField.value roomField.text suffixField.text (units.decodeValue "1mm")
        else BenCGN_RenamePro.buildPlan (sourceNodes()) prefixField.text itemDigitsField.value offsetField.value
    )

    fn invalidatePreview =
    (
        previewRows = #()
        applyButton.enabled = heightMode
        previewList.Items.Clear()
        summaryLabel.text = if heightMode then "Select HB. Same floor = same name." else "Settings changed. Press Preview."
    )

    fn setMode index =
    (
        heightMode = index == 1
        itemDigitsField.visible = not heightMode
        offsetField.visible = not heightMode
        scopeField.visible = not heightMode
        startFloorField.visible = heightMode
        roomField.visible = heightMode
        suffixField.visible = heightMode
        applyButton.text = if heightMode then "Name floors" else "Apply shift"
        hintLabel.text = if heightMode then "Same level = same name. Bottom to top." else "Keep the item number and suffix."
        exampleLabel.text = if heightMode then "HB_2, HB_2, HB_3...  |  Optional xx  |  Ctrl+Z" else "301 = 3 | 01     2301 = 23 | 01     Ctrl+Z: Undo"
        invalidatePreview()
    )

    fn showPlan rows =
    (
        previewRows = rows
        local failures = 0
        previewList.BeginUpdate()
        previewList.Items.Clear()
        for row in rows do
        (
            local item = dotNetObject "System.Windows.Forms.ListViewItem" row.oldName
            item.SubItems.Add (if row.newName == "" then "--" else row.newName)
            item.SubItems.Add (if row.issue == "" then "Ready" else row.issue)
            item.ToolTipText = row.oldName + " -> " + row.newName + (if row.issue == "" then "" else ("\n" + row.issue))
            if row.issue != "" do
            (
                failures += 1
                item.ForeColor = (dotNetClass "System.Drawing.Color").FromArgb 255 164 112
            )
            previewList.Items.Add item
        )
        previewList.EndUpdate()
        applyButton.enabled = heightMode or (rows.count > 0 and failures == 0)
        local floorNames = dotNetObject "System.Collections.Hashtable"
        if heightMode do for row in rows do floorNames.set_Item row.newName true
        summaryLabel.text = if rows.count == 0 then "No objects to rename. Check the selection/prefix."
            else if heightMode then ((rows.count as string) + " HB | " + (floorNames.Count as string) + " floors | " + (failures as string) + " errors")
            else ((rows.count as string) + " objects | " + (failures as string) + " conflicts / invalid names.")
        failures
    )

    fn makePreview =
    (
        showPlan (currentPlan())
    )

    fn applyCurrent =
    (
        local current = currentPlan()
        if not heightMode and not (BenCGN_RenamePro.samePlan previewRows current) then
        (
            showPlan current
            if applyButton.enabled do summaryLabel.text = "Scene/selection changed. Review before Apply."
            return false
        )
        local failures = showPlan current
        if current.count == 0 or failures > 0 do return false
        local changedCount = 0
        local undoLabel = if heightMode then "RenamePro: Name by height" else "RenamePro: Shift floor"
        undo undoLabel on (changedCount = BenCGN_RenamePro.applyPlan current)
        for i = 0 to (previewList.Items.Count - 1) do previewList.Items.Item[i].SubItems.Item[2].Text = "Done"
        previewRows = #()
        applyButton.enabled = heightMode
        summaryLabel.text = if changedCount == 0 then "Names already match. No change."
            else ("Renamed " + (changedCount as string) + " objects. Ctrl+Z to undo.")
        true
    )

    on BenCGN_RenamePro_UI open do
    (
        previewList.View = (dotNetClass "System.Windows.Forms.View").Details
        previewList.FullRowSelect = true
        previewList.HideSelection = false
        previewList.MultiSelect = false
        previewList.ShowItemToolTips = true
        previewList.BackColor = (dotNetClass "System.Drawing.Color").FromArgb 36 36 36
        previewList.ForeColor = (dotNetClass "System.Drawing.Color").FromArgb 224 224 224
        previewList.Columns.Add "Old name" 120
        previewList.Columns.Add "New name" 124
        previewList.Columns.Add "Status" 96
        modeTabs.TabPages.Add "Shift floor"
        modeTabs.TabPages.Add "Floor by Z"
        uiReady = true
        setMode 0
    )

    on modeTabs SelectedIndexChanged sender args do if uiReady do setMode modeTabs.SelectedIndex
    on prefixField changed value do invalidatePreview()
    on suffixField changed value do invalidatePreview()
    on roomField changed value do invalidatePreview()
    on startFloorField changed value do invalidatePreview()
    on itemDigitsField changed value do invalidatePreview()
    on offsetField changed value do invalidatePreview()
    on scopeField changed value do invalidatePreview()

    on previewButton pressed do
    (
        try (makePreview())
        catch
        (
            invalidatePreview()
            summaryLabel.text = getCurrentException() as string
        )
    )

    on applyButton pressed do
    (
        try (applyCurrent())
        catch
        (
            applyButton.enabled = heightMode
            summaryLabel.text = getCurrentException() as string
        )
    )
)

createDialog BenCGN_RenamePro_UI width:380 height:372 style:#(#style_titlebar, #style_sysmenu, #style_toolwindow)
