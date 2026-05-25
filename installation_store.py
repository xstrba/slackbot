import logging
from typing import Optional
from sqlalchemy import select, delete
from slack_sdk.oauth.installation_store.async_installation_store import AsyncInstallationStore
from slack_sdk.oauth.installation_store import Bot, Installation

from database import AsyncSessionLocal
from models import SlackInstallation

logger = logging.getLogger(__name__)

class SQLAlchemyAsyncInstallationStore(AsyncInstallationStore):
    def __init__(self):
        super().__init__()

    async def async_save(self, installation: Installation) -> None:
        """Saves a Slack workspace installation to the database."""
        async with AsyncSessionLocal() as session:
            try:
                stmt = select(SlackInstallation).where(
                    SlackInstallation.enterprise_id == installation.enterprise_id,
                    SlackInstallation.team_id == installation.team_id
                )
                result = await session.execute(stmt)
                db_inst = result.scalar_one_or_none()
                
                if not db_inst:
                    db_inst = SlackInstallation(
                        enterprise_id=installation.enterprise_id,
                        team_id=installation.team_id
                    )
                    session.add(db_inst)
                    
                db_inst.bot_token = installation.bot_token
                db_inst.bot_id = installation.bot_id
                db_inst.bot_user_id = installation.bot_user_id
                db_inst.bot_scopes = ",".join(installation.bot_scopes) if installation.bot_scopes else None
                db_inst.user_id = installation.user_id
                db_inst.is_enterprise_install = installation.is_enterprise_install
                
                await session.commit()
                logger.info(f"Saved installation for workspace team_id: {installation.team_id}")
            except Exception as e:
                await session.rollback()
                logger.error(f"Failed to save installation for workspace team_id {installation.team_id}: {e}", exc_info=True)
                raise e

    async def async_find_bot(
        self,
        *,
        enterprise_id: Optional[str],
        team_id: Optional[str],
        is_enterprise_install: Optional[bool] = None
    ) -> Optional[Bot]:
        """Finds bot installation information for a workspace."""
        async with AsyncSessionLocal() as session:
            try:
                stmt = select(SlackInstallation).where(
                    SlackInstallation.enterprise_id == enterprise_id,
                    SlackInstallation.team_id == team_id
                )
                result = await session.execute(stmt)
                db_inst = result.scalar_one_or_none()
                
                if db_inst:
                    return Bot(
                        app_id=None,
                        enterprise_id=db_inst.enterprise_id,
                        team_id=db_inst.team_id,
                        bot_token=db_inst.bot_token,
                        bot_id=db_inst.bot_id,
                        bot_user_id=db_inst.bot_user_id,
                        bot_scopes=db_inst.bot_scopes.split(",") if db_inst.bot_scopes else [],
                        is_enterprise_install=db_inst.is_enterprise_install,
                        installed_at=db_inst.installed_at.timestamp()
                    )
                return None
            except Exception as e:
                logger.error(f"Error finding bot for team_id {team_id}: {e}", exc_info=True)
                return None

    async def async_find_installation(
        self,
        *,
        enterprise_id: Optional[str],
        team_id: Optional[str],
        user_id: Optional[str] = None,
        is_enterprise_install: Optional[bool] = None
    ) -> Optional[Installation]:
        """Finds the full installation information for a workspace."""
        async with AsyncSessionLocal() as session:
            try:
                stmt = select(SlackInstallation).where(
                    SlackInstallation.enterprise_id == enterprise_id,
                    SlackInstallation.team_id == team_id
                )
                result = await session.execute(stmt)
                db_inst = result.scalar_one_or_none()
                
                if db_inst:
                    return Installation(
                        app_id=None,
                        enterprise_id=db_inst.enterprise_id,
                        team_id=db_inst.team_id,
                        bot_token=db_inst.bot_token,
                        bot_id=db_inst.bot_id,
                        bot_user_id=db_inst.bot_user_id,
                        bot_scopes=db_inst.bot_scopes.split(",") if db_inst.bot_scopes else [],
                        user_id=db_inst.user_id,
                        is_enterprise_install=db_inst.is_enterprise_install,
                        installed_at=db_inst.installed_at.timestamp()
                    )
                return None
            except Exception as e:
                logger.error(f"Error finding installation for team_id {team_id}: {e}", exc_info=True)
                return None

    async def async_delete_bot(self, *, enterprise_id: Optional[str], team_id: Optional[str]) -> None:
        """Deletes bot information for a workspace."""
        async with AsyncSessionLocal() as session:
            try:
                stmt = delete(SlackInstallation).where(
                    SlackInstallation.enterprise_id == enterprise_id,
                    SlackInstallation.team_id == team_id
                )
                await session.execute(stmt)
                await session.commit()
                logger.info(f"Deleted bot installation for team_id: {team_id}")
            except Exception as e:
                await session.rollback()
                logger.error(f"Error deleting bot for team_id {team_id}: {e}", exc_info=True)

    async def async_delete_installation(
        self,
        *,
        enterprise_id: Optional[str],
        team_id: Optional[str],
        user_id: Optional[str] = None
    ) -> None:
        """Deletes installation information for a workspace."""
        await self.async_delete_bot(enterprise_id=enterprise_id, team_id=team_id)
