"""Keep the driver standings after every round.

Revision ID: 0005
Revises: 0004
Create Date: 2026-12-13 12:00:00.000000

"""
from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

# revision identifiers, used by Alembic.
revision: str = '0005'
down_revision: str | Sequence[str] | None = '0004'
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """Upgrade schema.

    The current season's rounds are filled by its next import; historical
    seasons need a new data dump (ADR-010).
    """
    op.create_table(
        'driver_round_standings',
        sa.Column('id', sa.Integer(), nullable=False),
        sa.Column('season', sa.Integer(), nullable=False),
        sa.Column('round', sa.Integer(), nullable=False),
        sa.Column('driver_id', sa.String(length=100), nullable=False),
        sa.Column('position', sa.Integer(), nullable=True),
        sa.Column('position_text', sa.String(length=20), nullable=False),
        sa.Column('points', sa.Float(), nullable=False),
        sa.Column('wins', sa.Integer(), nullable=False),
        sa.ForeignKeyConstraint(
            ['driver_id'], ['drivers.id'],
            name=op.f('fk_driver_round_standings_driver_id_drivers'),
        ),
        sa.PrimaryKeyConstraint('id', name=op.f('pk_driver_round_standings')),
        sa.UniqueConstraint('season', 'round', 'driver_id', name='uq_driver_round_standing'),
    )
    op.create_index(
        op.f('ix_driver_round_standings_season'), 'driver_round_standings', ['season'],
        unique=False,
    )


def downgrade() -> None:
    """Downgrade schema (generated; not relied on, see ADR-007)."""
    op.drop_index(op.f('ix_driver_round_standings_season'), table_name='driver_round_standings')
    op.drop_table('driver_round_standings')
