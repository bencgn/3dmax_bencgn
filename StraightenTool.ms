-- =====================================================================
--   STRAIGHTEN TOOL - Align Object and Keep Rotation
-- =====================================================================
--   Dùng cho object đã Reset Xform (Rotation node = 0,0,0) nhưng
--   geometry (vertex) vẫn còn bị nghiêng 1 góc bất kỳ trong không gian
--   (như trường hợp Object006 trong ảnh chụp 3ds Max).
--
--   Xoay Transform của object quanh trục Z thế giới để cạnh thẳng X/Y.
--   Góc xoay được giữ trong Rotation; không sửa vertex hay Reset XForm.
--   Với object đã có Rotation, góc mới được cộng vào hướng hiện tại.
--
--   CÁCH DÙNG:
--   1. Chọn object Editable Poly
--   2. Vào Vertex sub-object mode
--   3. Chọn ĐÚNG 2 vertex nằm trên 1 cạnh mà bạn biết chắc phải thẳng
--      ngang hoặc thẳng dọc (ví dụ 1 đoạn tường dài)
--   4. Bấm "1. Lấy 2 vertex đang chọn" (Copy để sao chép góc)
--   5. Chọn Pivot (tâm xoay) mong muốn
--   6. Bấm "2. Xoay thẳng"
-- =====================================================================

try(destroyDialog StraightenRollout) catch()

rollout StraightenRollout "Straighten Tool" width:380 height:584
(
    -- Use one host so WinForms owns control state, tab order and radio grouping.
    dotNetControl ui "System.Windows.Forms.UserControl" pos:[0,0] width:380 height:584
    local lblTitle, lblSubtitle, lblHint, lblObject, btnGet
    local lblAngleTitle, lblTargetTitle, lblAngle, lblTarget
    local lblDeltaTitle, lblDelta, btnCopyDelta, divider, lblPivot
    local rdoObject, rdoVertex, rdoBounds, btnApply
    local lblSaved, btnRefreshSaved, lblStatus

    local vertSelArr = #()
    local p1world, p2world
    local deltaAngle = 0.0
    local obj
    local tips
    local uiBackground = (dotNetClass "System.Drawing.Color").FromArgb 27 30 35
    local uiSurface = (dotNetClass "System.Drawing.Color").FromArgb 43 48 56
    local uiText = (dotNetClass "System.Drawing.Color").FromArgb 236 240 245
    local uiMuted = (dotNetClass "System.Drawing.Color").FromArgb 161 172 186
    local uiAccent = (dotNetClass "System.Drawing.Color").FromArgb 92 222 195
    local uiWarning = (dotNetClass "System.Drawing.Color").FromArgb 255 191 120

    fn makeControl kind x y w h =
    (
        local control = dotNetObject ("System.Windows.Forms." + kind)
        control.SetBounds x y w h
        ui.Controls.Add control
        control
    )

    fn styleLabel control caption fontSize ink bold:false =
    (
        control.Text = caption
        control.BackColor = uiBackground
        control.ForeColor = ink
        local fontStyle = if bold then (dotNetClass "System.Drawing.FontStyle").Bold else (dotNetClass "System.Drawing.FontStyle").Regular
        control.Font = dotNetObject "System.Drawing.Font" "Segoe UI" fontSize fontStyle
        control.AutoEllipsis = true
        control.UseMnemonic = false
    )

    fn styleButton control caption tabOrder =
    (
        control.Text = caption
        control.Font = dotNetObject "System.Drawing.Font" "Segoe UI" 10.0
        control.FlatStyle = (dotNetClass "System.Windows.Forms.FlatStyle").Flat
        control.FlatAppearance.BorderSize = 0
        control.FlatAppearance.MouseOverBackColor = (dotNetClass "System.Drawing.Color").FromArgb 59 70 78
        control.FlatAppearance.MouseDownBackColor = (dotNetClass "System.Drawing.Color").FromArgb 67 83 90
        control.BackColor = uiSurface
        control.ForeColor = uiText
        control.UseVisualStyleBackColor = false
        control.Cursor = (dotNetClass "System.Windows.Forms.Cursors").Hand
        control.TabIndex = tabOrder
    )

    fn setStatus caption warning:false =
    (
        lblStatus.Text = caption
        lblStatus.ForeColor = if warning then uiWarning else uiMuted
        tips.SetToolTip lblStatus caption
    )

    fn setReady ready =
    (
        btnCopyDelta.enabled = ready
        btnApply.enabled = ready
        btnApply.BackColor = if ready then uiAccent else uiSurface
        btnApply.ForeColor = if ready then uiBackground else uiMuted
    )

    -- Đọc góc đã lưu từ trước trên Object (nếu có), lưu trong User-Defined Properties
    -- Đây là lịch sử góc đã áp dụng, độc lập với Rotation hiện tại của object.
    fn getSavedAngle o = (
        local s = getUserProp o "StraightenAngle"
        if s == undefined then 0.0 else (
            try (s as float) catch (0.0)
        )
    )

    fn setSavedAngle o val = (
        setUserProp o "StraightenAngle" (val as string)
    )

    fn refreshSavedLabel = (
        -- Refreshing the summary must not change the object prepared for Apply.
        local savedObj = if selection.count == 1 then selection[1] else obj
        if isValidNode savedObj then
        (
            local total = getSavedAngle savedObj
            lblSaved.Text = "Tổng đã xoay: " + (total as string) + "°"
            tips.SetToolTip lblSaved ("Đối tượng: " + savedObj.name + "\nGóc được lưu cùng đối tượng trong file Max.")
        )
        else
        (
            lblSaved.Text = "Tổng đã xoay: --"
            tips.SetToolTip lblSaved "Chọn một đối tượng để xem góc đã lưu."
        )
    )

    fn onRefreshSaved sender args =
    (
        refreshSavedLabel()
    )

    fn getWorldPivot mode = (
        in coordsys world case mode of
        (
            1: obj.pos
            2: (polyop.getVert obj vertSelArr[1])
            3: obj.center
            default: obj.pos
        )
    )

    fn onCopyDelta sender args =
    (
        if (setClipboardText (deltaAngle as string)) == true then
        (
            btnCopyDelta.text = "Đã copy"
            setStatus ("Đã sao chép " + (deltaAngle as string) + " vào Clipboard.")
        )
        else
            setStatus "Clipboard đang bận. Bấm Copy để thử lại." warning:true
    )

    fn onGet sender args =
    (
        setReady false
        btnCopyDelta.text = "Copy"
        lblAngle.Text = "--"
        lblTarget.Text = "--"
        lblDelta.Text = "--"
        lblObject.Text = "Chưa có cạnh được chọn"
        obj = undefined
        if selection.count != 1 then
        (
            setStatus "Hãy chọn một đối tượng Editable Poly." warning:true
            return()
        )
        obj = selection[1]

        local vertSel = try (polyop.getVertSelection obj) catch (undefined)
        if vertSel == undefined then
        (
            setStatus "Cần đối tượng Editable Poly để đọc vertex." warning:true
            return()
        )
        vertSelArr = vertSel as array

        if vertSelArr.count != 2 then
        (
            setStatus ("Chọn đúng 2 vertex. Hiện có " + (vertSelArr.count as string) + ".") warning:true
            return()
        )

        -- Read the visible edge in world space, including the existing Rotation.
        in coordsys world
        (
            p1world = polyop.getVert obj vertSelArr[1]
            p2world = polyop.getVert obj vertSelArr[2]
        )

        local dir = p2world - p1world
        if (abs dir.x < 0.000001 and abs dir.y < 0.000001) then
        (
            setStatus "Cạnh không có hướng trên mặt phẳng XY." warning:true
            return()
        )
        local currentAngle = atan2 dir.y dir.x
        local ratio = currentAngle / 90.0
        local nearest90 = 0.0
        if ratio >= 0 then
            nearest90 = (floor (ratio + 0.5)) * 90.0
        else
            nearest90 = (ceil (ratio - 0.5)) * 90.0
        deltaAngle = nearest90 - currentAngle

        lblAngle.Text = (currentAngle as string) + "°"
        lblTarget.Text = (nearest90 as string) + "°"
        lblDelta.Text = (deltaAngle as string) + "°"
        lblObject.Text = obj.name + "  /  2 vertex"
        tips.SetToolTip lblObject obj.name

        refreshSavedLabel()

        setReady true
        setStatus "Sẵn sàng. Chọn tâm xoay rồi bấm Xoay thẳng."
    )

    fn onApply sender args =
    (
        if not (isValidNode obj) then
        (
            setReady false
            setStatus "Đối tượng không còn tồn tại. Hãy chọn lại." warning:true
            return()
        )

        local pivotMode = if rdoVertex.Checked then 2 else if rdoBounds.Checked then 3 else 1
        local pivotWorld = getWorldPivot pivotMode
        local rotMat = (transMatrix (-pivotWorld)) * (rotateZMatrix deltaAngle) * (transMatrix pivotWorld)
        local newTotal = (getSavedAngle obj) + deltaAngle

        undo "Straighten Object" on
        (
            -- Write the node transform so the Rotation controller keeps the angle.
            in coordsys world (obj.transform = obj.transform * rotMat)
            setSavedAngle obj newTotal
        )

        -- Show object-level transforms instead of the vertex transform readout.
        if selection.count == 1 and selection[1] == obj and subObjectLevel != undefined do
            subObjectLevel = 0
        completeRedraw()

        refreshSavedLabel()

        setReady false
        btnCopyDelta.enabled = true
        setStatus ("Đã xoay " + (deltaAngle as string) + "°. Góc được giữ trong Rotation.")
        lblStatus.ForeColor = uiAccent
    )

    on StraightenRollout open do
    (
        ui.SuspendLayout()
        ui.BackColor = uiBackground
        ui.AutoScaleMode = (dotNetClass "System.Windows.Forms.AutoScaleMode").Dpi
        lblTitle = makeControl "Label" 20 16 340 32
        lblSubtitle = makeControl "Label" 20 50 340 22
        lblHint = makeControl "Label" 20 84 340 20
        lblObject = makeControl "Label" 20 104 340 20
        btnGet = makeControl "Button" 20 136 340 38
        lblAngleTitle = makeControl "Label" 20 194 160 20
        lblTargetTitle = makeControl "Label" 200 194 160 20
        lblAngle = makeControl "Label" 20 216 160 28
        lblTarget = makeControl "Label" 200 216 160 28
        lblDeltaTitle = makeControl "Label" 20 258 220 20
        lblDelta = makeControl "Label" 16 280 244 48
        btnCopyDelta = makeControl "Button" 268 286 92 34
        divider = makeControl "Label" 20 342 340 1
        lblPivot = makeControl "Label" 20 356 340 20
        rdoObject = makeControl "RadioButton" 20 380 340 24
        rdoVertex = makeControl "RadioButton" 20 404 340 24
        rdoBounds = makeControl "RadioButton" 20 428 340 24
        btnApply = makeControl "Button" 20 468 340 42
        lblSaved = makeControl "Label" 20 526 236 24
        btnRefreshSaved = makeControl "Button" 268 522 92 30
        lblStatus = makeControl "Label" 20 558 340 20
        tips = dotNetObject "System.Windows.Forms.ToolTip"
        tips.AutoPopDelay = 8000
        styleLabel lblTitle "Straighten" 20.0 uiText bold:true
        styleLabel lblSubtitle "Căn thẳng cạnh trên mặt phẳng XY" 10.0 uiMuted
        styleLabel lblHint "Editable Poly  >  Vertex  >  Chọn 2 đỉnh" 9.0 uiText
        styleLabel lblObject "Chưa có cạnh được chọn" 9.0 uiMuted
        styleLabel lblAngleTitle "GÓC HIỆN TẠI" 8.0 uiMuted bold:true
        styleLabel lblTargetTitle "GÓC MỤC TIÊU" 8.0 uiMuted bold:true
        styleLabel lblAngle "--" 14.0 uiText
        styleLabel lblTarget "--" 14.0 uiText
        styleLabel lblDeltaTitle "CẦN XOAY" 8.0 uiAccent bold:true
        styleLabel lblDelta "--" 27.0 uiAccent bold:true
        divider.BackColor = uiSurface
        styleLabel lblPivot "TÂM XOAY" 8.0 uiMuted bold:true
        styleLabel lblSaved "Tổng đã xoay: --" 9.0 uiText
        styleLabel lblStatus "Chọn một cạnh để bắt đầu." 8.0 uiMuted

        styleButton btnGet "1.  Lấy 2 vertex đang chọn" 0
        styleButton btnCopyDelta "Copy" 1
        styleButton btnApply "2.  Xoay thẳng" 5
        styleButton btnRefreshSaved "Làm mới" 6
        btnApply.FlatAppearance.MouseOverBackColor = (dotNetClass "System.Drawing.Color").FromArgb 126 234 211
        btnApply.FlatAppearance.MouseDownBackColor = (dotNetClass "System.Drawing.Color").FromArgb 66 194 169

        local pivotControls = #(rdoObject, rdoVertex, rdoBounds)
        local pivotCaptions = #("Tâm đối tượng (Pivot)", "Vertex đầu tiên đã chọn", "Tâm Bounding Box")
        for i = 1 to pivotControls.count do
        (
            local control = pivotControls[i]
            control.Text = pivotCaptions[i]
            control.Font = dotNetObject "System.Drawing.Font" "Segoe UI" 10.0
            control.BackColor = uiBackground
            control.ForeColor = uiText
            control.UseVisualStyleBackColor = false
            control.TabIndex = i + 1
        )
        rdoObject.Checked = true
        tips.SetToolTip rdoObject "Giữ nguyên vị trí pivot của đối tượng."
        tips.SetToolTip rdoBounds "Xoay đối tượng quanh tâm hộp bao trong hệ tọa độ World."
        tips.SetToolTip btnCopyDelta "Sao chép riêng số góc, giữ dấu âm và bỏ ký hiệu độ."
        tips.SetToolTip btnApply "Xoay cả đối tượng để căn thẳng cạnh. Giữ góc trong Rotation, không Reset XForm."
        dotNet.addEventHandler btnGet "Click" onGet
        dotNet.addEventHandler btnCopyDelta "Click" onCopyDelta
        dotNet.addEventHandler btnApply "Click" onApply
        dotNet.addEventHandler btnRefreshSaved "Click" onRefreshSaved
        setReady false
        refreshSavedLabel()
        ui.ResumeLayout false
    )

    on StraightenRollout close do
    (
        if tips != undefined do tips.Dispose()
    )
)

createDialog StraightenRollout bgcolor:(color 27 30 35) fgcolor:(color 236 240 245)
