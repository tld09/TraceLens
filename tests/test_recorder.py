import json
from io import StringIO

from tracelens.instrumentation import Recorder
from tracelens.models import Settings


def record(tmp_path, source, **kwargs):
    stream = StringIO()
    filename = tmp_path / "test_program.py"
    filename.write_text(source)
    program = compile(source, str(filename), "exec")
    with Recorder(tmp_path, Settings(**kwargs), stream) as recorder:
        exec(program, {"__name__": "example"})
    return recorder, [json.loads(row) for row in stream.getvalue().splitlines()]


def test_recorded_sequence(tmp_path):
    source = """from tracelens import checkpoint
def outer():
    value = []
    def inner():
        value.append('x')
        checkpoint('ready',watch={'item':value})
        try:
            raise LookupError('test')
        except LookupError:
            yield value
    return next(inner())
result=outer()
"""
    _, events = record(tmp_path, source)
    cp = next(e for e in events if e["checkpoint"])
    assert cp["previous"] == 5
    assert cp["stack"] == ["<module>", "outer", "outer.<locals>.inner"]
    assert list(cp["snapshot"]["roots"]) == ["item"]
    assert any(e["kind"] == "yield" for e in events)
    assert [e["seq"] for e in events] == list(range(1, len(events) + 1))
    assert any(e["kind"] == "exception" for e in events)
    assert all(e["file"] == "test_program.py" for e in events)


def test_filters(tmp_path):
    _, events = record(tmp_path, "x=3", modules=["other"])
    assert not events
    rec, events = record(tmp_path, "x=3", max_events=1)
    assert len(events) == 1 and rec.limit == "events"
    rec, events = record(tmp_path, "x=3", max_bytes=512)
    assert rec.limit == "bytes"
    _, events = record(tmp_path, "x=3\ny=4\ny+=1", mode="watch", watch=["x"])
    assert [e["kind"] for e in events] == ["call", "line", "return"]


def test_restores_trace_hooks(tmp_path):
    import sys
    import threading

    main, thread = sys.gettrace(), threading.gettrace()
    record(tmp_path, "x=123")
    assert sys.gettrace() is main
    assert threading.gettrace() is thread


def test_suspension_resume_and_close(tmp_path):
    _, events = record(
        tmp_path,
        """def gen():
    yield None
    yield 42
g = gen()
next(g)
next(g)
g.close()
""",
    )
    points = [e for e in events if e["name"] == "gen"]
    assert [e["kind"] for e in points if e["kind"] in {"yield", "unwind", "return"}] == [
        "yield",
        "yield",
        "unwind",
    ]
    assert len({e["frame"] for e in points}) == 1
