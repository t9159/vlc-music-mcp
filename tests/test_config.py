import pytest

from music_mcp.config import ConfigError, Settings, load_config


@pytest.fixture
def config_file(tmp_path):
    path = tmp_path / "config.toml"
    path.write_text("data_dir = 'data'\n[libraries]\nmain = 'שירים'\n", encoding="utf-8")
    return path


def test_relative_paths_start_at_the_config_file(config_file, tmp_path, monkeypatch):
    elsewhere = tmp_path / "elsewhere"
    elsewhere.mkdir()
    monkeypatch.chdir(elsewhere)
    config = load_config("תמר", config_file)
    assert config.db_path == (tmp_path / "data/users/תמר/music.db").resolve()
    assert config.libraries == {"main": (tmp_path / "שירים").resolve()}


def test_ignore_names(config_file):
    assert load_config("a", config_file).ignore_names == ()
    text = config_file.read_text(encoding="utf-8")
    config_file.write_text("ignore_names = ['אתר']\n" + text, encoding="utf-8")
    assert load_config("a", config_file).ignore_names == ("אתר",)
    config_file.write_text("ignore_names = 'אתר'\n" + text, encoding="utf-8")
    with pytest.raises(ConfigError):
        load_config("a", config_file)


def test_scan_timeout(config_file):
    assert load_config("a", config_file).scan_timeout_seconds == 300
    text = config_file.read_text(encoding="utf-8")
    config_file.write_text("scan_timeout_seconds = 60\n" + text, encoding="utf-8")
    assert load_config("a", config_file).scan_timeout_seconds == 60
    for bad in ("0", "'60'", "true", "nan"):
        config_file.write_text(f"scan_timeout_seconds = {bad}\n" + text, encoding="utf-8")
        with pytest.raises(ConfigError):
            load_config("a", config_file)


def test_backup_folder_is_optional_and_separate_for_each_user(config_file, tmp_path):
    assert load_config("a", config_file).backup_dir is None
    text = config_file.read_text(encoding="utf-8")
    config_file.write_text("backup_dir = 'גיבוי'\n" + text, encoding="utf-8")
    assert load_config("a", config_file).backup_dir == (tmp_path / "גיבוי/a").resolve()


def test_default_settings_file_matches_code_defaults(config_file):
    assert load_config("a", config_file).settings == Settings()


def test_user_settings_are_kept_and_partial_files_work(config_file):
    path = load_config("a", config_file).user_dir / "settings.toml"
    path.write_text("[taste]\nhalf_life_days = 7\n", encoding="utf-8-sig")
    assert load_config("a", config_file).settings == Settings(half_life_days=7)


@pytest.mark.parametrize("text", ["[taste]\nhalf_life_days = 0", "[listening]\nskip_below = 'x'", "oops"])
def test_bad_settings_are_rejected(config_file, text):
    (load_config("a", config_file).user_dir / "settings.toml").write_text(text, encoding="utf-8")
    with pytest.raises(ConfigError):
        load_config("a", config_file)


@pytest.mark.parametrize("name", ["", "..", "../b", "..\\b", "a/b", "C:", "a.b", "nul", "x" * 65])
def test_unsafe_user_names_are_rejected(config_file, name):
    with pytest.raises(ConfigError):
        load_config(name, config_file)
