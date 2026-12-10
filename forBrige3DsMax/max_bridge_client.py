"""Local, dependency-free client for the BenCGN 3ds Max file bridge.

Run the companion MAXScript in 3ds Max first. No network server or API key
is needed. A timeout never cancels or resubmits a command: inspect its ID.
"""

import argparse
import json
import math
import os
from pathlib import Path
import re
import sys
import tempfile
import time
import uuid


PROTOCOL = "BenCGN_MaxBridge_v1"
MAX_HEARTBEAT_AGE = 15.0
POLL_INTERVAL = 0.1
REQUEST_ID = re.compile(r"[A-Za-z0-9_-]{1,128}\Z")


class BridgeError(Exception):
    def __init__(self, message, **details):
        super().__init__(message)
        self.details = details


def read_text(path):
    # The v1 producer replaces status/state files by delete + rename. A
    # short missing-file gap is expected; it is not a disconnected session.
    for attempt in range(4):
        try:
            return Path(path).read_text(encoding="utf-8-sig")
        except FileNotFoundError:
            if attempt == 3:
                raise
            time.sleep(0.02)


def bridge_root():
    return Path(tempfile.gettempdir()) / "BenCGN_MaxBridge"


def discover_session(root=None):
    root = Path(root) if root is not None else bridge_root()
    try:
        value = read_text(root / "latest.txt").strip()
    except FileNotFoundError as exc:
        raise BridgeError(
            "Bridge not found. In 3ds Max choose Scripting > Run Script and open BenCGN_Codex_Bridge.ms."
        ) from exc
    if not value or not Path(value).is_absolute():
        raise BridgeError("Invalid bridge discovery file. Run BenCGN_Codex_Bridge.ms again.")
    return Path(value)


def validate_id(request_id):
    if not REQUEST_ID.fullmatch(request_id):
        raise BridgeError("Invalid request ID: use only letters, numbers, underscore and hyphen.")


def validate_timeout(timeout):
    if not math.isfinite(timeout) or timeout <= 0:
        raise BridgeError("--timeout must be a finite positive number of seconds.")


class BridgeClient:
    def __init__(self, session=None):
        self.session = Path(session if session is not None else discover_session()).resolve()

    def status(self):
        try:
            info = dict(
                line.split("=", 1) for line in read_text(self.session / "bridge_info.txt").splitlines()
                if "=" in line
            )
            if info.get("protocol") != PROTOCOL:
                raise BridgeError("Unsupported bridge protocol.", session=str(self.session))
            status_path = self.session / "status.txt"
            for attempt in range(4):
                try:
                    modified = status_path.stat().st_mtime
                    lines = read_text(status_path).splitlines()
                    break
                except FileNotFoundError:
                    if attempt == 3:
                        raise
                    time.sleep(0.02)
            state = lines[0].strip() if lines else "UNKNOWN"
            age = max(0.0, time.time() - modified)
            for folder in ("inbox", "outbox", "executed"):
                if not (self.session / folder).is_dir():
                    raise BridgeError("Incomplete bridge session.", session=str(self.session))
        except FileNotFoundError as exc:
            raise BridgeError(
                "Session files are missing. Run BenCGN_Codex_Bridge.ms again.", session=str(self.session)
            ) from exc
        return {
            "ok": True, "session": str(self.session), "state": state,
            "ready": state == "READY" and age <= MAX_HEARTBEAT_AGE,
            "stale": age > MAX_HEARTBEAT_AGE, "heartbeat_age_seconds": round(age, 2),
            "info": info,
        }

    def require_ready(self):
        status = self.status()
        if not status["ready"]:
            raise BridgeError(
                "Bridge is not ready (state={state}, stale={stale}). Resume it or wait for Max to finish. "
                "Do not resend an earlier timed-out command; use result REQUEST_ID.".format(**status),
                session=str(self.session), state=status["state"], stale=status["stale"],
            )

    def submit(self, source):
        if not isinstance(source, str) or not source.strip():
            raise BridgeError("MAXScript source must not be empty.")
        self.require_ready()
        request_id = "r_{}_{}".format(time.time_ns(), uuid.uuid4().hex)
        pending = self.session / "inbox" / (request_id + ".tmp")
        ready = pending.with_suffix(".ms")
        try:
            with pending.open("x", encoding="utf-8-sig", newline="\n") as stream:
                stream.write(source)
                if not source.endswith("\n"):
                    stream.write("\n")
                stream.flush()
                os.fsync(stream.fileno())
            pending.rename(ready)
        except OSError as exc:
            raise BridgeError(
                "Could not publish request: {}".format(exc),
                session=str(self.session), request_id=request_id,
            ) from exc
        return request_id

    def result(self, request_id):
        validate_id(request_id)
        prefix = self.session / "outbox" / request_id
        try:
            state = read_text(str(prefix) + ".state").strip()
        except FileNotFoundError:
            if (self.session / "executed" / (request_id + ".ms")).exists():
                state = "CLAIMED"
            elif (self.session / "inbox" / (request_id + ".ms")).exists():
                state = "QUEUED"
            else:
                state = "UNKNOWN"
        response = {
            "ok": state == "OK", "session": str(self.session),
            "request_id": request_id, "state": state,
        }
        if state in ("OK", "ERROR"):
            try:
                response["result"] = read_text(str(prefix) + ".result.txt")
                response["log"] = read_text(str(prefix) + ".log.txt")
            except FileNotFoundError as exc:
                raise BridgeError(
                    "Completion marker exists but result files are missing. Do not resend the command.",
                    session=str(self.session), request_id=request_id,
                ) from exc
        return response

    def wait(self, request_id, timeout=30.0):
        validate_timeout(timeout)
        deadline = time.monotonic() + timeout
        while True:
            response = self.result(request_id)
            if response["state"] in ("OK", "ERROR"):
                return response
            if time.monotonic() >= deadline:
                raise BridgeError(
                    "Timed out. The command may still run or have run. It was NOT cancelled. "
                    "Use --session PATH result REQUEST_ID to inspect it; do not resend.",
                    session=str(self.session), request_id=request_id,
                    state=response["state"], timeout_seconds=timeout,
                )
            time.sleep(min(POLL_INTERVAL, max(0, deadline - time.monotonic())))

    def execute(self, source, timeout=30.0):
        validate_timeout(timeout)
        request_id = self.submit(source)
        try:
            return self.wait(request_id, timeout)
        except KeyboardInterrupt as exc:
            raise BridgeError(
                "Stopped waiting. The command was NOT cancelled. Inspect this request ID; do not resend.",
                session=str(self.session), request_id=request_id, state="UNKNOWN",
            ) from exc


SCRIPTS = {
    "ping": '("PONG | Max version: " + ((maxVersion())[1] as string))',
    "scene": '''(
    local s = stringStream ""
    format "file=%\\nobjects=%\\nselected=%\\ntime=%\\nmax_version=%\\n" \
        (maxFilePath + maxFileName) objects.count selection.count currentTime (maxVersion())[1] to:s
    local result = s as string
    close s
    result
)''',
    "selection": '''(
    local s = stringStream ""
    format "selected=%\\nhandle\\tname\\tclass\\n" selection.count to:s
    for n in selection do format "%\\t%\\t%\\n" (getHandleByAnim n) n.name (classOf n) to:s
    local result = s as string
    close s
    result
)''',
}


def viewport_script(path):
    text = str(path)
    if any(c in text for c in ('\r', '\n', '\0')):
        raise BridgeError("Viewport path cannot contain line breaks or null bytes.")
    quoted = '"' + text.replace("\\", "\\\\").replace('"', '\\"') + '"'
    return '''(
    local target = %s
    if doesFileExist target do throw "Viewport target already exists. Choose a new path."
    local dib = viewport.getViewportDib()
    if dib == undefined do throw "Could not capture the active viewport."
    try (
        dib.filename = target
        if not (save dib quiet:true) do throw "Could not save viewport PNG."
        close dib
    ) catch (
        try (close dib) catch ()
        throw()
    )
    target
)''' % quoted


class JsonArgumentParser(argparse.ArgumentParser):
    def error(self, message):
        raise BridgeError(message)


def parser():
    result = JsonArgumentParser(description=__doc__)
    result.add_argument("--session", help="Exact session directory; defaults to latest.txt")
    result.add_argument("--timeout", type=float, default=30, help="Wait seconds (default: 30); no auto-retry")
    commands = result.add_subparsers(dest="command", required=True, parser_class=JsonArgumentParser)
    for name in ("status", "sessions", "ping", "scene", "selection"):
        commands.add_parser(name)
    execute = commands.add_parser("exec", help="Execute trusted MAXScript")
    source = execute.add_mutually_exclusive_group(required=True)
    source.add_argument("--code", help="MAXScript source text")
    source.add_argument("--file", type=Path, help="UTF-8 .ms file")
    commands.add_parser("result", help="Read an existing request without resending").add_argument("request_id")
    commands.add_parser("viewport", help="Capture active viewport PNG").add_argument("--output", type=Path)
    return result


def run(args):
    validate_timeout(args.timeout)
    if args.command == "sessions":
        sessions = []
        for folder in sorted(bridge_root().glob("*")):
            if not folder.is_dir() or not (folder / "bridge_info.txt").is_file():
                continue
            try:
                sessions.append(BridgeClient(folder).status())
            except (BridgeError, OSError, UnicodeError) as exc:
                sessions.append({"ok": False, "session": str(folder), "error": str(exc)})
        return {"ok": True, "sessions": sessions}
    client = BridgeClient(args.session)
    if args.command == "status":
        return client.status()
    if args.command == "result":
        return client.result(args.request_id)
    if args.command == "exec":
        source = args.code if args.code is not None else args.file.read_text(encoding="utf-8-sig")
    elif args.command == "viewport":
        client.require_ready()
        output = (args.output or client.session / "captures" / (uuid.uuid4().hex + ".png")).resolve()
        if output.suffix.lower() != ".png":
            raise BridgeError("Viewport output must be a .png file.")
        if output.exists():
            raise BridgeError("Viewport target already exists; choose a new output path.")
        source = viewport_script(output)
        output.parent.mkdir(parents=True, exist_ok=True)
    else:
        source = SCRIPTS[args.command]
    response = client.execute(source, args.timeout)
    if args.command == "viewport":
        response["output_path"] = str(output)
    return response


def main(argv=None):
    try:
        response = run(parser().parse_args(argv))
    except BridgeError as exc:
        response = {"ok": False, "error": str(exc), **exc.details}
    except (OSError, UnicodeError) as exc:
        response = {"ok": False, "error": str(exc)}
    print(json.dumps(response, ensure_ascii=False, indent=2))
    return 0 if response.get("ok") else 1


if __name__ == "__main__":
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    raise SystemExit(main())
