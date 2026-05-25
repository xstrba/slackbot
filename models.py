import datetime
from sqlalchemy import Column, Integer, String, DateTime, Index, UniqueConstraint, Boolean
from database import Base

class Subscription(Base):
    __tablename__ = "subscriptions"
    
    id = Column(Integer, primary_key=True, autoincrement=True)
    slack_channel_id = Column(String, nullable=False)
    github_repo_full_name = Column(String, nullable=False)
    team_id = Column(String, nullable=True, index=True)
    enterprise_id = Column(String, nullable=True, index=True)
    created_at = Column(DateTime, default=datetime.datetime.utcnow)


# Explicit index creation matching AGENTS.md instructions
Index("idx_subscriptions_repo", Subscription.github_repo_full_name)


class PRThread(Base):
    __tablename__ = "pr_threads"
    
    id = Column(Integer, primary_key=True, autoincrement=True)
    github_pr_id = Column(String, nullable=False)
    slack_channel_id = Column(String, nullable=False)
    slack_thread_ts = Column(String, nullable=False)
    updated_at = Column(DateTime, default=datetime.datetime.utcnow, onupdate=datetime.datetime.utcnow)

    __table_args__ = (
        UniqueConstraint('github_pr_id', 'slack_channel_id', name='uq_pr_thread_channel'),
    )


# Explicit index creation matching AGENTS.md instructions
Index("idx_pr_threads_github_id", PRThread.github_pr_id)


class Credential(Base):
    __tablename__ = "credentials"
    
    id = Column(Integer, primary_key=True, autoincrement=True)
    slack_user_id = Column(String, nullable=False, unique=True, index=True)
    github_access_token = Column(String, nullable=False)
    github_username = Column(String, nullable=True, index=True)  # Populated dynamically on authorization
    created_at = Column(DateTime, default=datetime.datetime.utcnow)


class SlackInstallation(Base):
    __tablename__ = "slack_installations"
    
    id = Column(Integer, primary_key=True, autoincrement=True)
    enterprise_id = Column(String, nullable=True, index=True)
    team_id = Column(String, nullable=True, index=True)
    user_id = Column(String, nullable=True)  # ID of the user who installed the app
    bot_token = Column(String, nullable=True)
    bot_id = Column(String, nullable=True)
    bot_user_id = Column(String, nullable=True)
    bot_scopes = Column(String, nullable=True)
    is_enterprise_install = Column(Boolean, default=False)
    installed_at = Column(DateTime, default=datetime.datetime.utcnow)


class UserMapping(Base):
    __tablename__ = "user_mappings"
    
    id = Column(Integer, primary_key=True, autoincrement=True)
    github_username = Column(String, nullable=False, unique=True, index=True)
    slack_user_id = Column(String, nullable=False, index=True)
    created_at = Column(DateTime, default=datetime.datetime.utcnow)



