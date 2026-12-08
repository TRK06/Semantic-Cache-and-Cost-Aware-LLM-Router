from alembic import op
import sqlalchemy as sa
revision='0001_request_events'; down_revision=None; branch_labels=None; depends_on=None

def upgrade():
 op.create_table('request_events',sa.Column('id',sa.String(36),primary_key=True),sa.Column('tenant_id',sa.String(128),nullable=False),sa.Column('timestamp',sa.DateTime(timezone=True)),sa.Column('model',sa.String(128)),sa.Column('input_tokens',sa.Integer(),nullable=False,server_default='0'),sa.Column('output_tokens',sa.Integer(),nullable=False,server_default='0'),sa.Column('estimated_cost_usd',sa.Float(),nullable=False,server_default='0'),sa.Column('estimated_savings_usd',sa.Float(),nullable=False,server_default='0'),sa.Column('actual_cost_usd',sa.Float()),sa.Column('cache_hit',sa.Boolean(),nullable=False,server_default=sa.false()),sa.Column('cache_type',sa.String(32)),sa.Column('embedding_ms',sa.Float(),nullable=False,server_default='0'),sa.Column('cache_lookup_ms',sa.Float(),nullable=False,server_default='0'),sa.Column('llm_ms',sa.Float(),nullable=False,server_default='0'),sa.Column('total_ms',sa.Float(),nullable=False,server_default='0'),sa.Column('routing',sa.JSON(),nullable=False),sa.Column('status',sa.String(32),nullable=False,server_default='success'),sa.Column('error',sa.Text()))
 op.create_index('ix_request_events_tenant_id','request_events',['tenant_id']); op.create_index('ix_request_events_timestamp','request_events',['timestamp'])
def downgrade(): op.drop_table('request_events')
