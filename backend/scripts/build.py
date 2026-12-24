import compileall
import re
import shutil
import subprocess
import tempfile
import zipfile
from hashlib import sha256
from pathlib import Path
from py_compile import PycInvalidationMode

from write_openapi import write_openapi

BACKEND = Path(__file__).resolve().parent.parent
DIST = BACKEND.parent / "dist"
LAMBDA_PLATFORM = "aarch64-manylinux_2_34"
OLDEST_ZIP_DATE = (1980, 1, 1, 0, 0, 0)


def export(*options: str) -> str:
    command = ["uv", "export", "--frozen", "--no-header", "--no-annotate", "--quiet", *options]
    return subprocess.run(command, cwd=BACKEND, check=True, capture_output=True, text=True).stdout


def requirements(*options: str) -> set[str]:
    exported = export("--no-emit-project", *options).strip()
    return set(re.split(r"\n(?=\S)", exported))


def install(wanted: set[str], directory: Path) -> None:
    directory.mkdir(parents=True)
    with tempfile.NamedTemporaryFile("w", suffix=".txt") as file:
        file.write("\n".join(sorted(wanted)))
        file.flush()
        command = [
            *("uv", "pip", "install", "--quiet", "--no-deps", "--require-hashes"),
            *("--only-binary", ":all:", "--no-installer-metadata", "--no-compile-bytecode"),
            *("--python-version", "3.14", "--python-platform", LAMBDA_PLATFORM),
            *("--target", str(directory), "--requirements", file.name),
        ]
        subprocess.run(command, check=True)


def copy_code(directory: Path, *left_out: str) -> None:
    shutil.copytree(
        BACKEND / "src" / "evergreen",
        directory / "evergreen",
        ignore=shutil.ignore_patterns("__pycache__", *left_out),
    )


def compile_for(root: str, directory: Path) -> None:
    compiled = compileall.compile_dir(
        directory,
        quiet=1,
        stripdir=str(directory),
        prependdir=root,
        invalidation_mode=PycInvalidationMode.UNCHECKED_HASH,
    )
    if not compiled:
        raise RuntimeError(f"could not compile {directory}")


def write_zip(directory: Path, target: Path) -> None:
    with zipfile.ZipFile(target, "w") as archive:
        for file in sorted(path for path in directory.rglob("*") if path.is_file()):
            entry = zipfile.ZipInfo(str(file.relative_to(directory)), OLDEST_ZIP_DATE)
            entry.compress_type = zipfile.ZIP_DEFLATED
            entry.external_attr = 0o644 << 16
            archive.writestr(entry, file.read_bytes())


def main() -> None:
    shutil.rmtree(DIST, ignore_errors=True)
    DIST.mkdir()
    shared = requirements("--no-default-groups")
    api_only = requirements("--only-group", "api") - shared

    with tempfile.TemporaryDirectory() as temporary:
        libraries = Path(temporary) / "libraries"
        install(shared, libraries / "python")
        compile_for("/opt", libraries)
        write_zip(libraries, DIST / "libraries.zip")

        api = Path(temporary) / "api"
        install(api_only, api)
        copy_code(api)
        compile_for("/var/task", api)
        write_zip(api, DIST / "api.zip")

        functions = Path(temporary) / "functions"
        copy_code(functions, "api")
        compile_for("/var/task", functions)
        write_zip(functions, DIST / "functions.zip")

        load_test = Path(temporary) / "load-test"
        copy_code(load_test, "api")
        for name in ("load_customers.py", "fake_stripe_api.py"):
            shutil.copy(BACKEND.parent / "tests/load" / name, load_test / name)
        compile_for("/var/task", load_test)
        write_zip(load_test, DIST / "load-test.zip")

    write_openapi()
    (DIST / "sbom.json").write_text(export("--no-dev", "--format", "cyclonedx1.5"))

    for file in sorted(DIST.iterdir()):
        digest = sha256(file.read_bytes()).hexdigest()
        print(f"{digest[:16]}  {file.stat().st_size / 1_000_000:6.2f} MB  {file.name}")


if __name__ == "__main__":
    main()
