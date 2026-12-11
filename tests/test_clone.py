"""CLONE-001 y el aviso del wizard al copiar un sitio."""

from __future__ import annotations

from pathlib import Path

from isot.paths import tool_root
from isot.rules.evaluate import evaluate
from isot.wizard import site_preview

from tests.conftest import seed_mini_repo, write_yaml


def test_demo_and_mini_repo_have_no_clone_findings(tmp_path: Path) -> None:
    demo = [item for item in evaluate(tool_root() / "examples" / "demo-repo") if item.id == "CLONE-001"]
    assert demo == []
    mini = [item for item in evaluate(seed_mini_repo(tmp_path / "inv")) if item.id == "CLONE-001"]
    assert mini == []


def test_inherited_group_and_hostname_prefix(tmp_path: Path) -> None:
    root = seed_mini_repo(tmp_path / "inv")
    write_yaml(root / "sites" / "site-a" / "clone.yaml", {"cloned_from": "edge1"})
    write_yaml(
        root / "sites" / "site-a" / "groups.yaml",
        {"groups": ["edge1_bm", "site-a"], "repo": "edge1-infra", "hostname_prefix": "EDGE1"},
    )
    messages = [item.message for item in evaluate(root) if item.id == "CLONE-001" and item.site == "site-a"]
    assert any("edge1_bm" in message for message in messages)
    assert any("edge1-infra" in message for message in messages)
    assert any("EDGE1" in message for message in messages)
    # El enlace DCI de site-a hacia site-b no es un resto de clon.
    assert not any("site-b" in message for message in messages)


def test_wizard_warns_when_copying_another_site() -> None:
    repo = tool_root() / "examples" / "demo-repo"
    copied = site_preview(repo, {"id": "norte", "name": "NORTE", "template_site": "site1", "clusters": []})
    assert any("copiado desde site1" in item for item in copied["warnings"])
    fresh = site_preview(repo, {"id": "norte", "name": "NORTE", "template_site": "plantilla:edge", "clusters": []})
    assert not any("EDGE_SVC" in item for item in fresh["warnings"])
    assert not any("copiado desde" in item for item in fresh["warnings"])
