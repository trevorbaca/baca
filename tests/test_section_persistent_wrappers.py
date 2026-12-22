import abjad

import baca


def test_untreated_spanners_skip_previous_indicator_lookup(monkeypatch):
    voice = abjad.Voice("c'8 c'8")
    score = abjad.Score([abjad.Staff([voice])])
    start = abjad.bundle(abjad.StartTextSpan(), r"- \tweak color #red")
    abjad.attach(start, voice[0])
    abjad.attach(abjad.StopTextSpan(), voice[1])
    abjad.attach(abjad.StartBeam(), voice[0])
    abjad.attach(abjad.StopBeam(), voice[1])
    abjad.attach(abjad.Tie(), voice[0])
    abjad.attach(abjad.RepeatTie(), voice[1])
    before = abjad.lilypond(score, keep_tags=True)

    def unexpected_lookup(*args, **kwargs):
        raise AssertionError((args, kwargs))

    with monkeypatch.context() as patch:
        patch.setattr(abjad.get, "effective_indicator", unexpected_lookup)
        baca.section.treat_untreated_persistent_wrappers(score)
    assert abjad.lilypond(score, keep_tags=True) == before


def test_untreated_dynamics_and_hairpins_keep_status():
    voice = abjad.Voice("c'4 d'4 e'4 f'4", name="Voice")
    score = abjad.Score([abjad.Staff([voice])])
    abjad.attach(abjad.Dynamic("p"), voice[0])
    abjad.attach(abjad.Dynamic("p"), voice[1])
    abjad.attach(abjad.StartHairpin("<"), voice[2])
    abjad.attach(abjad.StopHairpin(), voice[3])
    abjad.attach(abjad.StartSlur(), voice[0])
    abjad.attach(abjad.StopSlur(), voice[2])
    baca.section.treat_untreated_persistent_wrappers(score)
    first = abjad.get.wrapper(voice[0], abjad.Dynamic)
    second = abjad.get.wrapper(voice[1], abjad.Dynamic)
    hairpin = abjad.get.wrapper(voice[2], abjad.StartHairpin)
    assert "EXPLICIT_DYNAMIC" in first.tag().words()
    assert "REDUNDANT_DYNAMIC" in second.tag().words()
    assert "EXPLICIT_DYNAMIC" in hairpin.tag().words()
    assert not abjad.get.wrapper(voice[3], abjad.StopHairpin).is_bundled()


def test_direct_treatment_ignores_excluded_wrappers():
    voice = abjad.Voice("c'4 d'4")
    abjad.attach(abjad.StartSlur(), voice[0])
    abjad.attach(abjad.StopSlur(), voice[1])
    before = abjad.lilypond(voice, keep_tags=True)
    for leaf in voice:
        for wrapper in abjad.get.wrappers(leaf):
            assert baca.treat.treat_persistent_wrapper({}, wrapper, "explicit") is None
    assert abjad.lilypond(voice, keep_tags=True) == before
