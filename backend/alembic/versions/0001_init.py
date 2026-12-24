"""Initial schema: users, cohorts, sessions, assignments, submissions (+ files), drafts, integrity, activity,
worksheet files, cohort backups and login failures. Runs on SQLite and MySQL/MariaDB.

Revision ID: 0001
Revises: 
Create Date: 2026-12-19 15:44:51.236873
"""
from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import mysql

revision = '0001'
down_revision = None
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table('activity',
    sa.Column('id', sa.BigInteger().with_variant(sa.Integer(), 'sqlite'), autoincrement=True, nullable=False),
    sa.Column('user_id', sa.BigInteger().with_variant(sa.Integer(), 'sqlite'), nullable=True),
    sa.Column('kind', sa.String(length=40), nullable=False),
    sa.Column('detail', sa.String(length=300), nullable=True),
    sa.Column('at', sa.String(length=32), nullable=False),
    sa.PrimaryKeyConstraint('id')
,
    sqlite_autoincrement=True
    )
    with op.batch_alter_table('activity', schema=None) as batch_op:
        batch_op.create_index('idx_activity_kind', ['kind'], unique=False)
        batch_op.create_index('idx_activity_user', ['user_id', 'at'], unique=False)

    op.create_table('assignments',
    sa.Column('id', sa.String(length=64), nullable=False),
    sa.Column('day', sa.Integer(), nullable=False),
    sa.Column('title', sa.String(length=200), nullable=False),
    sa.Column('subtitle', sa.String(length=300), nullable=True),
    sa.Column('spec', sa.Text().with_variant(mysql.LONGTEXT(), 'mariadb').with_variant(mysql.LONGTEXT(), 'mysql'), nullable=False),
    sa.Column('total', sa.Float(), nullable=False),
    sa.Column('bonus', sa.Float(), server_default='0', nullable=False),
    sa.Column('due_at', sa.String(length=32), nullable=True),
    sa.Column('worksheet', sa.String(length=200), nullable=True),
    sa.Column('file_prefix', sa.String(length=80), nullable=True),
    sa.Column('published', sa.SmallInteger(), server_default='1', nullable=False),
    sa.Column('publish_at', sa.String(length=32), nullable=True),
    sa.Column('cohort', sa.String(length=80), nullable=True),
    sa.Column('created_by', sa.BigInteger().with_variant(sa.Integer(), 'sqlite'), nullable=True),
    sa.Column('created_at', sa.String(length=32), nullable=True),
    sa.Column('updated_by', sa.BigInteger().with_variant(sa.Integer(), 'sqlite'), nullable=True),
    sa.Column('updated_at', sa.String(length=32), nullable=True),
    sa.PrimaryKeyConstraint('id')
    )
    with op.batch_alter_table('assignments', schema=None) as batch_op:
        batch_op.create_index('idx_assignments_cohort_day', ['cohort', 'day'], unique=False)

    op.create_table('cohort_backups',
    sa.Column('id', sa.BigInteger().with_variant(sa.Integer(), 'sqlite'), autoincrement=True, nullable=False),
    sa.Column('cohort_name', sa.String(length=80), nullable=False),
    sa.Column('payload', sa.Text().with_variant(mysql.LONGTEXT(), 'mariadb').with_variant(mysql.LONGTEXT(), 'mysql'), nullable=False),
    sa.Column('created_at', sa.String(length=32), nullable=False),
    sa.PrimaryKeyConstraint('id')
,
    sqlite_autoincrement=True
    )
    op.create_table('cohorts',
    sa.Column('id', sa.BigInteger().with_variant(sa.Integer(), 'sqlite'), autoincrement=True, nullable=False),
    sa.Column('name', sa.String(length=80), nullable=False),
    sa.Column('name_lc', sa.String(length=80), nullable=False),
    sa.Column('code', sa.String(length=16), nullable=False),
    sa.Column('created_at', sa.String(length=32), nullable=False),
    sa.PrimaryKeyConstraint('id'),
    sa.UniqueConstraint('code'),
    sa.UniqueConstraint('name_lc')
,
    sqlite_autoincrement=True
    )
    op.create_table('login_failures',
    sa.Column('id', sa.BigInteger().with_variant(sa.Integer(), 'sqlite'), autoincrement=True, nullable=False),
    sa.Column('fail_key', sa.String(length=200), nullable=False),
    sa.Column('at', sa.Float(), nullable=False),
    sa.PrimaryKeyConstraint('id')
,
    sqlite_autoincrement=True
    )
    with op.batch_alter_table('login_failures', schema=None) as batch_op:
        batch_op.create_index('idx_login_failures_key', ['fail_key', 'at'], unique=False)

    op.create_table('users',
    sa.Column('id', sa.BigInteger().with_variant(sa.Integer(), 'sqlite'), autoincrement=True, nullable=False),
    sa.Column('role', sa.String(length=16), server_default='student', nullable=False),
    sa.Column('name', sa.String(length=120), nullable=False),
    sa.Column('email', sa.String(length=190), nullable=True),
    sa.Column('student_id', sa.String(length=40), nullable=True),
    sa.Column('username_lc', sa.String(length=40), nullable=True),
    sa.Column('batch', sa.String(length=80), nullable=True),
    sa.Column('login_hash', sa.String(length=255), nullable=False),
    sa.Column('active', sa.SmallInteger(), server_default='1', nullable=False),
    sa.Column('last_login_at', sa.String(length=32), nullable=True),
    sa.Column('created_at', sa.String(length=32), nullable=False),
    sa.PrimaryKeyConstraint('id'),
    sa.UniqueConstraint('email'),
    sa.UniqueConstraint('username_lc')
,
    sqlite_autoincrement=True
    )
    with op.batch_alter_table('users', schema=None) as batch_op:
        batch_op.create_index('idx_users_role_batch', ['role', 'batch'], unique=False)

    op.create_table('worksheet_files',
    sa.Column('name', sa.String(length=200), nullable=False),
    sa.Column('content', sa.LargeBinary().with_variant(mysql.LONGBLOB(), 'mariadb').with_variant(mysql.LONGBLOB(), 'mysql'), nullable=False),
    sa.Column('uploaded_at', sa.String(length=32), nullable=False),
    sa.PrimaryKeyConstraint('name')
    )
    op.create_table('drafts',
    sa.Column('user_id', sa.BigInteger().with_variant(sa.Integer(), 'sqlite'), nullable=False),
    sa.Column('assignment_id', sa.String(length=64), nullable=False),
    sa.Column('cells', sa.Text().with_variant(mysql.LONGTEXT(), 'mariadb').with_variant(mysql.LONGTEXT(), 'mysql'), nullable=False),
    sa.Column('cells_hash', sa.String(length=64), nullable=False),
    sa.Column('updated_at', sa.String(length=32), nullable=False),
    sa.ForeignKeyConstraint(['assignment_id'], ['assignments.id'], ondelete='CASCADE'),
    sa.ForeignKeyConstraint(['user_id'], ['users.id'], ondelete='CASCADE'),
    sa.PrimaryKeyConstraint('user_id', 'assignment_id')
    )
    op.create_table('integrity',
    sa.Column('user_id', sa.BigInteger().with_variant(sa.Integer(), 'sqlite'), nullable=False),
    sa.Column('assignment_id', sa.String(length=64), nullable=False),
    sa.Column('leaves', sa.Integer(), server_default='0', nullable=False),
    sa.Column('pastes', sa.Integer(), server_default='0', nullable=False),
    sa.Column('locked_at', sa.String(length=32), nullable=True),
    sa.Column('unlocks', sa.Integer(), server_default='0', nullable=False),
    sa.Column('events', sa.Text().with_variant(mysql.LONGTEXT(), 'mariadb').with_variant(mysql.LONGTEXT(), 'mysql'), nullable=False),
    sa.ForeignKeyConstraint(['assignment_id'], ['assignments.id'], ondelete='CASCADE'),
    sa.ForeignKeyConstraint(['user_id'], ['users.id'], ondelete='CASCADE'),
    sa.PrimaryKeyConstraint('user_id', 'assignment_id')
    )
    with op.batch_alter_table('integrity', schema=None) as batch_op:
        batch_op.create_index('idx_integrity_locked', ['locked_at'], unique=False)

    op.create_table('sessions',
    sa.Column('token_hash', sa.String(length=64), nullable=False),
    sa.Column('user_id', sa.BigInteger().with_variant(sa.Integer(), 'sqlite'), nullable=False),
    sa.Column('expires_at', sa.Float(), nullable=False),
    sa.ForeignKeyConstraint(['user_id'], ['users.id'], ondelete='CASCADE'),
    sa.PrimaryKeyConstraint('token_hash')
    )
    with op.batch_alter_table('sessions', schema=None) as batch_op:
        batch_op.create_index('idx_sessions_expires', ['expires_at'], unique=False)
        batch_op.create_index('idx_sessions_user', ['user_id'], unique=False)

    op.create_table('submissions',
    sa.Column('id', sa.BigInteger().with_variant(sa.Integer(), 'sqlite'), autoincrement=True, nullable=False),
    sa.Column('user_id', sa.BigInteger().with_variant(sa.Integer(), 'sqlite'), nullable=False),
    sa.Column('assignment_id', sa.String(length=64), nullable=False),
    sa.Column('version', sa.Integer(), nullable=False),
    sa.Column('filename', sa.String(length=200), nullable=False),
    sa.Column('size', sa.Integer(), nullable=False),
    sa.Column('note', sa.Text(), nullable=True),
    sa.Column('checks', sa.Text().with_variant(mysql.LONGTEXT(), 'mariadb').with_variant(mysql.LONGTEXT(), 'mysql'), nullable=True),
    sa.Column('submitted_at', sa.String(length=32), nullable=False),
    sa.Column('status', sa.String(length=16), server_default='submitted', nullable=False),
    sa.Column('score', sa.Float(), nullable=True),
    sa.Column('marks', sa.Text(), nullable=True),
    sa.Column('grade', sa.String(length=8), nullable=True),
    sa.Column('feedback', sa.Text(), nullable=True),
    sa.Column('graded_at', sa.String(length=32), nullable=True),
    sa.Column('graded_by', sa.BigInteger().with_variant(sa.Integer(), 'sqlite'), nullable=True),
    sa.ForeignKeyConstraint(['assignment_id'], ['assignments.id'], ondelete='CASCADE'),
    sa.ForeignKeyConstraint(['graded_by'], ['users.id'], ondelete='SET NULL'),
    sa.ForeignKeyConstraint(['user_id'], ['users.id'], ondelete='CASCADE'),
    sa.PrimaryKeyConstraint('id'),
    sa.UniqueConstraint('user_id', 'assignment_id', name='uq_submissions_user_assignment')
,
    sqlite_autoincrement=True
    )
    with op.batch_alter_table('submissions', schema=None) as batch_op:
        batch_op.create_index('idx_submissions_assignment_status', ['assignment_id', 'status'], unique=False)
        batch_op.create_index('idx_submissions_graded_by', ['graded_by'], unique=False)
        batch_op.create_index('idx_submissions_status_submitted', ['status', 'submitted_at'], unique=False)

    op.create_table('submission_files',
    sa.Column('submission_id', sa.BigInteger().with_variant(sa.Integer(), 'sqlite'), nullable=False),
    sa.Column('content', sa.LargeBinary().with_variant(mysql.LONGBLOB(), 'mariadb').with_variant(mysql.LONGBLOB(), 'mysql'), nullable=False),
    sa.Column('sha256', sa.String(length=64), nullable=False),
    sa.ForeignKeyConstraint(['submission_id'], ['submissions.id'], ondelete='CASCADE'),
    sa.PrimaryKeyConstraint('submission_id')
    )


def downgrade() -> None:
    op.drop_table('submission_files')
    with op.batch_alter_table('submissions', schema=None) as batch_op:
        batch_op.drop_index('idx_submissions_status_submitted')
        batch_op.drop_index('idx_submissions_graded_by')
        batch_op.drop_index('idx_submissions_assignment_status')

    op.drop_table('submissions')
    with op.batch_alter_table('sessions', schema=None) as batch_op:
        batch_op.drop_index('idx_sessions_user')
        batch_op.drop_index('idx_sessions_expires')

    op.drop_table('sessions')
    with op.batch_alter_table('integrity', schema=None) as batch_op:
        batch_op.drop_index('idx_integrity_locked')

    op.drop_table('integrity')
    op.drop_table('drafts')
    op.drop_table('worksheet_files')
    with op.batch_alter_table('users', schema=None) as batch_op:
        batch_op.drop_index('idx_users_role_batch')

    op.drop_table('users')
    with op.batch_alter_table('login_failures', schema=None) as batch_op:
        batch_op.drop_index('idx_login_failures_key')

    op.drop_table('login_failures')
    op.drop_table('cohorts')
    op.drop_table('cohort_backups')
    with op.batch_alter_table('assignments', schema=None) as batch_op:
        batch_op.drop_index('idx_assignments_cohort_day')

    op.drop_table('assignments')
    with op.batch_alter_table('activity', schema=None) as batch_op:
        batch_op.drop_index('idx_activity_user')
        batch_op.drop_index('idx_activity_kind')

    op.drop_table('activity')
