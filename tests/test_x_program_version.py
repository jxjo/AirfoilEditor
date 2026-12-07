import io
from contextlib import contextmanager, nullcontext

import pytest

from airfoileditor.model import xo2_driver
from airfoileditor.model.xo2_driver import Worker, Xoptfoil2


@pytest.mark.parametrize("program_class", [Worker, Xoptfoil2])
@pytest.mark.parametrize("version, expected_ready", [("2.0.0", True), ("1.0.9", False)])
@pytest.mark.parametrize("colored", [False, True])
def test_program_version_detection(monkeypatch, tmp_path, program_class,
                                   version, expected_ready, colored):
    monkeypatch.setattr(program_class, "ready", False)
    monkeypatch.setattr(program_class, "version", "")
    monkeypatch.setattr(program_class, "ready_msg", "")
    monkeypatch.setattr(program_class, "exe_dir", str(tmp_path))
    program = program_class(workingDir=str(tmp_path))
    name = program_class.NAME
    header = (f"\x1b[94m {name}\x1b[0m                                 "
              f"\x1b[1;32m{version}\x1b[0m") if colored else f" {name} {version}"

    def execute(args, workingDir, capture_output):
        assert args == "-h"
        assert workingDir == str(tmp_path)
        assert capture_output
        program._pipe_out_lines = ["", header, "Usage information"]
        return 0

    monkeypatch.setattr(program, "_execute", execute)

    assert program.isReady(str(tmp_path), min_version="2.0.0") is expected_ready
    assert program.version == version
    if expected_ready:
        assert program.ready_msg == "Ready"
    else:
        assert program.ready_msg == f"wrong version {version} - need 2.0.0"


@pytest.mark.parametrize("parent_has_stdout", [True, False])
def test_optimizer_console_streams_follow_parent_stdout(monkeypatch, tmp_path,
                                                        parent_has_stdout):
    program = Xoptfoil2(workingDir=str(tmp_path))
    program.exe_dir = str(tmp_path)
    captured = {}
    console_output = io.StringIO()
    released = []

    class Process:
        returncode = None

        def poll(self):
            return self.returncode

    def popen(args, **kwargs):
        captured.update(kwargs)
        return Process()

    @contextmanager
    def child_console():
        try:
            yield console_output
        finally:
            released.append(True)

    monkeypatch.setattr(program, "_child_console", child_console)
    monkeypatch.setattr(xo2_driver.sys, "stdout", object() if parent_has_stdout else None)
    monkeypatch.setattr(xo2_driver, "Popen", popen)

    assert program._execute_async([], workingDir=str(tmp_path)) == 0
    assert captured["stderr"] is xo2_driver.PIPE
    if xo2_driver.os.name == "nt" and not parent_has_stdout:
        assert captured["stdout"] is console_output
        assert captured["creationflags"] == 0
        assert released == [True]
    else:
        assert captured["stdout"] is None
        assert released == []


def test_optimizer_console_handles_immediate_failure_without_stderr(monkeypatch, tmp_path):
    program = Xoptfoil2(workingDir=str(tmp_path))
    program.exe_dir = str(tmp_path)
    captured = {}

    class Process:
        returncode = None
        stderr = None

        def poll(self):
            self.returncode = 1
            return self.returncode

    monkeypatch.setattr(xo2_driver.sys, "stdout", None)
    monkeypatch.setattr(program, "_child_console", nullcontext)

    def popen(args, **kwargs):
        captured.update(kwargs)
        return Process()

    monkeypatch.setattr(xo2_driver, "Popen", popen)

    assert program._execute_async([], workingDir=str(tmp_path)) == 1
    assert captured["stderr"] is xo2_driver.PIPE
    if xo2_driver.os.name == "nt":
        assert captured["creationflags"] == xo2_driver.CREATE_NEW_CONSOLE
    assert program._pipe_error_lines == []
