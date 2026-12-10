-- Run: 3dsmaxbatch.exe tests\StraightenTool.rotation.ms -listenerlog rotation-tests.log
-- Uses an isolated batch scene; checks Rotation, mesh integrity, all pivots, Undo/Redo and save/reload.
global StraightenRollout
(
    fn check condition message = if not condition do throw message
    fn closePoint a b = (distance a b) < 0.001
    fn closeTM a b = (closePoint a.row1 b.row1 and closePoint a.row2 b.row2 and closePoint a.row3 b.row3 and closePoint a.row4 b.row4)
    fn worldVert o i = (in coordsys world (polyop.getVert o i))
    fn makeTilted name =
    (
        local o = plane name:name width:100 length:50 widthsegs:1 lengthsegs:1
        convertToPoly o
        for i = 1 to (polyop.getNumVerts o) do
            polyop.setVert o.baseObject i ((polyop.getVert o.baseObject i) * rotateZMatrix 6.63483)
        o.pos = [120,-70,16]
        polyop.setVertSelection o #{1,2}
        o
    )
    if not (maxOps.isInNonInteractiveMode()) do throw "Run this regression only with 3dsmaxbatch.exe."
    fileIn ((getFilenamePath (getSourceFileName())) + @"..\StraightenTool.ms")
    local savedObj
    for mode = 1 to 3 do
    (
        local o = makeTilted ("RotationTest" + mode as string)
        if mode == 2 do o.rotation = eulerAngles 0 0 17
        if mode == 3 do
        (
            local parentNode = dummy pos:[50,30,0]
            o.parent = parentNode
            parentNode.rotation = eulerAngles 0 0 31
            o.scale = [1.4,0.7,1.0]
            o.objectOffsetPos = [4,-3,0]
        )
        select o
        setUserProp o "StraightenAngle" "12.0"
        local localVerts = for i = 1 to (polyop.getNumVerts o) collect polyop.getVert o.baseObject i
        local beforeTM = copy o.transform
        max modify mode
        subObjectLevel = 1
        StraightenRollout.rdoObject.Checked = (mode == 1)
        StraightenRollout.rdoVertex.Checked = (mode == 2)
        StraightenRollout.rdoBounds.Checked = (mode == 3)
        local pivotBefore = case mode of (1: o.pos; 2: (worldVert o 1); 3: o.center)
        in coordsys local StraightenRollout.btnGet.PerformClick()
        check StraightenRollout.btnApply.Enabled "Apply unavailable"
        local delta = StraightenRollout.deltaAngle
        in coordsys local StraightenRollout.btnApply.PerformClick()
        local afterTM = copy o.transform
        check (subObjectLevel == 0) "Tool did not return to object mode"
        local e = (worldVert o 2) - (worldVert o 1)
        check ((abs e.x < 0.001) or (abs e.y < 0.001)) "Edge is not world-axis aligned"
        check (abs (o.rotation as eulerAngles).z > 0.001) "Rotation was left at zero"
        for i = 1 to localVerts.count do check (closePoint localVerts[i] (polyop.getVert o.baseObject i)) "Local geometry was modified"
        local pivotAfter = case mode of (1: o.pos; 2: (worldVert o 1); 3: o.center)
        check (closePoint pivotBefore pivotAfter) "Chosen pivot moved"
        check (abs (((getUserProp o "StraightenAngle") as float) - (12.0 + delta)) < 0.001) "Saved angle mismatch"
        check (not StraightenRollout.btnApply.Enabled) "Apply should disable after use"
        check StraightenRollout.btnCopyDelta.Enabled "Copy unavailable after rotation"
        StraightenRollout.btnGet.PerformClick()
        check (abs StraightenRollout.deltaAngle < 0.001) "Remeasuring repeats the rotation"
        max undo
        check (closeTM o.transform beforeTM) "Undo did not restore transform"
        check (abs (((getUserProp o "StraightenAngle") as float) - 12.0) < 0.001) "Undo did not restore saved angle"
        max redo
        check (closeTM o.transform afterTM) "Redo did not restore rotation"
        format "PASS mode:% delta:% Rotation:%\n" mode delta (o.rotation as eulerAngles)
        if mode == 1 do
        (
            savedObj = o
            format "CONTROLLER: % / Z: % / DELTA: %\n" o.rotation.controller.value o.rotation.controller.z_rotation delta
            check (abs (o.rotation.controller.z_rotation - delta) < 0.001) "Rotation controller sign differs from displayed angle"
        )
    )
    local savedRotation = savedObj.rotation
    local testId = (dotNetClass "System.Guid").NewGuid()
    local savePath = (getDir #temp) + "\\StraightenRotation-" + testId.ToString() + ".max"
    check (saveMaxFile savePath quiet:true) "Could not save temporary scene"
    check (loadMaxFile savePath quiet:true) "Could not reload temporary scene"
    local reloaded = getNodeByName "RotationTest1"
    check (isValidNode reloaded) "Saved object missing"
    check (closeTM (reloaded.rotation as matrix3) (savedRotation as matrix3)) "Rotation did not persist on reload"
    format "PASS save/reload Rotation:%\n" (reloaded.rotation as eulerAngles)
    try (destroyDialog StraightenRollout) catch()
    format "STRAIGHTEN_ROTATION_PASS\n"
)