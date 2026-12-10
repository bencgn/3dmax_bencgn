/* Shared launcher for both installation and the toolbar button. */
(
    global BenCGN_AO_UI_Opened = false
    local scriptPath = (getDir #userScripts) + "\\BenCGN_Arnold_AO\\start.py"
    try
    (
        if not (doesFileExist scriptPath) do throw ("Missing installed file: " + scriptPath)
        local result = python.ExecuteFile scriptPath
        if result != #success do throw (python.GetLastError())
        if not BenCGN_AO_UI_Opened do throw "Python finished but the AO window did not open."
    )
    catch
    (
        local detail = getCurrentException() as string
        local logPath = (getDir #temp) + "\\BenCGN_AO_Startup_Error.log"
        try
        (
            local logFile = createFile logPath
            format "%\n" detail to:logFile
            close logFile
        ) catch ()
        format "BenCGN AO startup failed: %\n" detail
        messageBox ("Cannot open BenCGN Arnold AO:\n\n" + detail + "\n\nError log: " + logPath) title:"BenCGN Arnold AO 1.0.6"
    )
)
