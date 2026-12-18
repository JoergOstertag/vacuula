"""[1.1.2] robot events: error/alert history and run life stats

Revision ID: a7c3e91d2b40
Revises: 5fe01baecb7b
Create Date: 2026-12-18 17:45:00.000000

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = 'a7c3e91d2b40'
down_revision: Union[str, Sequence[str], None] = '5fe01baecb7b'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Upgrade schema."""
    op.create_table(
        'robot_event',
        sa.Column('id', sa.Integer(), autoincrement=True, nullable=False),
        sa.Column('robot', sa.String(), nullable=False),
        sa.Column('at', sa.Integer(), nullable=False),
        sa.Column('kind', sa.String(), nullable=False),
        sa.Column('code', sa.String(), nullable=True),
        sa.Column('details', sa.JSON(), nullable=False),
        sa.ForeignKeyConstraint(['robot'], ['robot.serial'], ondelete='CASCADE'),
        sa.PrimaryKeyConstraint('id'),
    )
    op.create_index('ix_robot_event_robot', 'robot_event', ['robot'], unique=False)


def downgrade() -> None:
    """Downgrade schema."""
    op.drop_index('ix_robot_event_robot', table_name='robot_event')
    op.drop_table('robot_event')
