import datetime
from typing import Annotated

from fastapi import Query, Depends
from pydantic import BaseModel
from sqlmodel import Field


class ResourceFilters(BaseModel):
    """Resource filters used in GET endpoints"""

    date_modified_after: datetime.date | None = Field(
        Query(
            description="Get only resources modified after this date (yyyy-mm-dd, inclusive).",
            default=None,
        )
    )
    date_modified_before: datetime.date | None = Field(
        Query(
            description="Get only resources modified before this date (yyyy-mm-dd, exclusive).",
            default=None,
        )
    )
    date_made_public_after: datetime.date | None = Field(
        Query(
            description="Get only resources made public after this date (yyyy-mm-dd, inclusive).",
            default=None,
        )
    )
    date_changed_after: datetime.date | None = Field(
        Query(
            description="Get only resources that were modified or made public after this date "
            "(yyyy-mm-dd, inclusive). Use this filter to keep a copy of the resources up to "
            "date: `date_modified_after` and `date_made_public_after` together only return "
            "the resources that match both.",
            default=None,
        )
    )


ResourceFiltersParams = Annotated[ResourceFilters, Depends(ResourceFilters)]
