import abjad

import baca


def test_single_staff_spacing():
    score = baca.docs.make_single_staff_score("c'4", pndfs="1/12")
    assert "proportionalNotationDuration = #1/12\n" in abjad.lilypond(score)


def test_harmonic_series_spacing():
    file = baca.pcollections.illustrate_harmonic_series(baca.HarmonicSeries("A1"))
    assert "proportionalNotationDuration = #1/8\n" in abjad.lilypond(file)
