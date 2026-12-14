from collections.abc import AsyncIterator

from core.protocols.repositories import ScriptsRepositoryProtocol
from repositories import ScriptsRepository
from utils.database import SessionFactory


async def get_scripts_repository() -> AsyncIterator[ScriptsRepositoryProtocol]:
    async with SessionFactory() as session:
        yield ScriptsRepository(session=session)
