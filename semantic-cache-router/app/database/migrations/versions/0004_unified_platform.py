from alembic import op
import sqlalchemy as sa

revision='0004_unified_platform'
down_revision='0003_accounting_safety'
branch_labels=None
depends_on=None

def upgrade():
    with op.batch_alter_table('request_events') as batch:
        batch.add_column(sa.Column('provider',sa.String(64),nullable=True))
        batch.add_column(sa.Column('query_preview',sa.String(500),nullable=True))
        batch.add_column(sa.Column('cache_entry_id',sa.String(64),nullable=True))
        batch.add_column(sa.Column('similarity',sa.Float(),nullable=True))
        batch.add_column(sa.Column('semantic_validation_score',sa.Float(),nullable=True))
        batch.add_column(sa.Column('conversation_id',sa.String(36),nullable=True))
    op.create_index('ix_request_events_provider','request_events',['provider'])
    op.create_index('ix_request_events_conversation_id','request_events',['conversation_id'])

    op.create_table('conversations',
        sa.Column('id',sa.String(36),primary_key=True),
        sa.Column('tenant_id',sa.String(128),nullable=False),
        sa.Column('title',sa.String(200),nullable=False,server_default='New chat'),
        sa.Column('preview',sa.String(500),nullable=True),
        sa.Column('message_count',sa.Integer(),nullable=False,server_default='0'),
        sa.Column('created_at',sa.DateTime(timezone=True),nullable=True),
        sa.Column('updated_at',sa.DateTime(timezone=True),nullable=True),
    )
    op.create_index('ix_conversations_tenant_id','conversations',['tenant_id'])
    op.create_index('ix_conversations_created_at','conversations',['created_at'])
    op.create_index('ix_conversations_updated_at','conversations',['updated_at'])

    op.create_table('conversation_messages',
        sa.Column('id',sa.String(36),primary_key=True),
        sa.Column('conversation_id',sa.String(36),sa.ForeignKey('conversations.id',ondelete='CASCADE'),nullable=False),
        sa.Column('tenant_id',sa.String(128),nullable=False),
        sa.Column('role',sa.String(16),nullable=False),
        sa.Column('content',sa.Text(),nullable=False,server_default=''),
        sa.Column('request_id',sa.String(36),nullable=True),
        sa.Column('execution',sa.JSON(),nullable=False),
        sa.Column('created_at',sa.DateTime(timezone=True),nullable=True),
    )
    op.create_index('ix_conversation_messages_conversation_id','conversation_messages',['conversation_id'])
    op.create_index('ix_conversation_messages_tenant_id','conversation_messages',['tenant_id'])
    op.create_index('ix_conversation_messages_request_id','conversation_messages',['request_id'])
    op.create_index('ix_conversation_messages_created_at','conversation_messages',['created_at'])

    op.create_table('tenant_budget_configs',
        sa.Column('tenant_id',sa.String(128),primary_key=True),
        sa.Column('budget_enabled',sa.Boolean(),nullable=False,server_default=sa.true()),
        sa.Column('monthly_budget_usd',sa.Float(),nullable=True),
        sa.Column('max_cost_usd_per_request',sa.Float(),nullable=True),
        sa.Column('updated_at',sa.DateTime(timezone=True),nullable=True),
    )

def downgrade():
    op.drop_table('tenant_budget_configs')
    op.drop_table('conversation_messages')
    op.drop_table('conversations')
    op.drop_index('ix_request_events_conversation_id',table_name='request_events')
    op.drop_index('ix_request_events_provider',table_name='request_events')
    with op.batch_alter_table('request_events') as batch:
        batch.drop_column('conversation_id')
        batch.drop_column('semantic_validation_score')
        batch.drop_column('similarity')
        batch.drop_column('cache_entry_id')
        batch.drop_column('query_preview')
        batch.drop_column('provider')
