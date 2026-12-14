import errno
import os
from pathlib import Path
from unittest.mock import Mock

import pytest

from core.services import script_catalog
from core.services.script_catalog import ScriptCatalog
from tests.fakes import CatalogStore, script_source


def test_snapshot_hash_uses_sorted_names_and_bytes(
    tmp_path: Path, catalog_store: CatalogStore, monkeypatch: pytest.MonkeyPatch
) -> None:
    included = [tmp_path / "z.py", tmp_path / "a.py"]
    for path in included:
        path.write_bytes(b"before")
    for name in ("_private.py", "base_helper.py", "notes.txt"):
        (tmp_path / name).touch()
    (tmp_path / "dir.py").mkdir()
    (tmp_path / "dir.py" / "nested.py").touch()

    catalog = ScriptCatalog(tmp_path, catalog_store.as_repository())
    before, candidates = catalog._read_snapshot()
    assert [item.path.name for item in candidates] == ["a.py", "z.py"]
    path = included[0]
    original_listdir = os.listdir
    monkeypatch.setattr(os, "listdir", lambda directory: list(reversed(original_listdir(directory))))
    os.utime(path, ns=(1, 2))
    (tmp_path / "base_helper.py").write_bytes(b"ignored")
    assert catalog._read_snapshot()[0] == before
    path.write_bytes(b"after!")
    os.utime(path, ns=(1, 2))
    modified = catalog._read_snapshot()[0]
    assert modified != before
    path.rename(tmp_path / "renamed.py")
    assert catalog._read_snapshot()[0] != modified


async def test_empty_catalog_persists_state_and_does_not_rewrite(tmp_path: Path, catalog_store: CatalogStore) -> None:
    catalog = ScriptCatalog(tmp_path, catalog_store.as_repository())
    assert await catalog.list_scripts() == []
    assert catalog_store.snapshot_hash == catalog._read_snapshot()[0]
    assert catalog_store.events == ["begin", "lock", "all", "save", "list_active", "commit"]
    catalog_store.events.clear()
    assert await ScriptCatalog(tmp_path, catalog_store.as_repository()).list_scripts() == []
    assert catalog_store.events == ["begin", "lock", "list_active", "commit"]


async def test_catalog_reconciles_versions_and_renames(
    tmp_path: Path, catalog_store: CatalogStore, monkeypatch: pytest.MonkeyPatch
) -> None:
    original_path = tmp_path / "original.py"
    original = script_source("v1")
    changed = script_source("v2")
    original_path.write_text(original)
    catalog = ScriptCatalog(tmp_path, catalog_store.as_repository())
    (first,) = await catalog.list_scripts()
    created_at = first.created_at
    assert (first.script_name, first.script_description, first.version) == ("v1", None, "1")
    assert catalog_store.events == ["begin", "lock", "all", "create", "save", "list_active", "commit"]

    catalog_store.events.clear()
    with monkeypatch.context() as patch:
        loader = Mock(side_effect=AssertionError("Unchanged files must not be imported"))
        patch.setattr(script_catalog, "load_script_source", loader)
        os.utime(original_path, ns=(1, 2))
        assert await ScriptCatalog(tmp_path, catalog_store.as_repository()).list_scripts() == [first]
        assert catalog_store.events == ["begin", "lock", "list_active", "commit"]
        loader.assert_not_called()

    original_path.write_text(changed)
    os.utime(original_path, ns=(1, 2))
    (modified,) = await catalog.list_scripts()
    assert (modified.id, modified.created_at, modified.script_name, modified.version) == (
        first.id,
        created_at,
        "v2",
        "2",
    )

    renamed_path = tmp_path / "renamed.py"
    original_path.rename(renamed_path)
    (renamed,) = await catalog.list_scripts()
    deleted = catalog_store.rows[first.id]
    assert deleted.is_deleted and deleted.deleted_at is not None
    assert deleted.deleted_at.utcoffset() is not None
    assert (renamed.script_file_name, renamed.version) == ("renamed.py", "1")
    assert renamed.id != first.id
    assert await catalog.find_script(first.id) is None

    renamed_path.rename(original_path)
    (restored,) = await catalog.list_scripts()
    assert (restored.id, restored.created_at, restored.version) == (first.id, created_at, "2")
    assert not restored.is_deleted and restored.deleted_at is None

    original_path.write_text(original)
    original_path.rename(renamed_path)
    (updated_target,) = await catalog.list_scripts()
    assert (updated_target.id, updated_target.version, updated_target.script_name) == (renamed.id, "2", "v1")
    assert not updated_target.is_deleted and updated_target.deleted_at is None

    original_path.write_text(original)
    restored, _ = await catalog.list_scripts()
    assert (restored.id, restored.created_at, restored.version) == (first.id, created_at, "3")


async def test_candidate_without_local_class_is_hashed_and_removes_row(
    tmp_path: Path, catalog_store: CatalogStore
) -> None:
    path = tmp_path / "script.py"
    path.write_text(script_source(None))
    catalog = ScriptCatalog(tmp_path, catalog_store.as_repository())
    (first,) = await catalog.list_scripts()
    assert first.script_name is None
    content_hash = first.content_hash
    path.write_text(
        "from .script_1 import Script1\nfrom .base_script import BaseScript\nclass Abstract(BaseScript): pass"
    )

    assert await catalog.list_scripts() == []
    assert catalog_store.snapshot_hash == catalog._read_snapshot()[0]
    assert catalog_store.rows[first.id].content_hash == content_hash
    assert catalog_store.rows[first.id].version == "1"
    assert catalog_store.rows[first.id].is_deleted


@pytest.mark.parametrize("failure", ["commit", "race", "import", "constructor", "directory", "file"])
async def test_atomic_rollback_and_retry(
    tmp_path: Path, catalog_store: CatalogStore, monkeypatch: pytest.MonkeyPatch, failure: str
) -> None:
    directory = tmp_path / "catalog-rollback"
    directory.mkdir()
    original = directory / "a.py"
    original.write_text(script_source("before"))
    catalog = ScriptCatalog(directory, catalog_store.as_repository())
    (first,) = await catalog.list_scripts()
    saved = first.model_dump()
    prior_hash = catalog_store.snapshot_hash
    original.write_text(script_source("after"))
    broken = directory / "z.py"
    with monkeypatch.context() as patch:
        if failure == "commit":
            catalog_store.fail_commit = True
        elif failure == "race":

            def load_and_change(path: Path, source: bytes):
                broken.touch()
                return load_script(path, source)

            load_script = script_catalog.load_script_source
            patch.setattr(script_catalog, "load_script_source", load_and_change)
        elif failure == "import":
            broken.write_text("import definitely_missing_catalog_test_module")
        elif failure == "constructor":
            broken.write_text(script_source("bad").replace("super().__init__('bad', None)", "raise ValueError()"))
        elif failure == "file":

            def fail_read(filename: str, mode: str, **kwargs: object) -> None:
                raise PermissionError(filename)

            patch.setattr(script_catalog, "open", fail_read, raising=False)
        else:
            directory.rename(tmp_path / "moved")

        with pytest.raises(RuntimeError, match="synchronization failed"):
            await catalog.list_scripts()
    assert catalog_store.events[-1] == "rollback"
    assert catalog_store.snapshot_hash == prior_hash
    assert [entry.model_dump() for entry in catalog_store.rows.values()] == [saved]

    catalog_store.fail_commit = False
    if failure == "directory":
        (tmp_path / "moved").rename(directory)
    broken.unlink(missing_ok=True)
    (retried,) = await catalog.list_scripts()
    assert (retried.id, retried.version, retried.script_name) == (first.id, "2", "after")


async def test_symlink_swap_before_open_aborts_and_next_snapshot_excludes_it(
    tmp_path: Path, catalog_store: CatalogStore, monkeypatch: pytest.MonkeyPatch
) -> None:
    directory = tmp_path / "scripts"
    directory.mkdir()
    path = directory / "report.v2.py"
    path.write_text(script_source("initial"))
    target = tmp_path / "external.py"
    target.write_text("raise AssertionError('External target must not be loaded')")
    catalog = ScriptCatalog(directory, catalog_store.as_repository())
    (initial,) = await catalog.list_scripts()
    prior_hash = catalog_store.snapshot_hash

    original_open = os.open

    def swap_on_open(name: str | Path, flags: int, *, dir_fd: int | None = None) -> int:
        if name == path.name and dir_fd is not None:
            path.unlink()
            path.symlink_to(target)
        return original_open(name, flags, dir_fd=dir_fd)

    with monkeypatch.context() as patch:
        patch.setattr(os, "open", swap_on_open)
        with pytest.raises(RuntimeError, match="synchronization failed") as caught:
            await catalog.list_scripts()

    cause = caught.value.__cause__
    assert isinstance(cause, OSError) and cause.errno == errno.ELOOP
    assert catalog_store.snapshot_hash == prior_hash
    assert not catalog_store.rows[initial.id].is_deleted
    assert await catalog.find_script(initial.id) is None
    assert catalog_store.rows[initial.id].is_deleted
