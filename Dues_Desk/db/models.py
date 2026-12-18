"""Tables. One user owns everything; every child table starts its primary key with user_id so a user's rows sit
together on disk and the data can be sharded by user_id later without changing a query."""
import uuid
from datetime import datetime

from sqlalchemy import (JSON, BigInteger, Boolean, DateTime, ForeignKey, Index, Integer, LargeBinary, Numeric, String,Uuid, func) #type: ignore 
                         
from sqlalchemy.dialects.postgresql import JSONB    #type: ignore 
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column   #type: ignore 

Json = JSON().with_variant(JSONB(), 'postgresql')  # JSONB on PostgreSQL (indexable), plain JSON on SQLite
BigPk = BigInteger().with_variant(Integer(), 'sqlite')  # SQLite only auto-numbers INTEGER primary keys
LANGS = ('en', 'hi', 'te', 'ta', 'kn')


class Base(DeclarativeBase):
    pass


def _now():
    return datetime.utcnow()


class User(Base):
    __tablename__ = 'users'
    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    phone: Mapped[str | None] = mapped_column(String(20), unique=True, nullable=True)  # E.164, e.g. +919876543210; empty for Google/Facebook-only accounts
    name: Mapped[str] = mapped_column(String(120), default='')
    shop_name: Mapped[str] = mapped_column(String(160), default='')
    language: Mapped[str] = mapped_column(String(5), default='hi')  # en | hi | te | ta | kn
    timezone: Mapped[str] = mapped_column(String(40), default='Asia/Kolkata')
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=_now)
    last_login_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    username: Mapped[str | None] = mapped_column(String(40), nullable=True)  # lower-case, unique (see __table_args__)
    password_hash: Mapped[str | None] = mapped_column(String(255), nullable=True)  # pbkdf2_sha256$rounds$salt$hash, never the password itself
    social_id: Mapped[str | None] = mapped_column(String(80), nullable=True)  # google:<id> or facebook:<id>, unique
    languages: Mapped[str] = mapped_column(String(40), default='')  # the 1 or 2 languages picked after sign-up, e.g. "ta,hi" (first = main); empty = not picked yet
    __table_args__ = (Index('ux_users_username', 'username', unique=True), Index('ux_users_social', 'social_id', unique=True))


class AuthOtp(Base):
    """One row per OTP sent. Only a keyed hash of the code is stored, never the code."""
    __tablename__ = 'auth_otps'
    id: Mapped[int] = mapped_column(BigPk, primary_key=True, autoincrement=True)
    phone: Mapped[str] = mapped_column(String(20))
    purpose: Mapped[str] = mapped_column(String(12), default='login')  # login | signup | reset
    code_hash: Mapped[str] = mapped_column(String(64))
    ip: Mapped[str] = mapped_column(String(64), default='')
    attempts: Mapped[int] = mapped_column(Integer, default=0)
    expires_at: Mapped[datetime] = mapped_column(DateTime)
    consumed_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=_now)
    __table_args__ = (Index('ix_otp_phone_created', 'phone', 'created_at'), Index('ix_otp_ip_created', 'ip', 'created_at'))


class AuthSession(Base):
    """Login sessions. The browser keeps a random token; only its SHA-256 is stored, so a leaked table cannot log anyone in."""
    __tablename__ = 'auth_sessions'
    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey('users.id', ondelete='CASCADE'), index=True)
    token_hash: Mapped[str] = mapped_column(String(64), unique=True)
    user_agent: Mapped[str] = mapped_column(String(200), default='')
    ip: Mapped[str] = mapped_column(String(64), default='')
    created_at: Mapped[datetime] = mapped_column(DateTime, default=_now)
    last_seen_at: Mapped[datetime] = mapped_column(DateTime, default=_now)
    expires_at: Mapped[datetime] = mapped_column(DateTime)
    revoked_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)


class Due(Base):
    """A due (unpaid) or, once paid_at is set, a paid invoice. Anything the app adds later lands in `extra`, so nothing is lost."""
    __tablename__ = 'dues'
    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey('users.id', ondelete='CASCADE'), primary_key=True)
    id: Mapped[str] = mapped_column(String(32), primary_key=True)
    buyer: Mapped[str] = mapped_column(String(200))
    alias: Mapped[str | None] = mapped_column(String(200), nullable=True)
    amount: Mapped[float] = mapped_column(Numeric(14, 2))
    reason: Mapped[str | None] = mapped_column(String(200), nullable=True)
    promised_on: Mapped[datetime] = mapped_column(DateTime)
    new_promise: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    replied: Mapped[bool] = mapped_column(Boolean, default=False)
    sample: Mapped[bool] = mapped_column(Boolean, default=False)
    inv: Mapped[str | None] = mapped_column(String(32), nullable=True)
    created_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    paid_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    extra: Mapped[dict] = mapped_column(Json, default=dict)
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=_now, onupdate=_now)
    __table_args__ = (Index('ix_dues_user_open', 'user_id', 'paid_at', 'promised_on'), Index('ix_dues_user_buyer', 'user_id', 'buyer'))


class Workspace(Base):
    """Calendar entries, chats, contacts, goals, settings ... everything the extra pages keep. One row per user.
    `version` goes up on every save (optimistic locking, and a cheap "did anything change?" check)."""
    __tablename__ = 'workspaces'
    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey('users.id', ondelete='CASCADE'), primary_key=True)
    data: Mapped[dict] = mapped_column(Json, default=dict)
    version: Mapped[int] = mapped_column(Integer, default=1)
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=_now, onupdate=_now)


class Conversation(Base):
    """Where the voice assistant is in a conversation (which question it asked last). Stored so any server process can carry on
    a conversation another process started, which is what lets you run several workers or servers."""
    __tablename__ = 'conversations'
    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey('users.id', ondelete='CASCADE'), primary_key=True)
    data: Mapped[dict] = mapped_column(Json, default=dict)
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=_now, onupdate=_now)


class UserFile(Base):
    """Chat attachments (max 1.5 MB each). Kept out of the workspace JSON so it stays small."""
    __tablename__ = 'files'
    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey('users.id', ondelete='CASCADE'), primary_key=True)
    id: Mapped[str] = mapped_column(String(32), primary_key=True)
    name: Mapped[str] = mapped_column(String(120))
    size: Mapped[int] = mapped_column(Integer)
    data: Mapped[bytes] = mapped_column(LargeBinary)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=_now)


class AuditLog(Base):
    """Who did what, when. Append-only. On a big database partition this table by month."""
    __tablename__ = 'audit_log'
    id: Mapped[int] = mapped_column(BigPk, primary_key=True, autoincrement=True)
    user_id: Mapped[uuid.UUID | None] = mapped_column(Uuid, nullable=True)
    action: Mapped[str] = mapped_column(String(40))
    detail: Mapped[dict] = mapped_column(Json, default=dict)
    ip: Mapped[str] = mapped_column(String(64), default='')
    created_at: Mapped[datetime] = mapped_column(DateTime, default=_now)
    __table_args__ = (Index('ix_audit_user_created', 'user_id', 'created_at'),)


class WaContact(Base):
    """Which buyer phone belongs to which shopkeeper's chat. WhatsApp's webhook arrives with only a phone number, no login,
    so this table is how a reply finds its owner. Rebuilt from workspaces.data (people + chats) whenever those change."""
    __tablename__ = 'wa_contacts'
    phone: Mapped[str] = mapped_column(String(20), primary_key=True)  # digits only, e.g. 919876543210
    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey('users.id', ondelete='CASCADE'), primary_key=True)
    thread_id: Mapped[str] = mapped_column(String(80), primary_key=True)
    last_out: Mapped[str] = mapped_column(String(32), default='')  # when this shopkeeper last wrote to the buyer (ISO text sorts correctly)
    wa_user_id: Mapped[str | None] = mapped_column(String(80), nullable=True)
    __table_args__ = (Index('ix_wacontact_user', 'user_id'), Index('ix_wacontact_waid', 'wa_user_id'))


class WaMessage(Base):
    """Every message we sent through WhatsApp: tells a delivery tick (sent / delivered / read) whose chat it belongs to,
    and is what the hourly / daily sending limits count."""
    __tablename__ = 'wa_messages'
    wamid: Mapped[str] = mapped_column(String(160), primary_key=True)
    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey('users.id', ondelete='CASCADE'))
    thread_id: Mapped[str] = mapped_column(String(80))
    phone: Mapped[str] = mapped_column(String(20), default='')
    template: Mapped[bool] = mapped_column(Boolean, default=False)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=_now)
    __table_args__ = (Index('ix_wamsg_user_created', 'user_id', 'created_at'), Index('ix_wamsg_phone_created', 'phone', 'created_at'))


class WaEvent(Base):
    """The webhook inbox. Meta calls us; we only write one row here (fast, safe, repeat deliveries are ignored because the id is
    unique) and the owner's next request applies it to their chat. user_id stays empty for a delivery tick that arrived before the
    message it belongs to was saved; it is filled in as soon as that message is."""
    __tablename__ = 'wa_events'
    id: Mapped[str] = mapped_column(String(200), primary_key=True)  # m:<wamid>  or  s:<wamid>:<status>
    user_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey('users.id', ondelete='CASCADE'), nullable=True)
    wamid: Mapped[str] = mapped_column(String(160), default='')
    kind: Mapped[str] = mapped_column(String(8))  # message | status
    data: Mapped[dict] = mapped_column(Json, default=dict)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=_now)
    processed_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    __table_args__ = (Index('ix_waevent_user_pending', 'user_id', 'processed_at'), Index('ix_waevent_wamid', 'wamid'))
