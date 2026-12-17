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
