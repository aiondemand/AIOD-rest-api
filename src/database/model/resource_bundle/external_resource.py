from sqlalchemy import Column, String
from sqlmodel import Field, SQLModel

from database.model.ai_resource.relevantlink import MAX_URL_LENGTH


# Not a NamedRelation: URLs may be longer than its 256 characters and may be case sensitive.
class ExternalResource(SQLModel, table=True):  # type: ignore [call-arg]
    """
    Stores external resources (URLs).
    """

    __tablename__ = "external_resource"
    identifier: int = Field(default=None, primary_key=True)
    name: str = Field(
        sa_column=Column(
            String(length=MAX_URL_LENGTH),  # no collation: links may be case sensitive
            nullable=False,
        ),
        description="The URL of an external resource.",
    )
