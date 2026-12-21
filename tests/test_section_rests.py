import fractions

import abjad

import baca


def _replace(voice):
    score = abjad.Score([abjad.Staff([voice])])
    offsets = {abjad.Offset(fractions.Fraction(i)): i + 1 for i in range(2)}
    signatures = [abjad.TimeSignature((4, 4))] * 2
    baca.section._replace_rests_with_multimeasure_rests(offsets, score, signatures)


def test_skip_grouping_without_direct_rests(monkeypatch):
    def unexpected_grouping(leaves, starts=None):
        raise AssertionError("Grouped a voice without direct rests")

    monkeypatch.setattr(abjad.select, "group_by_measure", unexpected_grouping)
    monkeypatch.setattr(baca.section, "_group_leaves_by_measure", unexpected_grouping)
    for voice in (
        abjad.Voice(),
        abjad.Voice("c'1 d'1"),
        abjad.Voice("R1 s1"),
        abjad.Voice([abjad.Container("r2 r2"), abjad.Note("c'1")]),
    ):
        before = abjad.lilypond(voice)
        _replace(voice)
        assert abjad.lilypond(voice) == before


def test_replace_direct_rests_only_in_whole_rest_measures():
    voice = abjad.Voice("r2 r2 c'2 r2")
    last_measure = voice[2:]
    _replace(voice)
    assert isinstance(voice[0], abjad.MultimeasureRest)
    assert abjad.get.duration(voice[0]) == abjad.Duration(1)
    assert voice[1:] == last_measure


def test_collect_across_voices_before_replacing_adjacent_measures(monkeypatch):
    voices = [abjad.Voice("r4 r2 r2 r2 c'1") for _ in range(2)]
    score = abjad.Score([abjad.Staff([voice]) for voice in voices])
    signatures = [abjad.TimeSignature(pair) for pair in [(3, 4), (4, 4), (4, 4)]]
    for voice in voices:
        abjad.attach(signatures[0], voice[0])
        abjad.attach(signatures[1], voice[2])
        abjad.attach(abjad.Dynamic("p"), voice[2], tag=abjad.Tag("TEST"))
    offsets = {
        abjad.Offset(fractions.Fraction(n, 4)): i + 1 for i, n in enumerate([0, 3, 7])
    }
    group_by_measure = baca.section._group_leaves_by_measure
    calls = []

    def check_unmodified(leaves, starts):
        calls.append(leaves)
        assert all(len(voice) == 5 for voice in voices)
        groups = group_by_measure(leaves, starts)
        assert groups == abjad.select.group_by_measure(leaves)
        return groups

    monkeypatch.setattr(baca.section, "_group_leaves_by_measure", check_unmodified)
    baca.section._replace_rests_with_multimeasure_rests(offsets, score, signatures)
    assert len(calls) == 2
    for voice in voices:
        assert len(voice) == 3
        assert all(isinstance(_, abjad.MultimeasureRest) for _ in voice[:2])
        assert abjad.get.duration(voice[0]) == abjad.Duration(3, 4)
        assert abjad.get.duration(voice[1]) == abjad.Duration(1)
        assert abjad.get.indicator(voice[0], abjad.TimeSignature) == signatures[0]
        assert abjad.get.indicator(voice[1], abjad.TimeSignature) == signatures[1]
        assert abjad.get.wrapper(voice[1], abjad.Dynamic).tag() == abjad.Tag("TEST")
        assert isinstance(voice[2], abjad.Note)


def test_spanning_rest_changes_offsets_for_following_group():
    voice = abjad.Voice("r1 r1 c'1")
    score = abjad.Score([abjad.Staff([voice])])
    signatures = [
        abjad.TimeSignature(pair) for pair in [(3, 4), (1, 4), (4, 4), (4, 4)]
    ]
    offsets = {
        abjad.Offset(fractions.Fraction(n, 4)): i + 1
        for i, n in enumerate([0, 3, 4, 8])
    }
    baca.section._replace_rests_with_multimeasure_rests(offsets, score, signatures)
    assert isinstance(voice[0], abjad.MultimeasureRest)
    assert abjad.get.duration(voice[0]) == abjad.Duration(3, 4)
    assert isinstance(voice[1], abjad.Rest)


def test_anchor_skip_starts_its_own_group(monkeypatch):
    voice = abjad.Voice("r1 r1 c'4")
    group = baca.section._group_leaves_by_measure
    lengths = []

    def check(leaves, starts):
        groups = group(leaves, starts)
        lengths.extend(len(_) for _ in groups)
        return groups

    monkeypatch.setattr(baca.section, "_group_leaves_by_measure", check)
    score = abjad.Score([abjad.Staff([voice])])
    offsets = {abjad.offset(i): i + 11 for i in range(3)}
    signatures = [abjad.TimeSignature((4, 4))] * 2
    baca.section._replace_rests_with_multimeasure_rests(offsets, score, signatures)
    assert lengths == [1, 1, 1]
    assert isinstance(voice[0], abjad.MultimeasureRest)
    assert isinstance(voice[1], abjad.Rest)


def test_grace_displacements_at_measure_boundaries():
    voice = abjad.Voice("r1 r1 c'4")
    abjad.attach(abjad.BeforeGraceContainer("cs'16"), voice[0])
    abjad.attach(abjad.BeforeGraceContainer("d'16"), voice[1])
    leaves = abjad.select.leaves(voice)
    starts = [abjad.offset(i) for i in range(3)]
    groups = baca.section._group_leaves_by_measure(leaves, starts)
    assert groups == abjad.select.group_by_measure(leaves)
    assert [len(_) for _ in groups] == [1, 2, 1, 1]


def test_nested_voice_replaces_its_own_rests():
    inner = abjad.Voice("r2 r2")
    outer = abjad.Voice([inner, abjad.Rest("r1")])
    _replace(outer)
    assert outer[0] is inner
    assert len(inner) == 1 and isinstance(inner[0], abjad.MultimeasureRest)
    assert isinstance(outer[1], abjad.Rest)


def test_duration_change_falls_back_for_subsequent_voices(monkeypatch):
    first = abjad.Voice("r1 r1 c'1")
    second = abjad.Voice("r2 r2 c'1 d'1")
    score = abjad.Score([abjad.Staff([first]), abjad.Staff([second])])
    offsets = {abjad.offset(n, 4): i + 1 for i, n in enumerate([0, 3, 4, 8])}
    signatures = [
        abjad.TimeSignature(pair) for pair in [(3, 4), (1, 4), (4, 4), (4, 4)]
    ]
    calls = []
    original = abjad.select.group_by_measure

    def record(leaves):
        calls.append(leaves[0])
        return original(leaves)

    monkeypatch.setattr(abjad.select, "group_by_measure", record)
    expected = second[0]
    baca.section._replace_rests_with_multimeasure_rests(offsets, score, signatures)
    assert calls == [expected]
