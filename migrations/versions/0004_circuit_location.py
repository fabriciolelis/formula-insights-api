"""Keep each race's circuit locality and country.

Revision ID: 0004
Revises: 0003
Create Date: 2026-12-03 10:00:00.000000

"""
from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

# revision identifiers, used by Alembic.
revision: str = '0004'
down_revision: str | Sequence[str] | None = '0003'
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """Upgrade schema.

    Existing races get their locality and country when their season is
    imported again; historical seasons need a new data dump (ADR-010).
    """
    with op.batch_alter_table('races') as batch_op:
        batch_op.add_column(sa.Column('circuit_locality', sa.String(length=100), nullable=True))
        batch_op.add_column(sa.Column('circuit_country', sa.String(length=100), nullable=True))


def downgrade() -> None:
    """Downgrade schema (generated; not relied on, see ADR-007)."""
    with op.batch_alter_table('races') as batch_op:
        batch_op.drop_column('circuit_country')
        batch_op.drop_column('circuit_locality')
