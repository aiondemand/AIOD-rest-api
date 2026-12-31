import copy
import datetime

from sqlmodel import SQLModel, select

import main  # noqa: F401  # registers all tables on SQLModel.metadata
from database.deletion import hard_delete
from database.model.agent.contact import Contact
from database.model.agent.organisation import Organisation
from database.model.agent.person import Person
from database.model.agent.team import Team
from database.model.concept.aiod_entry import AIoDEntryORM, EntryStatus
from database.model.concept.concept import AIoDConcept
from database.model.event.event import Event
from database.model.helper_functions import non_abstract_subclasses
from database.model.project.project import Project
from database.session import DbSession
from tests.testutils.default_instances import _create_class_with_body
from tests.testutils.test_resource import factory_test_resource, TestResource


def test_hard_delete():
    now = datetime.datetime.now()
    deletion_time = now - datetime.timedelta(seconds=10)
    with DbSession() as session:
        session.add_all(
            [
                factory_test_resource(
                    title="test_resource_to_keep",
                    status=EntryStatus.DRAFT,
                    platform="example",
                    platform_resource_identifier=1,
                    date_deleted=None,
                ),
                factory_test_resource(
                    title="test_resource_to_keep_2",
                    status=EntryStatus.DRAFT,
                    platform="example",
                    platform_resource_identifier=2,
                    date_deleted=now,
                ),
                factory_test_resource(
                    title="my_test_resource",
                    status=EntryStatus.DRAFT,
                    platform="example",
                    platform_resource_identifier=3,
                    date_deleted=deletion_time,
                ),
                factory_test_resource(
                    title="second_test_resource",
                    status=EntryStatus.DRAFT,
                    platform="example",
                    platform_resource_identifier=4,
                    date_deleted=deletion_time,
                ),
            ]
        )
        session.commit()

    hard_delete.hard_delete_older_than(datetime.timedelta(seconds=5))
    with DbSession() as session:
        resources = session.scalars(select(TestResource)).all()
        assert len(resources) == 2
        assert {r.platform_resource_identifier for r in resources} == {"1", "2"}

        entries = session.scalars(select(AIoDEntryORM)).all()
        assert len(entries) == 2


def test_foreign_keys_have_ondelete_rules():
    """
    Every linked_identifier FK must CASCADE, and every FK referencing a hard-deletable concept
    or shadow table must declare an explicit ondelete rule (except inheritance shadow IDs, which
    are cleaned up by delete triggers).
    """
    shadow_tables = {"ai_resource", "ai_asset", "agent", "knowledge_asset"}
    deletable_tables = {
        c.__tablename__ for c in non_abstract_subclasses(AIoDConcept)
    } | shadow_tables

    unprotected_linked = []
    unprotected_concept_fks = []

    for table_name, table in sorted(SQLModel.metadata.tables.items()):
        if table_name.startswith("test_"):
            continue
        for fk in table.foreign_keys:
            col_name = fk.parent.name
            target_table, _ = fk.target_fullname.rsplit(".", 1)

            if col_name == "linked_identifier" and fk.ondelete != "CASCADE":
                unprotected_linked.append(f"{table_name}.{col_name} -> {fk.target_fullname}")

            is_shadow_inheritance = (
                target_table in shadow_tables and col_name == f"{target_table}_id"
            )
            if target_table in deletable_tables and not is_shadow_inheritance:
                if fk.ondelete not in {"CASCADE", "SET NULL"}:
                    unprotected_concept_fks.append(
                        f"{table_name}.{col_name} -> {fk.target_fullname}"
                    )

    assert not unprotected_linked, f"linked_identifier FKs missing CASCADE: {unprotected_linked}"
    assert not unprotected_concept_fks, (
        f"FKs to deletable concepts missing ondelete rule: {unprotected_concept_fks}"
    )


def test_hard_delete_referenced_agents(
    organisation: Organisation,
    person: Person,
    contact: Contact,
    project: Project,
    body_resource: dict,
):
    """
    Hard-deleting referenced Organisations and Persons should SET NULL on direct nullable FKs
    and CASCADE-delete many-to-many link rows without deleting the referencing resources.
    """
    deletion_time = datetime.datetime.now() - datetime.timedelta(seconds=10)
    team = _create_class_with_body(Team, copy.deepcopy(body_resource))
    event = _create_class_with_body(Event, copy.deepcopy(body_resource))

    with DbSession() as session:
        organisation = session.merge(organisation)
        person = session.merge(person)
        organisation.date_deleted = deletion_time
        person.date_deleted = deletion_time
        session.commit()
        org_id = organisation.identifier
        person_id = person.identifier

    with DbSession() as session:
        saved_org = session.get(Organisation, org_id)
        saved_person = session.get(Person, person_id)
        assert saved_org is not None
        assert saved_person is not None

        contact = session.merge(contact)
        project = session.merge(project)
        team = session.merge(team)
        event = session.merge(event)

        contact.organisation = saved_org
        contact.person = saved_person
        project.coordinator = saved_org
        project.participant = [saved_org]
        team.organisation = saved_org
        team.member = [saved_person]
        event.organiser_identifier = saved_org.identifier
        session.commit()

        contact_id = contact.identifier
        project_id = project.identifier
        team_id = team.identifier
        event_id = event.identifier

    hard_delete.hard_delete_older_than(datetime.timedelta(seconds=5))

    with DbSession() as session:
        assert session.scalars(select(Organisation)).all() == []
        assert session.scalars(select(Person)).all() == []

        kept_contact = session.get(Contact, contact_id)
        assert kept_contact is not None
        assert kept_contact.organisation_identifier is None
        assert kept_contact.person_identifier is None

        kept_project = session.get(Project, project_id)
        assert kept_project is not None
        assert kept_project.coordinator_identifier is None
        assert kept_project.participant == []

        kept_team = session.get(Team, team_id)
        assert kept_team is not None
        assert kept_team.organisation_identifier is None
        assert kept_team.member == []

        kept_event = session.get(Event, event_id)
        assert kept_event is not None
        assert kept_event.organiser_identifier is None
