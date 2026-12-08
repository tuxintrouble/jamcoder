from jamcoder_agent.executor import check_code, run_code


def test_success_returns_none_and_fills_namespace():
    ns = {}
    assert run_code("a = 1\n\nb = a + 1", ns) is None
    assert ns["b"] == 2


def test_runtime_error_reports_block_line():
    error = run_code("a = 1\nb = undefined_name\nc = 3", {})
    assert error["type"] == "NameError"
    assert error["line"] == 2
    assert "undefined_name" in error["message"]
    assert 'File "FoxDot", line 2' in error["traceback"]
    assert "executor.py" not in error["traceback"]  # agent frames are hidden


def test_syntax_error_reports_line():
    error = run_code("a = 1\nb = (", {})
    assert error["type"] == "SyntaxError"
    assert error["line"] == 2
    assert error["traceback"]


def test_error_inside_earlier_block_function_maps_to_calling_line():
    ns = {}
    assert run_code("\n\n\n\ndef boom():\n    return 1 / 0", ns) is None
    error = run_code("x = 1\nboom()", ns)
    assert error["type"] == "ZeroDivisionError"
    assert error["line"] == 2  # not line 6 of the block that defined boom()


def test_system_exit_is_caught():
    error = run_code("raise SystemExit(3)", {})
    assert error["type"] == "SystemExit"
    assert error["line"] == 1


def test_check_code_compiles_only():
    assert check_code("undefined_name") is None
    assert check_code("def (:")["type"] == "SyntaxError"


def test_traceback_shows_the_block_source_line():
    error = run_code("a = 1\nb = 1 / 0", {"__name__": "jamcoder_agent.executor"})
    assert "    b = 1 / 0" in error["traceback"]
    assert error["traceback"].startswith("Traceback (most recent call last):")
    assert error["traceback"].endswith("ZeroDivisionError: division by zero")


def test_traceback_keeps_frames_of_real_files():
    error = run_code("import json\njson.loads('{')", {})
    assert error["line"] == 2
    assert "decoder.py" in error["traceback"]
