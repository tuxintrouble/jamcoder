from jamcoder import finding


def test_matches_ignore_case_unless_asked():
    text = "p1 >> Pluck([0])\np2 >> pluck([2])  # pluck."
    assert finding.matches(text, "pluck") == [(6, 11), (23, 28), (37, 42)]
    assert finding.matches(text, "pluck", case=True) == [(23, 28), (37, 42)]
    assert finding.matches(text, "[0]") == [(12, 15)]  # no regular expression
    assert finding.matches(text, "") == []


def test_next_and_previous_go_round():
    found = [(6, 11), (23, 28), (37, 42)]
    assert finding.pick(found, 0, 1) == 0
    assert finding.pick(found, 23, 1) == 1  # a match at the cursor counts
    assert finding.pick(found, 38, 1) == 0  # round to the first
    assert finding.pick(found, 23, -1) == 0
    assert finding.pick(found, 3, -1) == 2  # round to the last
    assert finding.pick([], 3, 1) is None
    assert finding.count_text(found, 1) == "2/3" and finding.count_text([], None) == "no match"


def test_whole_words_leave_longer_names_alone():
    text = "d1 >> pluck()\nd12 >> bass()\nd1.stop()"
    assert len(finding.matches(text, "d1")) == 3
    assert finding.matches(text, "d1", word=True) == [(0, 2), (28, 30)]
