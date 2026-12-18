"""Private mesen-agent runner for the ignored NES integration tests.

Each call retains its isolated directory and logs, including on failure.
"""
import json
import os
from pathlib import Path
import signal
import subprocess
import tempfile


class RunFailure(Exception):
    def __init__(self, kind, detail, directory):
        self.kind, self.directory = kind, Path(directory)
        super().__init__(f"{kind}: {detail}; logs: {directory}")


def execute(command, directory, timeout, env=None, *, stdout_name="stdout.jsonl", stderr_name="stderr.log"):
    """Bound a process independently of its own watchdog; never pipe its output."""
    directory = Path(directory)
    with (directory / stdout_name).open("wb") as out, (directory / stderr_name).open("wb") as err:
        if os.name == "nt":
            from nes_process_windows import WindowsProcessError, execute_windows

            try:
                return execute_windows(command, out, err, timeout, env)
            except WindowsProcessError as error:
                raise RunFailure(error.kind, str(error), directory) from error
        try:
            process = subprocess.Popen(command, stdout=out, stderr=err, env=env, start_new_session=True)
        except OSError as error:
            raise RunFailure("environment", f"cannot start {command[0]}: {error}", directory) from error
        try:
            return process.wait(timeout=timeout)
        except subprocess.TimeoutExpired as error:
            os.killpg(process.pid, signal.SIGKILL)
            process.wait()
            raise RunFailure("external_timeout", f"external timeout after {timeout}s", directory) from error


def agent_prefix(binary):
    """Accept one executable path or an explicit argument vector prefix."""
    if isinstance(binary, (str, os.PathLike)):
        return [str(binary)]
    return [os.fspath(arg) for arg in binary]


def run(binary, rom, lua, frames, *, marker, input_spec=None, screenshot=False, audio=None, timeout=20):
    directory = Path(tempfile.mkdtemp(prefix="vtlxx-nes-"))
    home = directory / "home"
    home.mkdir()
    command = agent_prefix(binary) + [str(rom), "--home", str(home), "--frames", str(frames),
               "--timeout", str(max(1, int(timeout) - 2)), "--lua-timeout", "2", "--lua", str(lua)]
    if input_spec is not None:
        command += ["--input", input_spec]
    if screenshot:
        command += ["--screenshot", str(directory / "screen.png")]
    if audio is not None:
        command += ["--audio", str(audio)]
    env = dict(os.environ, DISPLAY="", WAYLAND_DISPLAY="")
    status = execute(command, directory, timeout, env)
    try:
        lines = (directory / "stdout.jsonl").read_text(encoding="utf-8").splitlines()
        events = [json.loads(line) for line in lines]
        if not all(isinstance(event, dict) and isinstance(event.get("event"), str) for event in events):
            raise ValueError("record is not an event object")
        summaries = [event for event in events if event["event"] == "summary"]
        logs = [event for event in events if event["event"] == "lua_log"]
        if len(summaries) != 1 or not events or events[-1] != summaries[0]:
            raise ValueError("missing, repeated or non-final summary")
        summary = summaries[0]
        if (not isinstance(summary.get("ok"), bool) or not isinstance(summary.get("reason"), str)
                or type(summary.get("frames_executed")) is not int):
            raise ValueError("invalid summary fields")
        if len(logs) != 1 or type(logs[0].get("error_count")) is not int or not isinstance(logs[0].get("text"), str):
            raise ValueError("missing or malformed Lua log")
    except (OSError, UnicodeError, json.JSONDecodeError, ValueError) as error:
        raise RunFailure("protocol", str(error), directory) from error
    if summary["reason"] == "timeout":
        raise RunFailure("internal_timeout", "agent internal timeout", directory)
    if summary["reason"] == "lua_error" or logs[0]["error_count"] != 0 or any(e["event"] == "lua_error" for e in events):
        raise RunFailure("verification", logs[0]["text"], directory)
    if status != 0 or summary["ok"] is not True or summary["reason"] != "frame_limit" or summary["frames_executed"] != frames:
        raise RunFailure("protocol", f"exit {status}, summary {summary}", directory)
    if logs[0]["text"].splitlines().count(marker) != 1:
        raise RunFailure("protocol", f"missing or repeated completion marker {marker!r}", directory)
    if audio is not None:
        saved = [event for event in events if event["event"] == "audio_saved"]
        if len(saved) != 1 or Path(saved[0].get("file", "")).resolve() != Path(audio).resolve():
            raise RunFailure("protocol", f"missing or mismatched audio_saved event: {saved}", directory)
        if not Path(audio).is_file():
            raise RunFailure("protocol", f"audio artifact was not created: {audio}", directory)
    return directory
