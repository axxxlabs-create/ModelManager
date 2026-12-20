"""Additive application schema. Legacy ImageSpider tables are never altered."""
from __future__ import annotations

import time
from sqlalchemy import BigInteger, Boolean, CheckConstraint, Column, Float, ForeignKey, Index, Integer, String, Text, UniqueConstraint
from sqlalchemy import LargeBinary
from sqlalchemy.orm import declarative_base, deferred
from sqlalchemy.dialects.mysql import MEDIUMBLOB, MEDIUMTEXT, VARCHAR

Base = declarative_base()


def now():
    return int(time.time())


class Migration(Base):
    __tablename__ = "mm_schema_migrations"
    version = Column(Integer, primary_key=True)
    checksum = Column(String(64), nullable=False)
    applied_at = Column(Integer, nullable=False, default=now)


class Setting(Base):
    __tablename__ = "mm_settings"
    key = Column(String(80), primary_key=True)
    value = Column(Text, nullable=False)


class User(Base):
    __tablename__ = "mm_users"
    id = Column(Integer, primary_key=True)
    username = Column(String(32), nullable=False, unique=True)
    email = Column(String(254), unique=True)
    display_name = Column(String(120), nullable=False, default="")
    password_hash = Column(String(300), nullable=False)
    role = Column(String(24), nullable=False, default="user")
    status = Column(String(24), nullable=False, default="active")
    session_version = Column(Integer, nullable=False, default=1)
    legacy_id = Column(Integer, unique=True)
    created_at = Column(Integer, nullable=False, default=now)
    updated_at = Column(Integer, nullable=False, default=now, onupdate=now)
    __table_args__ = (
        CheckConstraint("role IN ('administrator','model','user')", name="mm_user_role"),
        CheckConstraint("status IN ('active','suspended','deleted')", name="mm_user_status"),
    )


class Model(Base):
    __tablename__ = "mm_models"
    id = Column(Integer, primary_key=True)
    owner_id = Column(Integer, ForeignKey("mm_users.id"), nullable=False, index=True)
    slug = Column(String(160), unique=True, nullable=False)
    name = Column(String(120), nullable=False)
    bio = Column(Text, nullable=False, default="")
    status = Column(String(24), nullable=False, default="draft", index=True)
    visibility = Column(String(16), nullable=False, default="private")
    tags_json = Column(Text, nullable=False, default="[]")
    categories_json = Column(Text, nullable=False, default="[]")
    links_json = Column(Text().with_variant(MEDIUMTEXT(), "mysql", "mariadb"), nullable=False, default="[]")
    height_cm = Column(Float)
    weight_kg = Column(Float)
    measurements = Column(String(120), nullable=False, default="")
    appearance = Column(Text, nullable=False, default="")
    likes = Column(Text, nullable=False, default="")
    dislikes = Column(Text, nullable=False, default="")
    avatar_media_id = Column(Integer)
    adult_confirmed = Column(Boolean, nullable=False, default=False)
    consent_status = Column(String(24), nullable=False, default="unconfirmed")
    consent_note = Column(Text, nullable=False, default="")
    biometric_consent = Column(Boolean, nullable=False, default=False)
    created_at = Column(Integer, nullable=False, default=now)
    updated_at = Column(Integer, nullable=False, default=now, onupdate=now)
    __table_args__ = (
        CheckConstraint("status IN ('draft','published','unassigned','archived')", name="mm_model_status"),
        CheckConstraint("visibility IN ('private','public')", name="mm_model_visibility"),
        CheckConstraint("consent_status IN ('unconfirmed','granted','revoked')", name="mm_model_consent"),
    )


class Media(Base):
    __tablename__ = "mm_media"
    id = Column(Integer, primary_key=True)
    owner_id = Column(Integer, ForeignKey("mm_users.id"), nullable=False, index=True)
    model_id = Column(Integer, ForeignKey("mm_models.id", ondelete="SET NULL"), index=True)
    title = Column(String(300), nullable=False, default="Untitled")
    description = Column(Text, nullable=False, default="")
    kind = Column(String(16), nullable=False)
    path = Column(Text)
    thumbnail_path = Column(Text)
    sha256 = Column(String(64), index=True)
    dhash = Column(String(16), index=True)
    mime = Column(String(80), nullable=False, default="application/octet-stream")
    size_bytes = Column(Integer, nullable=False, default=0)
    width = Column(Integer)
    height = Column(Integer)
    duration = Column(Float)
    source_url = Column(Text, nullable=False, default="")
    source_platform = Column(String(40), nullable=False, default="upload")
    visibility = Column(String(16), nullable=False, default="private", index=True)
    status = Column(String(24), nullable=False, default="active")
    tags_json = Column(Text, nullable=False, default="[]")
    category = Column(String(100), nullable=False, default="")
    rights_confirmed = Column(Boolean, nullable=False, default=False)
    biometric_consent = Column(Boolean, nullable=False, default=False)
    name_hints_json = Column(Text, nullable=False, default="[]")
    review_state = Column(String(30), nullable=False, default="unreviewed")
    face_score = Column(Float)
    legacy_key = Column(String(160), unique=True)
    created_at = Column(Integer, nullable=False, default=now)
    updated_at = Column(Integer, nullable=False, default=now, onupdate=now)
    __table_args__ = (
        CheckConstraint("kind IN ('image','video','link')", name="mm_media_kind"),
        CheckConstraint("visibility IN ('private','public')", name="mm_media_visibility"),
        CheckConstraint("status IN ('active','deleted')", name="mm_media_status"),
        Index("mm_media_owner_model", "owner_id", "model_id", "status"),
    )


class Album(Base):
    __tablename__ = "mm_albums"
    id = Column(Integer, primary_key=True)
    owner_id = Column(Integer, ForeignKey("mm_users.id"), nullable=False, index=True)
    model_id = Column(Integer, ForeignKey("mm_models.id", ondelete="SET NULL"), index=True)
    title = Column(String(180), nullable=False)
    description = Column(Text, nullable=False, default="")
    visibility = Column(String(16), nullable=False, default="private")
    created_at = Column(Integer, nullable=False, default=now)
    updated_at = Column(Integer, nullable=False, default=now, onupdate=now)
    __table_args__ = (CheckConstraint("visibility IN ('private','public')", name="mm_album_visibility"),)


class AlbumItem(Base):
    __tablename__ = "mm_album_items"
    album_id = Column(Integer, ForeignKey("mm_albums.id", ondelete="CASCADE"), primary_key=True)
    media_id = Column(Integer, ForeignKey("mm_media.id", ondelete="CASCADE"), primary_key=True)
    position = Column(Integer, nullable=False, default=0)


class Evidence(Base):
    __tablename__ = "mm_evidence"
    id = Column(Integer, primary_key=True)
    model_id = Column(Integer, ForeignKey("mm_models.id", ondelete="CASCADE"), nullable=False, index=True)
    actor_id = Column(Integer, ForeignKey("mm_users.id"), nullable=False)
    field = Column(String(80), nullable=False)
    value = Column(Text, nullable=False)
    source_url = Column(Text, nullable=False, default="")
    note = Column(Text, nullable=False, default="")
    status = Column(String(24), nullable=False, default="pending")
    reviewer_id = Column(Integer, ForeignKey("mm_users.id"))
    created_at = Column(Integer, nullable=False, default=now)
    reviewed_at = Column(Integer)


class Claim(Base):
    __tablename__ = "mm_claims"
    id = Column(Integer, primary_key=True)
    model_id = Column(Integer, ForeignKey("mm_models.id", ondelete="CASCADE"), nullable=False)
    user_id = Column(Integer, ForeignKey("mm_users.id"), nullable=False)
    evidence = Column(Text, nullable=False)
    status = Column(String(24), nullable=False, default="pending")
    reviewer_id = Column(Integer, ForeignKey("mm_users.id"))
    created_at = Column(Integer, nullable=False, default=now)
    reviewed_at = Column(Integer)


class Reaction(Base):
    __tablename__ = "mm_reactions"
    id = Column(Integer, primary_key=True)
    user_id = Column(Integer, ForeignKey("mm_users.id", ondelete="CASCADE"), nullable=False)
    target_type = Column(String(20), nullable=False)
    target_id = Column(Integer, nullable=False)
    vote = Column(Integer, nullable=False, default=0)
    rating = Column(Integer)
    favorite = Column(Boolean, nullable=False, default=False)
    created_at = Column(Integer, nullable=False, default=now)
    __table_args__ = (
        UniqueConstraint("user_id", "target_type", "target_id", name="mm_reaction_unique"),
        CheckConstraint("vote IN (-1,0,1)", name="mm_reaction_vote"),
        CheckConstraint("rating IS NULL OR (rating >= 1 AND rating <= 5)", name="mm_reaction_rating"),
        Index("mm_reactions_target", "target_type", "target_id"),
    )


class Comment(Base):
    __tablename__ = "mm_comments"
    id = Column(Integer, primary_key=True)
    user_id = Column(Integer, ForeignKey("mm_users.id"), nullable=False)
    target_type = Column(String(20), nullable=False)
    target_id = Column(Integer, nullable=False)
    body = Column(Text, nullable=False)
    status = Column(String(20), nullable=False, default="visible")
    created_at = Column(Integer, nullable=False, default=now)
    __table_args__ = (Index("mm_comments_target", "target_type", "target_id", "status"),)


class Report(Base):
    __tablename__ = "mm_reports"
    id = Column(Integer, primary_key=True)
    user_id = Column(Integer, ForeignKey("mm_users.id"), nullable=False)
    target_type = Column(String(20), nullable=False)
    target_id = Column(Integer, nullable=False)
    reason = Column(Text, nullable=False)
    note = Column(Text, nullable=False, default="")
    status = Column(String(24), nullable=False, default="open", index=True)
    reviewer_id = Column(Integer, ForeignKey("mm_users.id"))
    created_at = Column(Integer, nullable=False, default=now)
    updated_at = Column(Integer, nullable=False, default=now, onupdate=now)


class Job(Base):
    __tablename__ = "mm_jobs"
    id = Column(Integer, primary_key=True)
    owner_id = Column(Integer, ForeignKey("mm_users.id"), nullable=False, index=True)
    kind = Column(String(40), nullable=False)
    payload = Column(Text, nullable=False, default="{}")
    status = Column(String(24), nullable=False, default="queued", index=True)
    progress = Column(Integer, nullable=False, default=0)
    result = Column(Text, nullable=False, default="{}")
    error = Column(Text, nullable=False, default="")
    attempts = Column(Integer, nullable=False, default=0)
    lease_token = Column(String(64))
    lease_until = Column(Integer)
    cancel_requested = Column(Boolean, nullable=False, default=False)
    created_at = Column(Integer, nullable=False, default=now)
    updated_at = Column(Integer, nullable=False, default=now, onupdate=now)


class Audit(Base):
    __tablename__ = "mm_audit"
    id = Column(Integer, primary_key=True)
    actor_id = Column(Integer, ForeignKey("mm_users.id"))
    action = Column(String(100), nullable=False)
    target_type = Column(String(30), nullable=False, default="")
    target_id = Column(Integer)
    detail = Column(Text, nullable=False, default="")
    created_at = Column(Integer, nullable=False, default=now, index=True)


class RateLimit(Base):
    __tablename__ = "mm_rate_limits"
    key = Column(String(64), primary_key=True)
    attempts = Column(Integer, nullable=False, default=0)
    window_start = Column(Integer, nullable=False, default=now)


class FaceEnrollment(Base):
    __tablename__ = "mm_face_enrollments"
    id = Column(Integer, primary_key=True)
    model_id = Column(Integer, ForeignKey("mm_models.id", ondelete="CASCADE"), nullable=False, index=True)
    media_id = Column(Integer, ForeignKey("mm_media.id", ondelete="CASCADE"), nullable=False)
    actor_id = Column(Integer, ForeignKey("mm_users.id"), nullable=False)
    consent_note = Column(Text, nullable=False)
    created_at = Column(Integer, nullable=False, default=now)
    __table_args__ = (UniqueConstraint("model_id", "media_id", name="mm_face_enrollment_unique"),)


class TikTokAccount(Base):
    """Latest successful Display API snapshot, private to administrators."""
    __tablename__ = "mm_tiktok_accounts"
    id = Column(Integer, primary_key=True)
    # The provider's opaque identifier is case-sensitive, even on MariaDB.
    open_id = Column(String(255).with_variant(
        VARCHAR(255, charset="utf8mb4", collation="utf8mb4_bin"), "mysql", "mariadb"
    ), nullable=False, unique=True)
    display_name = Column(String(255))
    username = Column(String(80))
    bio_description = Column(Text)
    avatar_url = Column(Text)
    profile_deep_link = Column(Text)
    is_verified = Column(Boolean)
    follower_count = Column(BigInteger)
    following_count = Column(BigInteger)
    likes_count = Column(BigInteger)
    video_count = Column(BigInteger)
    scopes = Column(String(160), nullable=False)
    has_more = Column(Boolean, nullable=False)
    fetched_ns = Column(BigInteger, nullable=False)
    updated_at = Column(BigInteger, nullable=False)
    __table_args__ = ({"sqlite_autoincrement": True},)


class TikTokVideo(Base):
    __tablename__ = "mm_tiktok_videos"
    account_id = Column(Integer, ForeignKey("mm_tiktok_accounts.id", ondelete="CASCADE"), primary_key=True)
    # IDs can exceed signed int64. They must also survive JavaScript round trips.
    video_id = Column(String(64), primary_key=True)
    title = Column(String(300))
    video_description = Column(Text)
    share_url = Column(Text)
    create_time = Column(BigInteger)
    duration = Column(Integer)
    width = Column(Integer)
    height = Column(Integer)
    like_count = Column(BigInteger)
    comment_count = Column(BigInteger)
    share_count = Column(BigInteger)
    view_count = Column(BigInteger)
    is_aigc = Column(Boolean)
    updated_at = Column(BigInteger, nullable=False)


class SharedPage(Base):
    """One routed share. The inbox never loads the original bytes or parsed data."""
    __tablename__ = "mm_shared_pages"
    id = Column(Integer, primary_key=True)
    owner_id = Column(Integer, ForeignKey("mm_users.id"), nullable=False)
    job_id = Column(Integer, ForeignKey("mm_jobs.id"), unique=True, nullable=False)
    model_id = Column(Integer, ForeignKey("mm_models.id", ondelete="SET NULL"), index=True)
    origin = Column(String(20), nullable=False)
    action = Column(String(20), nullable=False, index=True)
    rule = Column(Text, nullable=False)
    hint = Column(Text, nullable=False, default="")
    url = Column(Text, nullable=False)
    final_url = Column(Text, nullable=False, default="")
    title = Column(Text, nullable=False, default="")
    candidate = Column(Text, nullable=False, default="")
    encoding = Column(String(40))
    sha256 = Column(String(64))
    size_bytes = Column(Integer, nullable=False, default=0)
    source = deferred(Column(LargeBinary().with_variant(MEDIUMBLOB(), "mysql", "mariadb")))
    extracted = deferred(Column(Text().with_variant(MEDIUMTEXT(), "mysql", "mariadb")))
    created_at = Column(Integer, nullable=False, default=now)
    captured_at = Column(Integer)
    reviewed_at = Column(Integer)
    __table_args__ = ({"sqlite_autoincrement": True},)
