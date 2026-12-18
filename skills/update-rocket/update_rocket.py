#!/usr/bin/env python3
"""Sync the vendored ggml-rocket and rocket-userspace sources with upstream."""

from __future__ import annotations

import argparse
import re
import shutil
import subprocess
import sys
import tarfile
import tempfile
import urllib.request
from pathlib import Path

GGML_REPO = "gregordinary/ggml-rocket"
RU_REPO = "gregordinary/rocket-userspace"

GGML_FILES = [
    "LICENSE",
    "THIRD_PARTY_NOTICES",
    "ggml-rocket.cpp",
    "ggml-rocket.h",
    "rocket_raii.h",
]
RU_DIRS = ["include", "src"]


def resolve_commit(repo: str, ref: str) -> str:
    if re.fullmatch(r"[0-9a-f]{40}", ref):
        return ref
    url = f"https://github.com/{repo}.git"
    proc = subprocess.run(
        ["git", "ls-remote", url, ref, f"{ref}^{{}}"],
        check=True,
        text=True,
        capture_output=True,
    )
    candidates = {}
    for line in proc.stdout.splitlines():
        sha, name = line.split("\t", 1)
        candidates[name] = sha
    for name in (f"{ref}^{{}}", ref, f"refs/heads/{ref}", f"refs/tags/{ref}"):
        if name in candidates:
            return candidates[name]
    raise SystemExit(f"cannot resolve {repo} ref {ref!r}")


def download_tarball(repo: str, commit: str, dest: Path) -> Path:
    dest.mkdir(parents=True)
    url = f"https://codeload.github.com/{repo}/tar.gz/{commit}"
    archive = dest / "src.tar.gz"
    with urllib.request.urlopen(url, timeout=120) as response, open(archive, "wb") as f:
        shutil.copyfileobj(response, f)
    out = dest / "tree"
    out.mkdir()
    with tarfile.open(archive, "r:gz") as tf:
        for member in tf.getmembers():
            parts = Path(member.name).parts[1:]
            if not parts:
                continue
            target = out.joinpath(*parts)
            if not target.resolve().is_relative_to(out.resolve()):
                raise SystemExit(f"unsafe tar member: {member.name}")
            if member.isdir():
                target.mkdir(parents=True, exist_ok=True)
            elif member.isfile():
                target.parent.mkdir(parents=True, exist_ok=True)
                src = tf.extractfile(member)
                if src is None:
                    raise SystemExit(f"cannot read tar member: {member.name}")
                with open(target, "wb") as f:
                    shutil.copyfileobj(src, f)
                target.chmod(member.mode & 0o777)
    return out


def read_pinned_hashes(readme: str) -> tuple[str, str]:
    ggml = re.search(r"`ggml-rocket`.*?at commit\s*`([0-9a-f]{40})`", readme, re.S)
    ru = re.search(r"`rocket-userspace`.*?at commit\s*`([0-9a-f]{40})`", readme, re.S)
    if not ggml or not ru:
        raise SystemExit("cannot find pinned commits in ggml/src/ggml-rocket/README.md")
    return ggml.group(1), ru.group(1)


def upstream_sources(upstream_cmake: str) -> list[str]:
    lines = upstream_cmake.splitlines()
    start = next((i for i, line in enumerate(lines) if line.startswith("set(ROCKETNPU_SOURCES")), None)
    if start is None:
        raise SystemExit("cannot find ROCKETNPU_SOURCES in upstream rocket-userspace CMakeLists.txt")
    sources = []
    for line in lines[start + 1:]:
        body = line.split("#", 1)[0]
        sources.extend(re.findall(r"src/[\w.-]+\.c", body))
        if ")" in body:
            break
    else:
        raise SystemExit("unterminated ROCKETNPU_SOURCES in upstream rocket-userspace CMakeLists.txt")
    if "src/rocket_npu.c" not in sources:
        sources.append("src/rocket_npu.c")
    return sources


def update_source_list(cmake_path: Path, sources: list[str], src_dir: Path) -> None:
    all_src = sorted(f"src/{p.name}" for p in src_dir.glob("*.c"))
    missing = [s for s in all_src if s not in sources]
    unknown = [s for s in sources if s not in all_src]
    if missing or unknown:
        raise SystemExit(
            "upstream rocket-userspace source list does not match vendored src/*.c; "
            f"missing={missing} unknown={unknown}. Update ggml/src/ggml-rocket/CMakeLists.txt by hand."
        )

    text = cmake_path.read_text()
    block = "set(ROCKETNPU_SOURCES\n" + "\n".join(
        f"    ${{ROCKETNPU_DIR}}/{s}" for s in sources
    ) + "\n)"
    new_text, count = re.subn(
        r"set\(ROCKETNPU_SOURCES\n.*?\n\)", lambda _: block, text, count=1, flags=re.S
    )
    if count != 1:
        raise SystemExit(f"cannot find ROCKETNPU_SOURCES block in {cmake_path}")
    cmake_path.write_text(new_text)


def update_pins(cmake_path: Path, readme_path: Path, ggml_commit: str, ru_commit: str) -> None:
    cmake = cmake_path.read_text()
    cmake = re.sub(
        r"(https://github\.com/gregordinary/ggml-rocket\s+\(MIT, commit )[0-9a-f]+",
        rf"\g<1>{ggml_commit[:12]}",
        cmake,
    )
    cmake = re.sub(
        r"(https://github\.com/gregordinary/rocket-userspace\s+\(MIT, commit )[0-9a-f]+",
        rf"\g<1>{ru_commit[:12]}",
        cmake,
    )
    cmake_path.write_text(cmake)

    readme = readme_path.read_text()
    readme = re.sub(
        r"(`ggml-rocket`.*?at commit\s*`)[0-9a-f]{40}(`)",
        rf"\g<1>{ggml_commit}\g<2>",
        readme,
        flags=re.S,
    )
    readme = re.sub(
        r"(`rocket-userspace`.*?at commit\s*`)[0-9a-f]{40}(`)",
        rf"\g<1>{ru_commit}\g<2>",
        readme,
        flags=re.S,
    )
    readme_path.write_text(readme)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--ggml-rocket-ref", default="main", help="ggml-rocket branch, tag or commit")
    parser.add_argument("--rocket-userspace-ref", default="main", help="rocket-userspace branch, tag or commit")
    args = parser.parse_args()

    root = Path(subprocess.check_output(
        ["git", "rev-parse", "--show-toplevel"], text=True, cwd=Path.cwd()
    ).strip())
    vendor = root / "ggml/src/ggml-rocket"
    readme_path = vendor / "README.md"
    cmake_path = vendor / "CMakeLists.txt"
    ru_dir = vendor / "rocket-userspace"

    if subprocess.check_output(
        ["git", "status", "--porcelain", "--", "ggml/src/ggml-rocket"], text=True, cwd=root
    ).strip():
        raise SystemExit("ggml/src/ggml-rocket has uncommitted changes; commit or stash them first")

    old_ggml, old_ru = read_pinned_hashes(readme_path.read_text())
    new_ggml = resolve_commit(GGML_REPO, args.ggml_rocket_ref)
    new_ru = resolve_commit(RU_REPO, args.rocket_userspace_ref)

    print(f"ggml-rocket:       {old_ggml} -> {new_ggml}")
    print(f"rocket-userspace:  {old_ru} -> {new_ru}")

    with tempfile.TemporaryDirectory(prefix="update-rocket-") as td:
        tmp = Path(td)
        ggml_tree = download_tarball(GGML_REPO, new_ggml, tmp / "ggml")
        ru_tree = download_tarball(RU_REPO, new_ru, tmp / "ru")

        for name in GGML_FILES:
            src = ggml_tree / name
            if not src.is_file():
                raise SystemExit(f"missing upstream ggml-rocket file: {name}")
            shutil.copy2(src, vendor / name)

        ru_out = ru_dir
        ru_out.mkdir(exist_ok=True)
        shutil.copy2(ru_tree / "LICENSE", ru_out / "LICENSE")
        for name in RU_DIRS:
            src = ru_tree / name
            if not src.is_dir():
                raise SystemExit(f"missing upstream rocket-userspace directory: {name}")
            dst = ru_out / name
            if dst.exists():
                shutil.rmtree(dst)
            shutil.copytree(src, dst)

        sources = upstream_sources((ru_tree / "CMakeLists.txt").read_text())
        update_source_list(cmake_path, sources, ru_out / "src")

    update_pins(cmake_path, readme_path, new_ggml, new_ru)
    print("updated ggml/src/ggml-rocket")
    return 0


if __name__ == "__main__":
    sys.exit(main())
