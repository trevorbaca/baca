import baca


def test_regression_copies_outside_scores(tmp_path, monkeypatch):
    monkeypatch.delenv("GITHUB_WORKSPACE", raising=False)
    section = tmp_path / "trevor" / "OtherScores" / "piece" / "sections" / "01"
    section.mkdir(parents=True)
    music = section / "music.ily"
    text = "%! -PARTS\nc'4\n"
    music.write_text(text)
    baca.build._populate_verbose_repository(section)
    baca.build._populate_untagged_repository(section)
    baca.build._log_timing(section, None)
    assert music.read_text() == text
    assert list(section.iterdir()) == [music]
    assert not (tmp_path / "trevor" / "Regression").exists()


def test_regression_directory_inside_scores(tmp_path):
    root = tmp_path.resolve()
    section = root / "Scores" / "piece" / "sections" / "01"
    for repository in ("verbose", "untagged", "bw", "timing", "scorebuilds"):
        expected = root / "Regression" / repository / "piece" / "sections" / "01"
        assert baca.build._regression_directory(section, repository) == expected


def test_regression_directory_alias(tmp_path):
    section = tmp_path / "Scores" / "piece"
    section.mkdir(parents=True)
    regression = tmp_path / "Regression"
    regression.mkdir()
    (regression / "untagged").symlink_to(section.parent, target_is_directory=True)
    assert baca.build._regression_directory(section, "untagged") is None


def test_timing_precision(tmp_path, monkeypatch, capsys):
    root = tmp_path / "trevor"
    section = root / "Scores" / "piece" / "sections" / "01"
    section.mkdir(parents=True)
    log = root / "Regression" / "timing" / "piece" / "sections" / "01" / ".timing"
    log.parent.mkdir(parents=True)
    history = b"2020-01-01 12:00:00\nPython runtime: 2 seconds\n"
    log.write_bytes(history)
    timing = baca.build.Timing(postprocess=0.3004, lilypond=0.9999)
    monkeypatch.setattr(
        baca.build.abjad.contextmanagers.Timer, "elapsed_time", lambda self: 0.1254
    )

    @baca.build.timed("make_score")
    def make_score():
        return "score"

    assert make_score(timing) == "score"
    assert timing.make_score == 0.1254
    baca.build._log_timing(section, timing)
    assert log.read_bytes().startswith(history)
    assert log.read_text().splitlines()[-4:] == [
        "Python runtime: 0.426 seconds",
        "  make_score(): 0.125 seconds",
        "  postprocess(): 0.300 seconds",
        "LilyPond runtime: 1.000 second",
    ]
    baca.build.print_all_timing(timing)
    output = capsys.readouterr().out
    assert "Python runtime 0.426 seconds" in output
    assert "LilyPond runtime 1.000 second" in output
    timing.lilypond = "SKIPPED"
    baca.build._log_timing(section, timing)
    assert log.read_text().endswith("LilyPond runtime: SKIPPED\n")
    baca.build.print_all_timing(timing)
    assert "LilyPond runtime SKIPPED ..." in capsys.readouterr().out


def test_independent_glissando_warnings(tmp_path):
    log = tmp_path / "music.log"
    warning = "warning: overwriting glissando\n"
    spanner = "warning: No spanner to end!!\n"
    log.write_text(
        warning + spanner + warning * 2 + spanner + warning + "[24]\n" + warning
    )
    for _ in range(2):
        baca.build._remove_lilypond_warnings(log, overwriting_glissando=True)
        assert log.read_text() == spanner * 2 + "[24]\n"


def test_hairpin_context_and_adjacent_diagnostics(tmp_path):
    log = tmp_path / "music.log"
    hairpin = "path with spaces/music.ily:12:5: warning: crescendo too small\n"
    retained = (
        "warning: No spanner to end!!\n"
        "Parsing...ERROR: In procedure ly:parse-file:\n"
        "error: overwriting glissando\n"
        "programming error: crescendo too small\n"
    )
    log.write_text(
        hairpin
        + "    \n    - \\tweak color #blue\n"
        + hairpin
        + retained
        + hairpin
        + "[40]\n[48]\n"
        + hairpin
    )
    baca.build._remove_lilypond_warnings(
        log, crescendo_too_small=True, overwriting_glissando=True
    )
    assert log.read_text() == retained + "[40]\n[48]\n"


def test_hairpin_flags_are_independent(tmp_path):
    log = tmp_path / "music.log"
    crescendo = "warning: crescendo too small\n    \n    \\<\n"
    decrescendo = "warning: decrescendo too small\n    \n    \\>\n"
    log.write_text(crescendo + decrescendo)
    baca.build._remove_lilypond_warnings(log, crescendo_too_small=True)
    assert log.read_text() == decrescendo
    baca.build._remove_lilypond_warnings(log, decrescendo_too_small=True)
    assert log.read_text() == ""
