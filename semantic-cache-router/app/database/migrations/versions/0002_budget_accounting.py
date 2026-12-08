from alembic import op
import sqlalchemy as sa

revision='0002_budget_accounting'
down_revision='0001_request_events'
branch_labels=None
depends_on=None

def upgrade():
    op.add_column('request_events', sa.Column('pricing_version', sa.String(64), nullable=True))
    op.add_column('request_events', sa.Column('usage_source', sa.String(32), nullable=True))
    op.create_table(
        'tenant_budget_accounts',
        sa.Column('tenant_id', sa.String(128), nullable=False),
        sa.Column('period', sa.String(7), nullable=False),
        sa.Column('spent_usd', sa.Float(), nullable=False, server_default='0'),
        sa.Column('reserved_usd', sa.Float(), nullable=False, server_default='0'),
        sa.Column('updated_at', sa.DateTime(timezone=True), nullable=True),
        sa.PrimaryKeyConstraint('tenant_id','period'),
    )
    op.create_table(
        'budget_reservations',
        sa.Column('id', sa.String(36), nullable=False),
        sa.Column('tenant_id', sa.String(128), nullable=False),
        sa.Column('period', sa.String(7), nullable=False),
        sa.Column('reserved_usd', sa.Float(), nullable=False),
        sa.Column('final_estimated_cost_usd', sa.Float(), nullable=True),
        sa.Column('status', sa.String(16), nullable=False, server_default='reserved'),
        sa.Column('created_at', sa.DateTime(timezone=True), nullable=True),
        sa.Column('reconciled_at', sa.DateTime(timezone=True), nullable=True),
        sa.Column('expires_at', sa.DateTime(timezone=True), nullable=True),
        sa.PrimaryKeyConstraint('id'),
    )
    op.create_index('ix_budget_reservations_tenant_id','budget_reservations',['tenant_id'])
    op.create_index('ix_budget_reservations_period','budget_reservations',['period'])
    op.create_index('ix_budget_reservations_status','budget_reservations',['status'])
    op.create_index('ix_budget_reservations_expires_at','budget_reservations',['expires_at'])

def downgrade():
    op.drop_index('ix_budget_reservations_expires_at',table_name='budget_reservations')
    op.drop_index('ix_budget_reservations_status',table_name='budget_reservations')
    op.drop_index('ix_budget_reservations_period',table_name='budget_reservations')
    op.drop_index('ix_budget_reservations_tenant_id',table_name='budget_reservations')
    op.drop_table('budget_reservations')
    op.drop_table('tenant_budget_accounts')
    op.drop_column('request_events','usage_source')
    op.drop_column('request_events','pricing_version')
