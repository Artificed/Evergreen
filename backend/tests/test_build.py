import os
import zipfile
from pathlib import Path

from build import copy_code, write_zip


def write_tree(directory: Path, names: list[str]) -> None:
    for name in names:
        file = directory / name
        file.parent.mkdir(parents=True, exist_ok=True)
        file.write_text(name)
        os.utime(file, (len(name), len(name) * 1_000_000_000))


def test_same_files_always_make_the_same_zip(tmp_path: Path) -> None:
    write_tree(tmp_path / "first", ["a.py", "package/b.py"])
    write_tree(tmp_path / "second", ["package/b.py", "a.py"])

    write_zip(tmp_path / "first", tmp_path / "first.zip")
    write_zip(tmp_path / "second", tmp_path / "second.zip")

    assert (tmp_path / "first.zip").read_bytes() == (tmp_path / "second.zip").read_bytes()
    assert zipfile.ZipFile(tmp_path / "first.zip").namelist() == ["a.py", "package/b.py"]


def test_the_other_functions_come_without_the_api(tmp_path: Path) -> None:
    copy_code(tmp_path, "api")

    assert (tmp_path / "evergreen" / "webhook" / "handler.py").is_file()
    assert not (tmp_path / "evergreen" / "api").exists()
