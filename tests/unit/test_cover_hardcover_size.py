import pytest

pytestmark = pytest.mark.unit

from pathlib import Path

from manuscripta.cover.hardcover_size import hardcover_size, main

NAMED = """\
title: "A Book"
hardcover_cover:
  size: "14.336x10.417"
  pages: 254
"""


def metadata(tmp_path: Path, text: str) -> Path:
    path = tmp_path / "metadata.yaml"
    path.write_text(text, encoding="utf-8")
    return path


def test_size_for_the_page_count_it_was_named_for(tmp_path):
    assert hardcover_size(metadata(tmp_path, NAMED), 254) == "14.336x10.417"


def test_another_page_count_stops_and_names_both_counts(tmp_path):
    with pytest.raises(SystemExit) as stop:
        hardcover_size(metadata(tmp_path, NAMED), 252)
    message = str(stop.value.code)
    assert "14.336x10.417 for 254 pages" in message
    assert "the interior has 252" in message


def test_no_entry_stops_and_says_where_the_size_goes(tmp_path):
    with pytest.raises(SystemExit, match="hardcover_cover"):
        hardcover_size(metadata(tmp_path, 'title: "A Book"\n'), 254)


def test_an_empty_metadata_file_stops_like_a_missing_entry(tmp_path):
    with pytest.raises(SystemExit, match="hardcover_cover"):
        hardcover_size(metadata(tmp_path, ""), 254)


def test_an_entry_without_pages_stops(tmp_path):
    text = 'hardcover_cover:\n  size: "14.336x10.417"\n'
    with pytest.raises(SystemExit, match="hardcover_cover"):
        hardcover_size(metadata(tmp_path, text), 254)


def test_a_size_that_is_not_width_x_height_stops(tmp_path):
    text = 'hardcover_cover:\n  size: "14.336 by 10.417"\n  pages: 254\n'
    with pytest.raises(SystemExit, match="WIDTHxHEIGHT"):
        hardcover_size(metadata(tmp_path, text), 254)


def test_a_missing_metadata_file_stops(tmp_path):
    with pytest.raises(SystemExit, match="no metadata at"):
        hardcover_size(tmp_path / "metadata.yaml", 254)


def test_the_command_prints_the_size(tmp_path, capsys):
    assert main([str(metadata(tmp_path, NAMED)), "254"]) == 0
    assert capsys.readouterr().out == "14.336x10.417\n"


def test_the_command_without_two_arguments_stops_with_its_usage(tmp_path, capsys):
    with pytest.raises(SystemExit) as stop:
        main([str(metadata(tmp_path, NAMED))])
    assert stop.value.code == 2
    assert "usage" in capsys.readouterr().err
