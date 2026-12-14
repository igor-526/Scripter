import os
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from dataclasses import dataclass
from functools import partial
from hashlib import sha256
from pathlib import Path
from stat import S_ISREG
from uuid import UUID

from starlette.concurrency import run_in_threadpool

from core.entities import Script
from core.protocols.repositories import ScriptsRepositoryProtocol
from repositories.script_loader import load_script_source


@dataclass(frozen=True)
class Candidate:
    path: Path
    source: bytes
    content_hash: str


class ScriptCatalog:
    def __init__(self, directory: Path, repository: ScriptsRepositoryProtocol) -> None:
        self.directory = directory
        self.repository = repository

    async def list_scripts(self) -> list[Script]:
        async with self._synchronized():
            return await self.repository.list_active()

    async def find_script(self, script_id: UUID) -> Script | None:
        async with self._synchronized():
            return await self.repository.get_active(script_id)

    @asynccontextmanager
    async def _synchronized(self) -> AsyncIterator[None]:
        try:
            async with self.repository.transaction():
                await self._sync()
                yield
        except Exception as exc:
            raise RuntimeError("Script catalog synchronization failed") from exc

    async def _sync(self) -> None:
        previous_hash = await self.repository.lock_snapshot()
        snapshot_hash, candidates = await run_in_threadpool(self._read_snapshot)
        if previous_hash == snapshot_hash:
            return

        remaining = {script.script_file_name: script for script in await self.repository.get_all()}
        for candidate in candidates:
            name = candidate.path.name
            script = remaining.get(name)
            if script is not None and script.content_hash == candidate.content_hash:
                if script.is_deleted:
                    await self.repository.restore(script.id)
                remaining.pop(name)
                continue

            instance = await run_in_threadpool(load_script_source, candidate.path, candidate.source)
            if instance is None:
                continue

            if script is None:
                await self.repository.create(
                    Script(
                        script_file_name=name,
                        script_name=instance.script_name,
                        script_description=instance.description,
                        version="1",
                        content_hash=candidate.content_hash,
                    )
                )
            else:
                remaining.pop(name)
                script.script_name = instance.script_name
                script.script_description = instance.description
                script.version = str(int(script.version) + 1)
                script.content_hash = candidate.content_hash
                await self.repository.update(script)
                if script.is_deleted:
                    await self.repository.restore(script.id)

        for script in remaining.values():
            if not script.is_deleted:
                await self.repository.soft_delete(script.id)

        verified_hash, _ = await run_in_threadpool(self._read_snapshot)
        if verified_hash != snapshot_hash:
            raise RuntimeError("Script files changed during synchronization")
        await self.repository.save_snapshot(snapshot_hash)

    def _read_snapshot(self) -> tuple[str, list[Candidate]]:
        snapshot_hash = sha256()
        candidates = []
        directory_fd = os.open(self.directory, os.O_RDONLY | os.O_DIRECTORY)
        try:
            for filename in sorted(os.listdir(directory_fd)):
                path = self.directory / filename
                if path.suffix != ".py" or filename.startswith(("base_", "_")):
                    continue
                initial = os.stat(filename, dir_fd=directory_fd, follow_symlinks=False)
                if not S_ISREG(initial.st_mode):
                    continue
                source = self._read_source(directory_fd, filename, initial)
                name = filename.encode("utf-8", errors="surrogateescape")
                content_hash = sha256(source)
                snapshot_hash.update(len(name).to_bytes(8, "big"))
                snapshot_hash.update(name)
                snapshot_hash.update(content_hash.digest())
                candidates.append(Candidate(path, source, content_hash.hexdigest()))
            if not os.path.samestat(os.fstat(directory_fd), self.directory.stat()):
                raise RuntimeError("Scripts directory replaced during synchronization")
        finally:
            os.close(directory_fd)
        return snapshot_hash.hexdigest(), candidates

    @staticmethod
    def _read_source(directory_fd: int, filename: str, initial: os.stat_result) -> bytes:
        opener = partial(ScriptCatalog._open_candidate, directory_fd=directory_fd)
        fingerprint = ScriptCatalog._file_fingerprint(initial)
        with open(filename, "rb", opener=opener) as script_file:
            if ScriptCatalog._file_fingerprint(os.fstat(script_file.fileno())) != fingerprint:
                raise RuntimeError("Script file replaced before reading")
            source = script_file.read()
            current = os.stat(filename, dir_fd=directory_fd, follow_symlinks=False)
            if ScriptCatalog._file_fingerprint(current) != fingerprint:
                raise RuntimeError("Script file changed during reading")
        return source

    @staticmethod
    def _open_candidate(name: str, flags: int, *, directory_fd: int) -> int:
        return os.open(name, flags | os.O_NOFOLLOW | os.O_NONBLOCK, dir_fd=directory_fd)

    @staticmethod
    def _file_fingerprint(info: os.stat_result) -> tuple[int, ...]:
        return info.st_dev, info.st_ino, info.st_mode, info.st_size, info.st_mtime_ns, info.st_ctime_ns
