/*
    BenCGN Codex Bridge 1.3.0
    Run this file using Scripting > Run Script, or the BENCGNDEMO menu.
    Hide keeps the bridge running. Run this file again to show its window.
    Native MAXScript UI. No Python, PySide, installer, or network port in Max.
    External client: bridge.cmd / max_bridge_client.py in this folder.

    Local file protocol (v1):
      Discovery: %TEMP%\BenCGN_MaxBridge\latest.txt
      That UTF-8 file contains the absolute directory of this session.
      Opening a closed bridge creates a NEW session; old requests are never replayed.
      Showing an existing bridge preserves its session, queue, and pause state.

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

-- Do not destroy a live bridge just to bring its window back.
if (try (BenCGN_MaxBridge_UI.hwnd != 0) catch (false)) then
(
    BenCGN_MaxBridge_UI.visible = true
)
else
(

rollout BenCGN_MaxBridge_UI "BenCGN | Bridge"
(
    local sessionDir = ""
    local busy = false
    local finishedCount = 0
    local pingId = ""

    label statusLabel "Starting..." pos:[10,8] width:240 height:16
    checkButton enabledButton "Running" pos:[10,32] width:88 height:24 checked:true tooltip:"Pause or resume new commands. Close this window to disconnect."
    button pingButton "Ping" pos:[106,32] width:60 height:24 tooltip:"Check the connection to 3ds Max."
    button folderButton "Folder" pos:[174,32] width:76 height:24 tooltip:"Open this session's command and result files."
    label logLabel "Log" pos:[10,67] width:120 height:16
    button hideButton "Hide" pos:[140,63] width:50 height:20 tooltip:"Hide this window; the bridge keeps running. Open BENCGNDEMO > BenCGN_Codex_Bridge to show it again."
    button clearLogButton "Clear" pos:[200,63] width:50 height:20 tooltip:"Clear the displayed log. Saved request files are kept."
    dotNetControl logBox "System.Windows.Forms.TextBox" pos:[10,88] width:240 height:124
    timer pollTimer interval:300 active:false

    fn appendLog level value =
    (
        -- Display failures must not interrupt command execution or publication.
        try
        (
            local text = value as string
            if text.count > 1500 do text = (substring text 1 1500) + " ... [full text in Folder]"
            text = substituteString (substituteString text "\r\n" "\n") "\n" "\r\n"
            local stamp = (dotNetClass "System.DateTime").Now.ToString "HH:mm:ss"
            logBox.AppendText ("[" + stamp + "] " + level + " | " + text + "\r\n")
            if logBox.TextLength > 20000 do
            (
                local recent = logBox.Text as string
                logBox.Text = substring recent (recent.count - 19999) 20000
            )
            logBox.Select logBox.TextLength 0
            logBox.ScrollToCaret()
        )
        catch (format "BenCGN log display error: %\n" (getCurrentException()))
    )

    fn newID =
    (
        local value = (dotNetClass "System.Guid").NewGuid()
        value.ToString "N"
    )

    fn writeText path value =
    (
        local tempPath = path + "." + newID() + ".writing"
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
        appendLog "PING" "Connection check queued."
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
            statusLabel.text = "Working..."
            appendLog "RUN" ("Command " + ((finishedCount + 1) as string))
            BenCGN_MaxBridge_Log = stringStream ""
            try
            (
                local value = fileIn claimedPath quiet:true
                with printAllElements on (resultText = value as string)
            )
            catch
            (
                outcome = "ERROR"
                resultText = getCurrentException() as string
            )
            -- Publish the completion marker LAST, after payload and log.
            writeText (response + ".result.txt") resultText
            local logText = BenCGN_MaxBridge_Log as string
            writeText (response + ".log.txt") logText
            writeText (response + ".state") outcome
            finishedCount += 1
            if logText != "" do appendLog "LOG" logText
            appendLog outcome resultText
            if requestId == pingId and outcome == "OK" then
                statusLabel.text = "READY | PONG"
            else
                statusLabel.text = outcome + " | " + (finishedCount as string) + " commands"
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
        local info = "protocol=BenCGN_MaxBridge_v1\n"
        info += "bridge_version=1.3.0\n"
        info += "pid=" + (process.Id as string) + "\n"
        info += "max_version=" + ((maxVersion())[1] as string) + "\n"
        info += "session=" + sessionDir + "\n"
        writeText (sessionDir + "bridge_info.txt") info
        heartbeat "STARTING"
        writeText (bridgeRoot + "latest.txt") sessionDir
        appendLog "READY" "Bridge connected."
        queuePing()
        pollTimer.active = true
        format "BenCGN Max Bridge session: %\n" sessionDir
    )

    on BenCGN_MaxBridge_UI open do
    (
        try
        (
            logBox.Multiline = true
            logBox.ReadOnly = true
            logBox.WordWrap = true
            logBox.ScrollBars = (dotNetClass "System.Windows.Forms.ScrollBars").Vertical
            logBox.BackColor = (dotNetClass "System.Drawing.Color").FromArgb 36 36 36
            logBox.ForeColor = (dotNetClass "System.Drawing.Color").FromArgb 224 224 224
            startSession()
        )
        catch
        (
            pollTimer.active = false
            enabledButton.checked = false
            enabledButton.enabled = false
            pingButton.enabled = false
            statusLabel.text = "STARTUP ERROR"
            appendLog "ERROR" (getCurrentException() as string)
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
                pollTimer.active = false
                busy = false
                enabledButton.checked = false
                enabledButton.text = "Resume"
                statusLabel.text = "PAUSED | bridge error"
                appendLog "ERROR" detail
                try
                (
                    writeText (sessionDir + "bridge_error.txt") detail
                    heartbeat "ERROR"
                ) catch ()
                format "BenCGN Max Bridge error: %\n" detail
                -- Keep transport errors nonmodal; inspect bridge_error.txt.
            )
        )
    )

    on enabledButton changed state do
    (
        enabledButton.text = if state then "Running" else "Resume"
        statusLabel.text = if state then "READY" else "PAUSED"
        appendLog (if state then "READY" else "PAUSED") (if state then "Receiving commands." else "New commands paused.")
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
            catch
            (
                local detail = getCurrentException() as string
                appendLog "ERROR" detail
                messageBox detail title:"BenCGN Max Bridge"
            )
        )
    )

    on folderButton pressed do
    (
        if sessionDir != "" do shellLaunch sessionDir ""
    )

    on clearLogButton pressed do logBox.Clear()

    on hideButton pressed do BenCGN_MaxBridge_UI.visible = false

    on BenCGN_MaxBridge_UI close do
    (
        pollTimer.active = false
        enabledButton.checked = false
        try (heartbeat "CLOSED") catch ()
    )
)

try
(
    createDialog BenCGN_MaxBridge_UI width:260 height:222 style:#(#style_titlebar, #style_sysmenu, #style_toolwindow)
)
catch (messageBox (getCurrentException() as string) title:"BenCGN Max Bridge")
)
