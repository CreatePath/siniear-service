"""활동성향 선택과 자유 서술 성향을 제거하고 나머지 프로필·명함은 보존한다."""

from alembic import op

revision = "aa2611000010"
down_revision = "aa2611000009"
branch_labels = None
depends_on = None


def upgrade():
    op.execute("""
        UPDATE interviews SET draft = draft - 'activity_style' - 'disposition'
        WHERE draft ?| ARRAY['activity_style', 'disposition'];
        UPDATE cards
        SET visible_fields = array_remove(
            array_remove(visible_fields, 'activity_style'), 'disposition')
        WHERE visible_fields && ARRAY['activity_style', 'disposition'];
        ALTER TABLE seniors DROP COLUMN activity_style, DROP COLUMN disposition;
    """)


def downgrade():
    # Only restore the schema. Removed values/settings require a pre-migration backup.
    op.execute("""
        ALTER TABLE seniors
        ADD activity_style text CHECK (activity_style IN ('active','calm','social')),
        ADD disposition text;
    """)
