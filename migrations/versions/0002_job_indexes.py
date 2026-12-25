"""Index the job queue.

Revision ID: 0002
Revises: 0001
"""

from alembic import op

revision = "0002"
down_revision = "0001"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_index("ix_job_lane_state", "job", ["lane", "state"])
    op.create_index("ix_job_dedupe_key", "job", ["dedupe_key"])
    op.create_index("ix_job_item_job_id", "job_item", ["job_id"])
