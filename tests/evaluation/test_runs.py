"""실험 결과 폴더 위치(evaluation/runs.py)와 검색 평가의 결과 폴더 선택."""

from datetime import datetime, timezone
from types import SimpleNamespace

import pytest

from evaluation import runs
from evaluation.retrieval.experiment import result_dir

NOW = datetime(2026, 12, 22, 10, 0, 0, tzinfo=timezone.utc)


@pytest.mark.parametrize("name", ["e01-baseline", "e02-top-k-9", "baseline", "v0-local"])
def test_name_rule_accepts(name):
    assert runs.check_name(name) == name


@pytest.mark.parametrize("name", ["", "../e01", "E01-baseline", "e01_baseline", "e01 baseline", "-e01", "_demo"])
def test_name_rule_rejects(name):
    with pytest.raises(ValueError, match="실험 이름"):
        runs.check_name(name)


def test_experiment_layout(tmp_path):
    assert runs.experiment_dir(tmp_path, "e02-top-k-9") == tmp_path / "runs" / "e02-top-k-9"
    assert runs.demo_dir(tmp_path, "e02-top-k-9", NOW) == (
        tmp_path / "runs" / "_demo" / "e02-top-k-9-20261222-100000-000000")


def test_keep_setting_copies_then_checks(tmp_path):
    config = tmp_path / "e02-top-k-9.toml"
    config.write_text("[retrieval]\ntop_k = 9\n", encoding="utf-8")
    folder = tmp_path / "runs" / "e02-top-k-9"
    runs.keep_setting(config, folder)
    assert (folder / "setting.toml").read_text(encoding="utf-8") == "[retrieval]\ntop_k = 9\n"
    runs.keep_setting(config, folder)  # 같은 내용이면 그대로 둔다
    # 결과가 나온 뒤 설정 파일을 고치면 같은 이름 아래 다른 설정이 섞이므로 멈춘다
    config.write_text("[retrieval]\ntop_k = 5\n", encoding="utf-8")
    with pytest.raises(ValueError, match="새 번호"):
        runs.keep_setting(config, folder)
    assert (folder / "setting.toml").read_text(encoding="utf-8") == "[retrieval]\ntop_k = 9\n"


@pytest.fixture
def settings(tmp_path):
    config = tmp_path / "configs" / "experiments" / "e02-top-k-9.toml"
    config.parent.mkdir(parents=True)
    config.write_text("[retrieval]\ntop_k = 9\n", encoding="utf-8")
    return SimpleNamespace(config_file=config, data_dir=tmp_path / "data")


def options(output=None, openai=False):
    return SimpleNamespace(output=output, openai=openai)


def test_result_dir_openai_uses_experiment_folder(settings):
    folder = settings.data_dir / "runs" / "e02-top-k-9"
    assert result_dir(options(openai=True), settings, NOW) == folder / "retrieval"
    assert (folder / "setting.toml").read_bytes() == settings.config_file.read_bytes()


def test_result_dir_demo_stays_out_of_experiment_folder(settings):
    output = result_dir(options(), settings, NOW)
    assert output.parent == settings.data_dir / "runs" / "_demo"
    assert not (settings.data_dir / "runs" / "e02-top-k-9").exists()


def test_result_dir_output_option_wins(settings, tmp_path):
    assert result_dir(options(output=tmp_path / "mine", openai=True), settings, NOW) == tmp_path / "mine"
    assert not (settings.data_dir / "runs").exists()


def test_result_dir_existing_result_is_left_to_caller(settings):
    # 이미 결과가 있으면 설정 비교 없이 경로만 돌려주고, 호출한 쪽이 덮어쓰기를 거부한다
    (settings.data_dir / "runs" / "e02-top-k-9" / "retrieval").mkdir(parents=True)
    settings.config_file.write_text("[retrieval]\ntop_k = 5\n", encoding="utf-8")
    assert result_dir(options(openai=True), settings, NOW).is_dir()


def test_result_dir_changed_setting_stops(settings):
    folder = settings.data_dir / "runs" / "e02-top-k-9"
    folder.mkdir(parents=True)
    (folder / "setting.toml").write_text("[retrieval]\ntop_k = 4\n", encoding="utf-8")
    with pytest.raises(ValueError, match="새 번호"):
        result_dir(options(openai=True), settings, NOW)
