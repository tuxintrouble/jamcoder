import ast
import re
from pathlib import Path

import pytest

from jamcoder_agent import protocol as p


def test_roundtrip():
    msg = p.request(1, "exec", code="d1 >> play('x-o-')", quantize="bar")
    assert p.decode(p.encode(msg)) == msg


def test_encode_is_single_line():
    data = p.encode(p.request(2, "exec", code="a\n\nb"))
    assert data.endswith(b"\n") and data.count(b"\n") == 1


def test_linebuffer_splits_and_keeps_partial():
    buf = p.LineBuffer()
    a = p.encode(p.event("log", level="normal", text="hi"))
    b = p.encode(p.result_ok(3))
    assert buf.feed(a + b[:5]) == [p.decode(a)]
    assert buf.feed(b[5:]) == [p.decode(b)]


@pytest.mark.parametrize("bad", [b"", b"[]", b"{}", b"{not json}", b'{"type": 1}'])
def test_decode_rejects(bad):
    with pytest.raises(p.ProtocolError):
        p.decode(bad)


def test_unknown_types_rejected():
    with pytest.raises(p.ProtocolError):
        p.request(1, "rm_rf")
    with pytest.raises(p.ProtocolError):
        p.event("nope")


def test_result_error_shape():
    msg = p.result_error(5, "NameError", "name 'x' is not defined", line=2)
    assert msg["ok"] is False and msg["error"]["line"] == 2


def test_a_bad_line_does_not_cost_the_good_ones_around_it():
    buffer = p.LineBuffer()
    errors = []
    data = b'{"type":"a"}\nnot json\n{"type":"b"}\n'
    assert [m["type"] for m in buffer.feed(data, errors.append)] == ["a", "b"]
    assert len(errors) == 1
    with pytest.raises(p.ProtocolError):
        p.LineBuffer().feed(data)


def test_every_request_type_has_its_handler_and_the_other_way_round():
    """The list in the protocol and the `on_<type>` methods of the server
    are two lists; this keeps them one."""
    from jamcoder_agent import server

    handlers = {name[3:] for name in dir(server.AgentServer) if name.startswith("on_")}
    assert handlers == set(p.REQUEST_TYPES)
    assert set(server.SLOW_REQUESTS) <= handlers


SRC = Path(__file__).resolve().parents[1] / "src"
DOC = SRC.parent / "docs" / "agent-protocol.md"


def _text(node) -> str | None:
    return node.value if isinstance(node, ast.Constant) and isinstance(node.value, str) else None


def handler_fields() -> dict[str, set[str]]:
    """Which fields of the message every `on_<type>` of the server reads."""
    tree = ast.parse((SRC / "jamcoder_agent" / "server.py").read_text())
    found: dict[str, set[str]] = {}
    for function in ast.walk(tree):
        if not isinstance(function, ast.FunctionDef) or not function.name.startswith("on_"):
            continue
        fields = found.setdefault(function.name[3:], set())
        for node in ast.walk(function):
            if (
                isinstance(node, ast.Call)
                and isinstance(node.func, ast.Attribute)
                and node.func.attr == "get"
                and getattr(node.func.value, "id", "") == "message"
                and node.args
            ):
                fields.add(_text(node.args[0]) or "?")
            if isinstance(node, ast.Subscript) and getattr(node.value, "id", "") == "message":
                fields.add(_text(node.slice) or "?")
    return found


def sent(method: str, folder: str) -> list[tuple[str, set[str], str]]:
    """Every `x.<method>("name", …, field=…)` under src/<folder>: the name, the
    keyword fields and where it stands."""
    calls = []
    for path in sorted((SRC / folder).rglob("*.py")):
        for node in ast.walk(ast.parse(path.read_text())):
            if (
                isinstance(node, ast.Call)
                and isinstance(node.func, ast.Attribute)
                and node.func.attr == method
                and node.args
                and _text(node.args[0]) is not None
            ):
                fields = {k.arg for k in node.keywords if k.arg}
                calls.append((_text(node.args[0]), fields, f"{path.name}:{node.lineno}"))
    return calls


def test_the_server_reads_the_fields_the_protocol_names_and_no_others():
    read = handler_fields()
    read["hello"].add("token")  # checked before any handler runs
    for kind, fields in read.items():
        assert fields - {"id", "type"} == set(p.REQUESTS[kind]), kind


def test_the_ide_sends_only_fields_the_protocol_names():
    calls = [c for m in ("request", "call") for c in sent(m, "jamcoder/backends/renardo")]
    assert len(calls) > 20  # the search still finds them
    for kind, fields, where in calls:
        assert kind in p.REQUESTS, where
        assert fields - {"timeout"} <= set(p.REQUESTS[kind]), where


def test_the_agent_emits_only_events_and_fields_the_protocol_names():
    calls = sent("emit", "jamcoder_agent")
    assert {kind for kind, _, _ in calls} == set(p.EVENT_NAMES)  # and every event is sent
    for kind, fields, where in calls:
        assert fields <= set(p.EVENTS[kind]), where


def test_what_the_agent_puts_into_events_is_what_the_protocol_names():
    from jamcoder_agent import audio, server

    assert set(audio.frame([0.0] * audio.COUNT)) == set(p.EVENTS["audio"])
    scale = {"scale": "major", "scale_steps": [0, 2, 4, 5, 7, 9, 11], "root": 0}
    clock = server.clock_fields({"now": 5.0, "bpm": 120, **scale})
    assert set(clock) == set(p.EVENTS["clock"])
    assert p.EVENT_NAMES - {"notes", "osc", "audio"} == server.DEFAULT_EVENTS


def doc_rows(heading: str) -> dict[str, str]:
    """The table under a heading of docs/agent-protocol.md: {name: fields cell}."""
    section = DOC.read_text().split(f"## {heading}")[1].split("\n## ")[0]
    rows = {}
    for line in section.splitlines():
        cells = [cell.strip() for cell in line.strip().strip("|").split(" | ")]
        if line.startswith("| `"):
            rows[cells[0].strip("`")] = cells[1]
    return rows


@pytest.mark.parametrize(
    ("heading", "spec"),
    [("Anfragen", p.REQUESTS), ("Ereignisse", p.EVENTS)],
)
def test_the_documentation_lists_what_the_protocol_names(heading, spec):
    if not DOC.exists():
        pytest.skip("docs/agent-protocol.md is not in this copy")
    rows = doc_rows(heading)
    assert set(rows) == set(spec)
    for name, fields in spec.items():
        for field in fields:
            assert re.search(rf"`{field}\b", rows[name]), f"{name}: {field} is not documented"
