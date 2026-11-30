"""Keep the constructors each driver raced for in a season's standings.

Revision ID: 0003
Revises: 0002
Create Date: 2026-11-30 22:00:00.000000

"""
from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

# revision identifiers, used by Alembic.
revision: str = '0003'
down_revision: str | Sequence[str] | None = '0002'
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """Upgrade schema.

    Existing standings get their constructors when their season is imported
    again; historical seasons need a new data dump (ADR-010).
    """
    op.create_table(
        'driver_standing_constructors',
        sa.Column('driver_standing_id', sa.Integer(), nullable=False),
        sa.Column('ordinal', sa.Integer(), nullable=False),
        sa.Column('constructor_id', sa.String(length=100), nullable=False),
        sa.ForeignKeyConstraint(
            ['constructor_id'], ['constructors.id'],
            name=op.f('fk_driver_standing_constructors_constructor_id_constructors'),
        ),
        sa.ForeignKeyConstraint(
            ['driver_standing_id'], ['driver_standings.id'],
            name=op.f('fk_driver_standing_constructors_driver_standing_id_driver_standings'),
            ondelete='CASCADE',
        ),
        sa.PrimaryKeyConstraint(
            'driver_standing_id', 'ordinal', name=op.f('pk_driver_standing_constructors')
        ),
    )


def downgrade() -> None:
    """Downgrade schema (generated; not relied on, see ADR-007)."""
    op.drop_table('driver_standing_constructors')
