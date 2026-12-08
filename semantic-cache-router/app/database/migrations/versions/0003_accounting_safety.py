from alembic import op
import sqlalchemy as sa

revision='0003_accounting_safety'
down_revision='0002_budget_accounting'
branch_labels=None
depends_on=None

def upgrade():
    op.add_column('request_events',sa.Column('pricing_rule',sa.String(96),nullable=True))
    with op.batch_alter_table('tenant_budget_accounts') as batch:
        batch.create_check_constraint('ck_budget_account_spent_nonnegative','spent_usd >= 0')
        batch.create_check_constraint('ck_budget_account_reserved_nonnegative','reserved_usd >= 0')
    with op.batch_alter_table('budget_reservations') as batch:
        batch.create_check_constraint('ck_budget_reservation_amount_nonnegative','reserved_usd >= 0')
        batch.create_check_constraint('ck_budget_reservation_final_nonnegative',
                                      'final_estimated_cost_usd IS NULL OR final_estimated_cost_usd >= 0')
        batch.create_check_constraint('ck_budget_reservation_status',
                                      "status IN ('reserved','reconciled','expired')")

def downgrade():
    with op.batch_alter_table('budget_reservations') as batch:
        batch.drop_constraint('ck_budget_reservation_status',type_='check')
        batch.drop_constraint('ck_budget_reservation_final_nonnegative',type_='check')
        batch.drop_constraint('ck_budget_reservation_amount_nonnegative',type_='check')
    with op.batch_alter_table('tenant_budget_accounts') as batch:
        batch.drop_constraint('ck_budget_account_reserved_nonnegative',type_='check')
        batch.drop_constraint('ck_budget_account_spent_nonnegative',type_='check')
    op.drop_column('request_events','pricing_rule')
