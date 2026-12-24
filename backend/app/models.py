"""The database schema (SQLAlchemy Core). Written to run on SQLite now and MySQL/MariaDB later.

Times are stored as UTC ISO 8601 strings ("2026-12-19T10:00:00+00:00"), the format the API has always returned.
JSON is stored as text. Case-insensitive lookups use the *_lc columns, not a collation.
"""
from sqlalchemy import (BigInteger, Column, Float, ForeignKey, Index, Integer, LargeBinary, MetaData, SmallInteger,
                        String, Table, Text, UniqueConstraint)
from sqlalchemy.dialects import mysql

metadata = MetaData()

Id = BigInteger().with_variant(Integer, "sqlite")          # SQLite only autoincrements INTEGER PRIMARY KEY
LongText = Text().with_variant(mysql.LONGTEXT(), "mysql", "mariadb")
LongBlob = LargeBinary().with_variant(mysql.LONGBLOB(), "mysql", "mariadb")
Time = String(32)


def user_fk(ondelete="CASCADE"):
    return ForeignKey("users.id", ondelete=ondelete)


users = Table(
    "users", metadata,
    Column("id", Id, primary_key=True, autoincrement=True),
    Column("role", String(16), nullable=False, server_default="student"),   # student, mentor or admin
    Column("name", String(120), nullable=False),
    Column("email", String(190), unique=True),                              # optional for students, lowercased
    Column("student_id", String(40)),                                       # username, as typed (C4-001)
    Column("username_lc", String(40), unique=True),                         # lowercased username, for login
    Column("batch", String(80)),                                            # cohort name
    Column("login_hash", String(255), nullable=False),
    Column("active", SmallInteger, nullable=False, server_default="1"),
    Column("last_login_at", Time),
    Column("created_at", Time, nullable=False),
    Index("idx_users_role_batch", "role", "batch"),
    sqlite_autoincrement=True,
)

cohorts = Table(
    "cohorts", metadata,
    Column("id", Id, primary_key=True, autoincrement=True),
    Column("name", String(80), nullable=False),
    Column("name_lc", String(80), nullable=False, unique=True),
    Column("code", String(16), nullable=False, unique=True),
    Column("created_at", Time, nullable=False),
    sqlite_autoincrement=True,
)

sessions = Table(
    "sessions", metadata,
    Column("token_hash", String(64), primary_key=True),                      # sha256 of the cookie value
    Column("user_id", Id, user_fk(), nullable=False),
    Column("expires_at", Float, nullable=False),                             # unix time
    Index("idx_sessions_expires", "expires_at"),
    Index("idx_sessions_user", "user_id"),
)

assignments = Table(
    "assignments", metadata,
    Column("id", String(64), primary_key=True),
    Column("day", Integer, nullable=False),
    Column("title", String(200), nullable=False),
    Column("subtitle", String(300)),
    Column("spec", LongText, nullable=False),          # JSON: topics, instructions, questions, checklist, strict
    Column("total", Float, nullable=False),
    Column("bonus", Float, nullable=False, server_default="0"),
    Column("due_at", Time),
    Column("worksheet", String(200)),
    Column("file_prefix", String(80)),
    Column("published", SmallInteger, nullable=False, server_default="1"),
    Column("publish_at", Time),
    Column("cohort", String(80)),                      # cohort name; NULL = every cohort
    Column("created_by", BigInteger().with_variant(Integer, "sqlite")),
    Column("created_at", Time),
    Column("updated_by", BigInteger().with_variant(Integer, "sqlite")),
    Column("updated_at", Time),
    Index("idx_assignments_cohort_day", "cohort", "day"),
)

activity = Table(
    "activity", metadata,
    Column("id", Id, primary_key=True, autoincrement=True),
    Column("user_id", BigInteger().with_variant(Integer, "sqlite")),
    Column("kind", String(40), nullable=False),
    Column("detail", String(300)),
    Column("at", Time, nullable=False),
    Index("idx_activity_user", "user_id", "at"),
    Index("idx_activity_kind", "kind"),
    sqlite_autoincrement=True,
)

submissions = Table(
    "submissions", metadata,
    Column("id", Id, primary_key=True, autoincrement=True),
    Column("user_id", Id, user_fk(), nullable=False),
    Column("assignment_id", String(64), ForeignKey("assignments.id", ondelete="CASCADE"), nullable=False),
    Column("version", Integer, nullable=False),        # how many times the student has submitted; only the newest row is kept
    Column("filename", String(200), nullable=False),
    Column("size", Integer, nullable=False),
    Column("note", Text),
    Column("checks", LongText),                        # JSON from inspect_notebook()
    Column("submitted_at", Time, nullable=False),
    Column("status", String(16), nullable=False, server_default="submitted"),   # submitted, graded or returned
    Column("score", Float),
    Column("marks", Text),                             # JSON: [{n, marks, bonus}]
    Column("grade", String(8)),
    Column("feedback", Text),
    Column("graded_at", Time),
    Column("graded_by", Id, user_fk("SET NULL")),
    UniqueConstraint("user_id", "assignment_id", name="uq_submissions_user_assignment"),
    Index("idx_submissions_assignment_status", "assignment_id", "status"),
    Index("idx_submissions_status_submitted", "status", "submitted_at"),
    Index("idx_submissions_graded_by", "graded_by"),
    sqlite_autoincrement=True,
)

submission_files = Table(
    "submission_files", metadata,
    Column("submission_id", Id, ForeignKey("submissions.id", ondelete="CASCADE"), primary_key=True),
    Column("content", LongBlob, nullable=False),
    Column("sha256", String(64), nullable=False),
)

drafts = Table(
    "drafts", metadata,
    Column("user_id", Id, user_fk(), primary_key=True),
    Column("assignment_id", String(64), ForeignKey("assignments.id", ondelete="CASCADE"), primary_key=True),
    Column("cells", LongText, nullable=False),         # JSON from the in-portal code editor
    Column("cells_hash", String(64), nullable=False),
    Column("updated_at", Time, nullable=False),
)

integrity = Table(
    "integrity", metadata,
    Column("user_id", Id, user_fk(), primary_key=True),
    Column("assignment_id", String(64), ForeignKey("assignments.id", ondelete="CASCADE"), primary_key=True),
    Column("leaves", Integer, nullable=False, server_default="0"),
    Column("pastes", Integer, nullable=False, server_default="0"),
    Column("locked_at", Time),
    Column("unlocks", Integer, nullable=False, server_default="0"),
    Column("events", LongText, nullable=False),
    Index("idx_integrity_locked", "locked_at"),
)

worksheet_files = Table(
    "worksheet_files", metadata,
    Column("name", String(200), primary_key=True),
    Column("content", LongBlob, nullable=False),
    Column("uploaded_at", Time, nullable=False),
)

cohort_backups = Table(
    "cohort_backups", metadata,
    Column("id", Id, primary_key=True, autoincrement=True),
    Column("cohort_name", String(80), nullable=False),
    Column("payload", LongText, nullable=False),       # JSON dump of the cohort, its students and their work (no notebook bytes)
    Column("created_at", Time, nullable=False),
    sqlite_autoincrement=True,
)

login_failures = Table(
    "login_failures", metadata,
    Column("id", Id, primary_key=True, autoincrement=True),
    Column("fail_key", String(200), nullable=False),   # "ip:1.2.3.4" or "user:asha"
    Column("at", Float, nullable=False),
    Index("idx_login_failures_key", "fail_key", "at"),
    sqlite_autoincrement=True,
)
