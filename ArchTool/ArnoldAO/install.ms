/* BenCGN Arnold AO: install only into the current user's scripts folder. */
(
    local sourceDir = getFilenamePath (getSourceFileName())
    local targetDir = (getDir #userScripts) + "\\BenCGN_Arnold_AO\\"
    try
    (
        makeDir targetDir all:true
        for name in #("bencgn_max_ao_output.py", "bencgn_max_ao_data.py", "bencgn_max_ao_core.py", "bencgn_max_ao.py", "start.py", "launch.ms", "HUONG_DAN.txt") do
        (
            local destination = targetDir + name
            if doesFileExist destination do deleteFile destination
            if not (copyFile (sourceDir + name) destination) do throw ("Cannot install " + name + " from " + sourceDir)
        )
        local macroPath = (getDir #userMacros) + "\\BenCGN-ArnoldAO.mcr"
        local stream = createFile macroPath
        format "macroScript BenCGN_Arnold_AO category:\"BenCGN\" toolTip:\"Arnold AO UV2 Baker\" buttonText:\"Arnold AO\"\n(\n    on execute do fileIn ((getDir #userScripts) + \"\\\\BenCGN_Arnold_AO\\\\launch.ms\")\n)\n" to:stream
        close stream
        fileIn macroPath
        fileIn (targetDir + "launch.ms")
    )
    catch
    (
        local detail = getCurrentException() as string
        format "BenCGN AO install failed: %\n" detail
        messageBox ("BenCGN AO installation failed:\n\n" + detail) title:"BenCGN Arnold AO 1.0.6"
    )
)
