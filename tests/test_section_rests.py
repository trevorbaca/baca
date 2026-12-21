import fractions

import abjad

import baca


def _replace(voice):
    score = abjad.Score([abjad.Staff([voice])])
    offsets = {abjad.Offset(fractions.Fraction(i)): i + 1 for i in range(2)}
    signatures = [abjad.TimeSignature((4, 4))] * 2
    baca.section._replace_rests_with_multimeasure_rests(offsets, score, signatures)


def test_skip_grouping_without_direct_rests(monkeypatch):
    def unexpected_grouping(leaves):
        raise AssertionError("Grouped a voice without direct rests")

    monkeypatch.setattr(abjad.select, "group_by_measure", unexpected_grouping)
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
    group_by_measure = abjad.select.group_by_measure

    def check_unmodified(leaves):
        assert all(len(voice) == 5 for voice in voices)
        return group_by_measure(leaves)

    monkeypatch.setattr(abjad.select, "group_by_measure", check_unmodified)
    baca.section._replace_rests_with_multimeasure_rests(offsets, score, signatures)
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
