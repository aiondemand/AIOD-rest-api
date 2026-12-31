"""add ondelete rules for hard delete

Revision ID: bcbab7130548
Revises: 7c3e1b9a5d42
Create Date: 2026-12-31 15:51:43.568362

"""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = "bcbab7130548"
down_revision: Union[str, None] = "7c3e1b9a5d42"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


# (link_table, ref_table) for many_to_many_link_factory.linked_identifier -> CASCADE
LINK_TABLES: list[tuple[str, str]] = [
    ("case_study_ai_paradigm_link", "ai_paradigm"),
    ("case_study_alternate_name_link", "alternate_name"),
    ("case_study_application_area_link", "application_area"),
    ("case_study_industrial_sector_link", "industrial_sector"),
    ("case_study_keyword_link", "keyword"),
    ("case_study_relevant_link_link", "relevant_link"),
    ("case_study_research_area_link", "research_area"),
    ("case_study_scientific_domain_link", "scientific_domain"),
    ("citation_case_study_publication_link", "publication"),
    ("citation_computational_asset_publication_link", "publication"),
    ("citation_dataset_publication_link", "publication"),
    ("citation_experiment_publication_link", "publication"),
    ("citation_ml_model_publication_link", "publication"),
    ("citation_publication_publication_link", "publication"),
    ("computational_asset_ai_paradigm_link", "ai_paradigm"),
    ("computational_asset_alternate_name_link", "alternate_name"),
    ("computational_asset_application_area_link", "application_area"),
    ("computational_asset_industrial_sector_link", "industrial_sector"),
    ("computational_asset_keyword_link", "keyword"),
    ("computational_asset_relevant_link_link", "relevant_link"),
    ("computational_asset_research_area_link", "research_area"),
    ("computational_asset_scientific_domain_link", "scientific_domain"),
    ("contact_case_study_contact_link", "contact"),
    ("contact_computational_asset_contact_link", "contact"),
    ("contact_dataset_contact_link", "contact"),
    ("contact_educational_resource_contact_link", "contact"),
    ("contact_email_link", "email"),
    ("contact_event_contact_link", "contact"),
    ("contact_experiment_contact_link", "contact"),
    ("contact_ml_model_contact_link", "contact"),
    ("contact_news_contact_link", "contact"),
    ("contact_organisation_contact_link", "contact"),
    ("contact_person_contact_link", "contact"),
    ("contact_project_contact_link", "contact"),
    ("contact_publication_contact_link", "contact"),
    ("contact_resource_bundle_contact_link", "contact"),
    ("contact_service_contact_link", "contact"),
    ("contact_team_contact_link", "contact"),
    ("contact_telephone_link", "telephone"),
    ("creator_case_study_contact_link", "contact"),
    ("creator_computational_asset_contact_link", "contact"),
    ("creator_dataset_contact_link", "contact"),
    ("creator_educational_resource_contact_link", "contact"),
    ("creator_event_contact_link", "contact"),
    ("creator_experiment_contact_link", "contact"),
    ("creator_ml_model_contact_link", "contact"),
    ("creator_news_contact_link", "contact"),
    ("creator_organisation_contact_link", "contact"),
    ("creator_person_contact_link", "contact"),
    ("creator_project_contact_link", "contact"),
    ("creator_publication_contact_link", "contact"),
    ("creator_resource_bundle_contact_link", "contact"),
    ("creator_service_contact_link", "contact"),
    ("creator_team_contact_link", "contact"),
    ("dataset_ai_paradigm_link", "ai_paradigm"),
    ("dataset_alternate_name_link", "alternate_name"),
    ("dataset_application_area_link", "application_area"),
    ("dataset_industrial_sector_link", "industrial_sector"),
    ("dataset_keyword_link", "keyword"),
    ("dataset_relevant_link_link", "relevant_link"),
    ("dataset_research_area_link", "research_area"),
    ("dataset_scientific_domain_link", "scientific_domain"),
    ("documents_publication_ai_asset_link", "ai_asset"),
    ("editor_aiod_entry_person_link", "person"),
    ("educational_resource_ai_paradigm_link", "ai_paradigm"),
    ("educational_resource_alternate_name_link", "alternate_name"),
    ("educational_resource_application_area_link", "application_area"),
    ("educational_resource_edu_access_mode_link", "edu_access_mode"),
    ("educational_resource_edu_prerequisite_link", "edu_prerequisite"),
    ("educational_resource_edu_target_audience_link", "edu_target_audience"),
    ("educational_resource_educational_level_link", "educational_level"),
    ("educational_resource_industrial_sector_link", "industrial_sector"),
    ("educational_resource_keyword_link", "keyword"),
    ("educational_resource_language_link", "language"),
    ("educational_resource_location_link", "location"),
    ("educational_resource_relevant_link_link", "relevant_link"),
    ("educational_resource_research_area_link", "research_area"),
    ("educational_resource_scientific_domain_link", "scientific_domain"),
    ("event_ai_paradigm_link", "ai_paradigm"),
    ("event_alternate_name_link", "alternate_name"),
    ("event_application_area_link", "application_area"),
    ("event_industrial_sector_link", "industrial_sector"),
    ("event_keyword_link", "keyword"),
    ("event_relevant_link_link", "relevant_link"),
    ("event_research_area_link", "research_area"),
    ("event_scientific_domain_link", "scientific_domain"),
    ("experiment_ai_paradigm_link", "ai_paradigm"),
    ("experiment_alternate_name_link", "alternate_name"),
    ("experiment_application_area_link", "application_area"),
    ("experiment_badge_link", "badge"),
    ("experiment_industrial_sector_link", "industrial_sector"),
    ("experiment_keyword_link", "keyword"),
    ("experiment_relevant_link_link", "relevant_link"),
    ("experiment_research_area_link", "research_area"),
    ("experiment_scientific_domain_link", "scientific_domain"),
    ("funder_dataset_agent_link", "agent"),
    ("funder_project_organisation_link", "organisation"),
    ("member_team_person_link", "person"),
    ("ml_model_ai_paradigm_link", "ai_paradigm"),
    ("ml_model_alternate_name_link", "alternate_name"),
    ("ml_model_application_area_link", "application_area"),
    ("ml_model_experiment_link", "experiment"),
    ("ml_model_industrial_sector_link", "industrial_sector"),
    ("ml_model_keyword_link", "keyword"),
    ("ml_model_relevant_link_link", "relevant_link"),
    ("ml_model_research_area_link", "research_area"),
    ("ml_model_scientific_domain_link", "scientific_domain"),
    ("news_ai_paradigm_link", "ai_paradigm"),
    ("news_alternate_name_link", "alternate_name"),
    ("news_application_area_link", "application_area"),
    ("news_industrial_sector_link", "industrial_sector"),
    ("news_keyword_link", "keyword"),
    ("news_news_category_link", "news_category"),
    ("news_relevant_link_link", "relevant_link"),
    ("news_research_area_link", "research_area"),
    ("news_scientific_domain_link", "scientific_domain"),
    ("organisation_agent_link", "agent"),
    ("organisation_ai_paradigm_link", "ai_paradigm"),
    ("organisation_alternate_name_link", "alternate_name"),
    ("organisation_application_area_link", "application_area"),
    ("organisation_industrial_sector_link", "industrial_sector"),
    ("organisation_keyword_link", "keyword"),
    ("organisation_relevant_link_link", "relevant_link"),
    ("organisation_research_area_link", "research_area"),
    ("organisation_scientific_domain_link", "scientific_domain"),
    ("participant_project_organisation_link", "organisation"),
    ("performer_event_agent_link", "agent"),
    ("person_ai_paradigm_link", "ai_paradigm"),
    ("person_alternate_name_link", "alternate_name"),
    ("person_application_area_link", "application_area"),
    ("person_expertise_link", "expertise"),
    ("person_industrial_sector_link", "industrial_sector"),
    ("person_keyword_link", "keyword"),
    ("person_language_link", "language"),
    ("person_organisation_link", "organisation"),
    ("person_relevant_link_link", "relevant_link"),
    ("person_research_area_link", "research_area"),
    ("person_scientific_domain_link", "scientific_domain"),
    ("produced_project_ai_asset_link", "ai_asset"),
    ("project_ai_paradigm_link", "ai_paradigm"),
    ("project_alternate_name_link", "alternate_name"),
    ("project_application_area_link", "application_area"),
    ("project_industrial_sector_link", "industrial_sector"),
    ("project_keyword_link", "keyword"),
    ("project_relevant_link_link", "relevant_link"),
    ("project_research_area_link", "research_area"),
    ("project_scientific_domain_link", "scientific_domain"),
    ("publication_ai_paradigm_link", "ai_paradigm"),
    ("publication_alternate_name_link", "alternate_name"),
    ("publication_application_area_link", "application_area"),
    ("publication_industrial_sector_link", "industrial_sector"),
    ("publication_keyword_link", "keyword"),
    ("publication_relevant_link_link", "relevant_link"),
    ("publication_research_area_link", "research_area"),
    ("publication_scientific_domain_link", "scientific_domain"),
    ("resource_bundle_ai_paradigm_link", "ai_paradigm"),
    ("resource_bundle_ai_resource_link", "ai_resource"),
    ("resource_bundle_alternate_name_link", "alternate_name"),
    ("resource_bundle_application_area_link", "application_area"),
    ("resource_bundle_external_resource_link", "external_resource"),
    ("resource_bundle_industrial_sector_link", "industrial_sector"),
    ("resource_bundle_keyword_link", "keyword"),
    ("resource_bundle_relevant_link_link", "relevant_link"),
    ("resource_bundle_research_area_link", "research_area"),
    ("resource_bundle_scientific_domain_link", "scientific_domain"),
    ("service_ai_paradigm_link", "ai_paradigm"),
    ("service_alternate_name_link", "alternate_name"),
    ("service_application_area_link", "application_area"),
    ("service_industrial_sector_link", "industrial_sector"),
    ("service_keyword_link", "keyword"),
    ("service_relevant_link_link", "relevant_link"),
    ("service_research_area_link", "research_area"),
    ("service_scientific_domain_link", "scientific_domain"),
    ("team_ai_paradigm_link", "ai_paradigm"),
    ("team_alternate_name_link", "alternate_name"),
    ("team_application_area_link", "application_area"),
    ("team_industrial_sector_link", "industrial_sector"),
    ("team_keyword_link", "keyword"),
    ("team_relevant_link_link", "relevant_link"),
    ("team_research_area_link", "research_area"),
    ("team_scientific_domain_link", "scientific_domain"),
    ("used_project_ai_asset_link", "ai_asset"),
]

# (table, column, ref_table, ref_column, default_onupdate, upgrade_ondelete)
DIRECT_FKS: list[tuple[str, str, str, str, str | None, str]] = [
    ("contact", "person_identifier", "person", "identifier", None, "SET NULL"),
    ("contact", "organisation_identifier", "organisation", "identifier", None, "SET NULL"),
    ("event", "organiser_identifier", "agent", "identifier", None, "SET NULL"),
    ("project", "coordinator_identifier", "organisation", "identifier", None, "SET NULL"),
    ("team", "organisation_identifier", "organisation", "identifier", None, "SET NULL"),
]

FK_SPECS: list[tuple[str, str, str, str, str | None, str]] = [
    (table, "linked_identifier", ref_table, "identifier", "CASCADE", "CASCADE")
    for table, ref_table in LINK_TABLES
] + DIRECT_FKS


def _normalize_rule(rule: str | None) -> str | None:
    if rule is None or rule.upper() in {"RESTRICT", "NO ACTION"}:
        return None
    return rule.upper()


def _update_foreign_keys(apply_ondelete: bool) -> None:
    bind = op.get_bind()
    inspector = sa.inspect(bind)
    existing_tables = set(inspector.get_table_names())
    is_mysql = bind.dialect.name == "mysql"

    if is_mysql:
        op.execute("SET FOREIGN_KEY_CHECKS=0")
    try:
        for table, col, ref_table, ref_col, default_onupdate, upgrade_ondelete in FK_SPECS:
            if table not in existing_tables or ref_table not in existing_tables:
                continue

            target_ondelete = upgrade_ondelete if apply_ondelete else None
            matching_fk = next(
                (
                    fk
                    for fk in inspector.get_foreign_keys(table)
                    if fk["constrained_columns"] == [col]
                    and fk["referred_table"] == ref_table
                    and fk["referred_columns"] == [ref_col]
                ),
                None,
            )

            if matching_fk is not None:
                opts = matching_fk.get("options") or {}
                if _normalize_rule(opts.get("ondelete")) == target_ondelete:
                    continue
                fk_name = matching_fk["name"]
                onupdate = _normalize_rule(opts.get("onupdate"))
                op.drop_constraint(fk_name, table, type_="foreignkey")
            else:
                fk_name = None
                onupdate = default_onupdate

            op.create_foreign_key(
                fk_name,
                table,
                ref_table,
                [col],
                [ref_col],
                onupdate=onupdate,
                ondelete=target_ondelete,
            )
    finally:
        if is_mysql:
            op.execute("SET FOREIGN_KEY_CHECKS=1")


def upgrade() -> None:
    _update_foreign_keys(apply_ondelete=True)


def downgrade() -> None:
    _update_foreign_keys(apply_ondelete=False)

