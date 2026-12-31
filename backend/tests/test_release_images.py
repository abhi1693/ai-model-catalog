"""Exercise the local release build without publishing images or contacting GitHub."""

import os
import subprocess
from pathlib import Path

import pytest

SCRIPT = Path(__file__).resolve().parents[2] / "scripts/build-release.sh"
TAG = "v0.0.1"
COMMIT = "a" * 40


def build(
    work: Path, tag: str, published: str, *, annotated: bool = False
) -> list[str]:
    refs = f"{COMMIT}\trefs/tags/{TAG}"
    if annotated:
        refs = f"{'b' * 40}\trefs/tags/{TAG}\n" + refs + "^{}"
    for name, body in {
        "gh": 'printf "%s\\n" "$PUBLISHED"',
        "git": 'printf "%s\\n" "$REFS"',
        "docker": 'echo "$*" >> images',
    }.items():
        tool = work / name
        tool.write_text("#!/bin/sh\n" + body + "\n")
        tool.chmod(0o755)
    subprocess.run(
        ["bash", str(SCRIPT), tag],
        cwd=work,
        env={
            **os.environ,
            "PATH": f"{work}:{os.environ['PATH']}",
            "PUBLISHED": published,
            "REFS": refs,
        },
        check=True,
    )
    return (work / "images").read_text().splitlines()


@pytest.mark.parametrize("annotated", [False, True])
def test_release_images_use_one_immutable_revision(
    tmp_path: Path, annotated: bool
) -> None:
    builds = build(tmp_path, TAG, TAG, annotated=annotated)
    assert len(builds) == 3
    for service, subdir in (("api", ":backend"), ("web", ":frontend"), ("docs", "")):
        image = next(b for b in builds if f"ai-model-catalog-{service}:{TAG}" in b)
        assert "--target production" in image
        assert f"org.opencontainers.image.revision={COMMIT}" in image
        assert image.endswith(f"ai-model-catalog.git#{COMMIT}{subdir}")
    assert f"CATALOG_RELEASE={TAG}" in builds[0]


@pytest.mark.parametrize(
    "tag,published", [("master", "master"), (TAG, ""), (TAG, "v0.0.2")]
)
def test_branch_or_unpublished_tag_never_builds_images(
    tmp_path: Path, tag: str, published: str
) -> None:
    with pytest.raises(subprocess.CalledProcessError):
        build(tmp_path, tag, published)
    assert not (tmp_path / "images").exists()
