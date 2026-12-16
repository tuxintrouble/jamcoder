from jamcoder.history import History


def test_undo_and_redo_go_through_the_steps():
    state = {"notes": [1]}
    history = History(state)
    assert history.undo() is None and history.redo() is None
    state["notes"].append(2)
    assert history.record(state)
    assert not history.record(state)  # the same again: no step
    before = history.undo()
    assert before == {"notes": [1]}
    assert history.redo() == {"notes": [1, 2]}
    history.undo()
    assert history.record({"notes": [3]})  # a new step: nothing to redo any more
    assert history.redo() is None


def test_a_copy_edited_does_not_change_the_history():
    history = History([1])
    history.record([1, 2])
    back = history.undo()
    back.append(9)
    assert history.redo() == [1, 2] and history.undo() == [1]
