/*
    BenCGN 3ds Max Bridge 0.1.2
    Run this file using Scripting > Run Script. Keep its window open.
    Native MAXScript UI. No Python, PySide, installer, or network port.

    Local file protocol (v1):
      Discovery: %TEMP%\BenCGN_MaxBridge\latest.txt
      That UTF-8 file contains the absolute directory of this session.
      Each launch creates a NEW session; old requests are never replayed.

      Submit: write inbox\<unique_id>.tmp in UTF-8 (BOM recommended),
              close it, then rename it to inbox\<unique_id>.ms.
      Request: ordinary MAXScript; its last expression is the return value.
      Optional log: format "message\n" to:BenCGN_MaxBridge_Log
      Result: outbox\<unique_id>.state = RUNNING, OK, or ERROR.
              Read .result.txt and .log.txt only after OK or ERROR.
              ERROR returns the MAXScript exception in .result.txt.

      One request runs at a time on the Max UI thread. A claimed request is
      moved into executed BEFORE running, so it cannot execute twice.
      A long render can delay ticks/heartbeat; timeout is not cancellation.
      Do not resend a timed-out command. Inspect its state first.
      Pause stops NEW requests only. Closing the window stops this session.
      Commands execute with the same access as the Max user.

    Running the bridge itself only creates communication files and runs a
    PONG self-check. It does not change objects, materials, or the scene.
*/

global BenCGN_MaxBridge_UI
global BenCGN_MaxBridge_Log

try (destroyDialog BenCGN_MaxBridge_UI) catch ()

rollout BenCGN_MaxBridge_UI "BenCGN | Max Bridge 0.1.2"
(
    local sessionDir = ""
    local busy = false
    local finishedCount = 0
    local pingId = ""

    label statusLabel "STARTING..." pos:[10,10] width:360 height:20
    editText folderField "" pos:[8,34] width:364 height:22 readOnly:true
    checkButton enabledButton "Running" pos:[10,65] width:112 height:27 checked:true
    button pingButton "Ping" pos:[132,65] width:112 height:27
    button folderButton "Open Folder" pos:[254,65] width:112 height:27
    label hintLabel "Keep this window open. Local commands only." pos:[10,103] width:360 height:18
    timer pollTimer interval:300 active:false

    fn newID =
    (
        local value = (dotNetClass "System.Guid").NewGuid()
        value.ToString "N"
    )

    fn writeText path value =
    (
        local tempPath = path + ".writing"
        local stream = undefined
        try
        (
            stream = createFile tempPath encoding:#utf8
            if stream == undefined do throw ("Cannot write: " + tempPath)
            format "%" value to:stream
            close stream
            stream = undefined
            if doesFileExist path do
            (
                if not (deleteFile path) do throw ("Cannot replace: " + path)
            )
            if not (renameFile tempPath path) do throw ("Cannot publish: " + path)
        )
        catch
        (
            if stream != undefined do try (close stream) catch ()
            throw()
        )
        true
    )

    fn heartbeat state =
    (
        if sessionDir != "" do
            writeText (sessionDir + "status.txt") (state + "\n" + (localTime as string) + "\n")
    )

    fn queuePing =
    (
        pingId = "ping_" + newID()
        local draft = sessionDir + "inbox\\" + pingId + ".tmp"
        local ready = sessionDir + "inbox\\" + pingId + ".ms"
        writeText draft "(\"PONG | Max version: \" + ((maxVersion())[1] as string))\n"
        if not (renameFile draft ready) do throw "Cannot queue bridge self-check."
        statusLabel.text = "PING queued..."
    )

    fn processOne =
    (
        if busy or not enabledButton.checked do return false
        local pending = getFiles (sessionDir + "inbox\\*.ms")
        if pending.count == 0 do return false
        sort pending
        local requestPath = pending[1]
        local requestId = getFilenameFile requestPath
        local claimedPath = sessionDir + "executed\\" + requestId + ".ms"
        local response = sessionDir + "outbox\\" + requestId
        -- Claim first. Never retry a request after it may have run.
        if not (renameFile requestPath claimedPath) do throw ("Cannot claim request: " + requestId)
        busy = true
        local outcome = "OK"
        local resultText = ""
        try
        (
            writeText (response + ".state") "RUNNING"
            heartbeat "BUSY"
            statusLabel.text = "RUNNING | " + requestId
            BenCGN_MaxBridge_Log = stringStream ""
            try
            (
                local value = fileIn claimedPath quiet:true
                resultText = value as string
            )
            catch
            (
                outcome = "ERROR"
                resultText = getCurrentException() as string
            )
            -- Publish the completion marker LAST, after payload and log.
            writeText (response + ".result.txt") resultText
            writeText (response + ".log.txt") (BenCGN_MaxBridge_Log as string)
            writeText (response + ".state") outcome
            finishedCount += 1
            if requestId == pingId and outcome == "OK" then
                statusLabel.text = "READY | PONG"
            else
                statusLabel.text = outcome + " | " + (finishedCount as string) + " requests finished"
            heartbeat (if enabledButton.checked then "READY" else "PAUSED")
        )
        catch
        (
            busy = false
            try (close BenCGN_MaxBridge_Log) catch ()
            BenCGN_MaxBridge_Log = undefined
            throw()
        )
        try (close BenCGN_MaxBridge_Log) catch ()
        BenCGN_MaxBridge_Log = undefined
        busy = false
        true
    )

    fn startSession =
    (
        local bridgeRoot = (dotNetClass "System.IO.Path").GetTempPath() + "BenCGN_MaxBridge\\"
        local process = (dotNetClass "System.Diagnostics.Process").GetCurrentProcess()
        sessionDir = bridgeRoot + (process.Id as string) + "_" + newID() + "\\"
        for name in #("inbox", "outbox", "executed") do
        (
            if not (makeDir (sessionDir + name) all:true) do throw "Cannot create bridge directory."
        )
        folderField.text = sessionDir
        local info = "protocol=BenCGN_MaxBridge_v1\n"
        info += "pid=" + (process.Id as string) + "\n"
        info += "max_version=" + ((maxVersion())[1] as string) + "\n"
        info += "session=" + sessionDir + "\n"
        writeText (sessionDir + "bridge_info.txt") info
        heartbeat "STARTING"
        writeText (bridgeRoot + "latest.txt") sessionDir
        queuePing()
        pollTimer.active = true
        format "BenCGN Max Bridge session: %\n" sessionDir
    )

    on BenCGN_MaxBridge_UI open do
    (
        try (startSession())
        catch
        (
            pollTimer.active = false
            enabledButton.checked = false
            enabledButton.enabled = false
            pingButton.enabled = false
            statusLabel.text = "STARTUP ERROR"
            messageBox (getCurrentException() as string) title:"BenCGN Max Bridge"
        )
    )

    on pollTimer tick do
    (
        if not busy do
        (
            try
            (
                processOne()
                if (mod pollTimer.ticks 4) == 0 do
                    heartbeat (if enabledButton.checked then "READY" else "PAUSED")
            )
            catch
            (
                local detail = getCurrentException() as string
                busy = false
                enabledButton.checked = false
                enabledButton.text = "Resume"
                statusLabel.text = "PAUSED | bridge error"
                try
                (
                    writeText (sessionDir + "bridge_error.txt") detail
                    heartbeat "ERROR"
                ) catch ()
                format "BenCGN Max Bridge error: %\n" detail
                messageBox detail title:"BenCGN Max Bridge"
                pollTimer.active = false
            )
        )
    )

    on enabledButton changed state do
    (
        enabledButton.text = if state then "Running" else "Resume"
        statusLabel.text = if state then "READY" else "PAUSED"
        pollTimer.active = true
        try (heartbeat (if state then "READY" else "PAUSED")) catch ()
    )

    on pingButton pressed do
    (
        if not busy do
        (
            enabledButton.checked = true
            enabledButton.text = "Running"
            try (queuePing(); pollTimer.active = true)
            catch (messageBox (getCurrentException() as string) title:"BenCGN Max Bridge")
        )
    )

    on folderButton pressed do
    (
        if sessionDir != "" do shellLaunch sessionDir ""
    )

    on BenCGN_MaxBridge_UI close do
    (
        pollTimer.active = false
        enabledButton.checked = false
        try (heartbeat "CLOSED") catch ()
    )
)

try
(
    createDialog BenCGN_MaxBridge_UI width:380 height:132 style:#(#style_titlebar, #style_sysmenu, #style_toolwindow)
)
catch (messageBox (getCurrentException() as string) title:"BenCGN Max Bridge")
