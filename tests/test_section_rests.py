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
