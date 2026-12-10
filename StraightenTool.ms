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

rollout StraightenRollout "Straighten Tool" width:380 height:552
(
    -- Native rollout controls avoid WinForms RegisterClass/CreateHandle failures
    -- in existing Max sessions and follow Max's theme and DPI scaling.
    label lblTitle "STRAIGHTEN" pos:[20,14] width:340 height:22
    label lblSubtitle "Căn thẳng cạnh trên mặt phẳng XY" pos:[20,40] width:340 height:20

    groupBox grpEdge "1. Chọn cạnh" pos:[12,72] width:356 height:114
    label lblHint "Editable Poly  >  Vertex  >  Chọn 2 đỉnh" pos:[24,94] width:332 height:20
    label lblObject "Chưa có cạnh được chọn" pos:[24,118] width:332 height:20
    button btnGet "Lấy 2 vertex đang chọn" pos:[24,144] width:332 height:30

    groupBox grpAngle "Góc xoay (World XY)" pos:[12,198] width:356 height:124
    label lblAngleTitle "Góc hiện tại" pos:[24,220] width:160 height:20
    label lblTargetTitle "Góc mục tiêu" pos:[200,220] width:156 height:20
    label lblAngle "--" pos:[24,244] width:160 height:20
    label lblTarget "--" pos:[200,244] width:156 height:20
    label lblDeltaTitle "Cần xoay:" pos:[24,286] width:68 height:20
    label lblDelta "--" pos:[96,286] width:160 height:20
    button btnCopyDelta "Copy" pos:[268,278] width:88 height:30 enabled:false tooltip:"Sao chép số góc, giữ dấu âm và bỏ ký hiệu độ."

    groupBox grpPivot "Tâm xoay" pos:[12,334] width:356 height:98
    radioButtons rdoPivot labels:#("Tâm đối tượng (Pivot)", "Vertex đầu tiên đã chọn", "Tâm Bounding Box") columns:1 default:1 pos:[24,356] width:332 height:66

    button btnApply "2. Xoay thẳng" pos:[20,444] width:340 height:34 enabled:false tooltip:"Xoay cả đối tượng và giữ góc trong Rotation, không Reset XForm."
    label lblSaved "Tổng đã xoay: --" pos:[20,490] width:236 height:20
    button btnRefreshSaved "Làm mới" pos:[268,484] width:92 height:26
    label lblStatus "Chọn một cạnh để bắt đầu." pos:[20,520] width:340 height:28

    local vertSelArr = #()
    local p1world, p2world
    local deltaAngle = 0.0
    local obj

    fn setStatus caption warning:false =
    (
        lblStatus.Text = caption
    )

    fn setReady ready =
    (
        btnCopyDelta.enabled = ready
        btnApply.enabled = ready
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
        )
        else
        (
            lblSaved.Text = "Tổng đã xoay: --"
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

        local pivotMode = rdoPivot.state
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
    )

    on btnGet pressed do onGet undefined undefined
    on btnCopyDelta pressed do onCopyDelta undefined undefined
    on btnApply pressed do onApply undefined undefined
    on btnRefreshSaved pressed do onRefreshSaved undefined undefined

    on StraightenRollout open do
    (
        setReady false
        refreshSavedLabel()
    )
)

createDialog StraightenRollout
