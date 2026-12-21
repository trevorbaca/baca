import abjad
import pytest

import baca


@pytest.mark.parametrize("selection", [False, True])
def test_public_clef_shift_uses_first_leaf_measure(selection):
    voice = abjad.Voice("c'1 d'1 e'1")
    staff = abjad.Staff([voice])
    argument = voice[1:] if selection else voice[1]
    clef = abjad.Clef("treble") if selection else "treble"
    wrappers = baca.override.clef_shift(argument, clef, first_measure_number=152)
    assert len(wrappers) == (4 if selection else 2)
    for wrapper in wrappers:
        assert "MEASURE_153" in wrapper.tag().words()
        assert "SHIFTED_CLEF" in wrapper.tag().words()
    text = abjad.lilypond(staff, keep_tags=True)
    assert "Staff.Clef.X-extent = ##f" in text
    assert "Staff.Clef.extra-offset = #'(-2.5 . 0)" in text
    for name in ("clef_x_extent_false", "clef_extra_offset"):
        assert f"baca.override.{name}(1)" in text
        assert (f"baca.override.{name}(2)" in text) == selection


def test_shift_only_explicit_measure_initial_clefs(monkeypatch):
    voice = abjad.Voice("c'2 d'2 e'2 f'2 g'1")
    score = abjad.Score([abjad.Staff([voice])])
    for i, name in [(0, "bass"), (1, "alto"), (2, "treble"), (4, "bass")]:
        tag = baca.tags.REAPPLIED_CLEF if i == 4 else baca.tags.EXPLICIT_CLEF
        abjad.attach(abjad.Clef(name), voice[i], tag=tag)

    def unexpected_lookup(leaf):
        raise AssertionError("Recomputed a known measure number")

    monkeypatch.setattr(abjad.get, "measure_number", unexpected_lookup)
    offsets = {abjad.offset(i): 152 + i for i in range(3)}
    baca.section._shift_measure_initial_clefs(offsets, score)
    for i, leaf in enumerate(voice):
        tags = [
            wrapper.tag().words()
            for wrapper in abjad.get.wrappers(leaf)
            if "SHIFTED_CLEF" in wrapper.tag().words()
        ]
        if i in (0, 2):
            assert len(tags) == 2
            assert all(f"MEASURE_{152 + i // 2}" in words for words in tags)
        else:
            assert not tags
