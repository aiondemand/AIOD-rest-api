from sqlalchemy import DDL, text
from sqlmodel import Session

from database.deletion.triggers import (
    create_delete_triggers,
    create_identifier_synchronization_triggers,
    drop_managed_triggers,
)
from database.model.concept.concept import AIoDConcept
from database.session import EngineSingleton


def _trigger_sql(session: Session, name: str) -> str | None:
    row = session.execute(
        text("SELECT sql FROM sqlite_master WHERE type = 'trigger' AND name = :name"),
        {"name": name},
    ).first()
    return None if row is None else row[0]


def test_modified_deletion_triggers_are_recreated():
    engine = EngineSingleton().engine
    with Session(engine) as session:
        trigger_name = session.execute(
            text(
                "SELECT name FROM sqlite_master "
                "WHERE type = 'trigger' AND name LIKE 'delete_%' LIMIT 1"
            )
        ).scalar_one()
        session.execute(DDL(f"DROP TRIGGER IF EXISTS {trigger_name}"))
        session.execute(
            DDL(
                f"""
                CREATE TRIGGER {trigger_name}
                AFTER DELETE ON dataset
                BEGIN
                    SELECT 1;
                END;
                """
            )
        )
        session.commit()
        stale_sql = _trigger_sql(session, trigger_name)
        assert stale_sql is not None
        assert "SELECT 1" in stale_sql

        drop_managed_triggers(session)
        for trigger in create_delete_triggers(AIoDConcept):
            session.execute(trigger)
        for trigger in create_identifier_synchronization_triggers(dialect="sqlite"):
            session.execute(trigger)
        session.commit()

        updated_sql = _trigger_sql(session, trigger_name)
        assert updated_sql is not None
        assert "SELECT 1" not in updated_sql
