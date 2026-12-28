"""Names with a volume are read again, as a title's own number is no longer the start of a range.

Revision ID: 0013
Revises: 0012

An unchanged file's name is not read again, but a scan reads the name of every comic whose
``filename_type`` is empty, without opening the file, and writes its sort keys and search rows with
it. So emptying the type is all an upgrade has to do. Only a name with 巻 in it can read differently
by the new rule; one that does not change gets the same values again.
"""

from alembic import op

revision = "0013"
down_revision = "0012"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("UPDATE comic SET filename_type = NULL WHERE relative_path LIKE '%巻%'")
