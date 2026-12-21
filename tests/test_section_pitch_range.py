import abjad

import baca


def test_color_out_of_range_pitches():
    voice = abjad.Voice("c4 c4 c4 <g c'>4 <c g>4")
    score = abjad.Score([abjad.Staff([voice])])
    abjad.attach(abjad.Violin(), voice[0])
    abjad.attach(baca.enums.HIDDEN, voice[1])
    abjad.attach(baca.enums.ALLOW_OUT_OF_RANGE, voice[2])
    baca.section.color_out_of_range_pitches(score)
    colored = [
        leaf for leaf in voice if r"\baca-out-of-range-coloring" in abjad.lilypond(leaf)
    ]
    assert colored == [voice[0], voice[4]]
    voice[0].set_written_pitch(abjad.NamedPitch("A4"))
    allowed = (baca.enums.HIDDEN, baca.enums.ALLOW_OUT_OF_RANGE)
    assert abjad.wf.check_out_of_range_pitches(score, allow_indicators=allowed) == (
        [voice[4]],
        5,
    )


def test_color_out_of_range_pitches_legacy_abjad(monkeypatch):
    monkeypatch.delattr(abjad.iterpitches, "in_instrument_range", raising=False)
    voice = abjad.Voice("d4 e4")
    score = abjad.Score([abjad.Staff([voice])])
    abjad.attach(abjad.ClarinetInBFlat(), voice[0])
    baca.section.color_out_of_range_pitches(score)
    assert r"\baca-out-of-range-coloring" in abjad.lilypond(voice[0])
    assert r"\baca-out-of-range-coloring" not in abjad.lilypond(voice[1])
