"""owner key shared by many projects

One browser owner key (sent as `Authorization: Bearer` on every create request) owns many
projects, so `projects.owner_key_hash` must be indexed but not unique. The original Round 3
schema created a UNIQUE index, which made the second project from any browser fail with
`IntegrityError: UNIQUE constraint failed: projects.owner_key_hash`.

This migration only swaps the index (no table rebuild, no data change), so every existing
project, source, answer, share token and brief version is preserved.

Revision ID: 5d21713ab3f8
Revises: bb3f1984a4a1
Create Date: 2026-12-28 01:53:11.336858
"""
from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = '5d21713ab3f8'
down_revision = 'bb3f1984a4a1'
branch_labels = None
depends_on = None

_INDEX = "ix_projects_owner_key_hash"


def _index_unique() -> bool | None:
    """Return whether the owner_key_hash index exists and is unique (None when absent)."""
    inspector = sa.inspect(op.get_bind())
    for idx in inspector.get_indexes("projects"):
        if idx.get("name") == _INDEX:
            return bool(idx.get("unique"))
    return None


def upgrade() -> None:
    unique = _index_unique()
    if unique is False:
        return
    if unique is True:
        op.drop_index(_INDEX, table_name="projects")
    op.create_index(_INDEX, "projects", ["owner_key_hash"], unique=False)


def downgrade() -> None:
    unique = _index_unique()
    if unique is None:
        return
    op.drop_index(_INDEX, table_name="projects")
    if unique is False:
        # Restoring the original (buggy) constraint; fails if duplicate hashes now exist.
        op.create_index(_INDEX, "projects", ["owner_key_hash"], unique=True)
