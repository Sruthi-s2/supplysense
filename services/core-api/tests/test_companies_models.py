"""Checks on the companies module's table definitions (no database needed)."""

from app.modules.companies.models import Company, Membership, Role, RoleSetting, User


def test_tables_live_in_companies_schema():
    for model in (Company, User, Membership, RoleSetting):
        assert model.__table__.schema == "companies"


def test_fixed_role_list():
    assert [role.value for role in Role] == ["owner", "admin", "ar", "ap", "buyer", "sales", "viewer"]


def test_person_can_hold_several_roles_in_one_company():
    """The unique rule is (company, user, role), not (company, user)."""
    unique_sets = [
        tuple(column.name for column in constraint.columns)
        for constraint in Membership.__table__.constraints
        if constraint.__class__.__name__ == "UniqueConstraint"
    ]
    assert ("company_id", "user_id", "role") in unique_sets
    assert ("company_id", "user_id") not in unique_sets


def test_constraint_names_follow_naming_convention():
    """Names must match the migration exactly, or later migrations cannot find them."""
    names = {constraint.name for constraint in Membership.__table__.constraints}
    assert {"pk_memberships", "uq_memberships_company_id_user_id_role",
            "ck_memberships_role_allowed", "ck_memberships_status_allowed",
            "fk_memberships_company_id_companies", "fk_memberships_user_id_users"} <= names
