import base64
from datetime import datetime
from typing import Type

from fastapi.encoders import jsonable_encoder
from pydantic import create_model, validator
from sqlalchemy import Column, ForeignKey, LargeBinary
from sqlalchemy.dialects import mysql
from sqlmodel import Field

from database.model.concept.concept import AIoDConceptBase
from database.model.field_length import LONG, NORMAL, SHORT
from database.identifiers import IDENTIFIER_TYPE


class DistributionBase(AIoDConceptBase):
    checksum: str | None = Field(
        description="The value of a checksum algorithm ran on this content.",
        max_length=LONG,
        schema_extra={
            "example": "e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855"
        },
    )
    checksum_algorithm: str | None = Field(
        description="The checksum algorithm.", max_length=SHORT, schema_extra={"example": "sha256"}
    )
    copyright: str | None = Field(
        max_length=NORMAL,
        schema_extra={"example": "2010-2020 Example Company. All rights reserved."},
    )
    content_url: str | None = Field(
        description="The http(s) url of the content. It is provided by the owner of the asset and "
        "points to a location outside of AIoD, which AIoD does not control. It must be an http "
        "or https url with a public host name and without a username or password.",
        max_length=LONG,
        schema_extra={"example": "https://www.example.com/dataset/file.csv"},
    )
    content_size_kb: int | None = Field(
        description="The size of the file in kilobytes.", schema_extra={"example": 10000}
    )
    date_published: datetime | None = Field(
        description="The datetime (utc) on which this Distribution was first published on an "
        "external platform. ",
        default=None,
        schema_extra={"example": "2022-01-01T15:15:00.000"},
    )
    description: str | None = Field(
        max_length=LONG, schema_extra={"example": "Description of this file."}
    )
    encoding_format: str | None = Field(
        description="The mimetype of this file.",
        max_length=NORMAL,
        schema_extra={"example": "text/csv"},
    )
    name: str | None = Field(
        description="The name of the file.",
        max_length=NORMAL,
        schema_extra={"example": "Name of this file."},
    )
    technology_readiness_level: int | None = Field(
        description="The technology readiness level (TRL) of the distribution. TRL 1 is the "
        "lowest and stands for 'Basic principles observed', TRL 9 is the highest and "
        "stands for 'actual system proven in operational environment'.",
        schema_extra={"example": 1},
    )
    # Currently, only organisation accepts this field, potentially to store images (ex. organisation logo).  # noqa: E501
    binary_blob: bytes | None = Field(
        default=None,
        description=(
            "Binary blob for storing image (or other type of media) data. "
            "You may not set this property directly, set it indirectly through dedicated "
            "endpoints such as /organisations/{identifier}/image instead."
        ),
        # On MySQL, LargeBinary is a BLOB of at most 65,535 bytes. The image endpoints accept up
        # to 1 MiB, so MySQL gets a MEDIUMBLOB (up to 16 MiB).
        sa_column=Column(LargeBinary().with_variant(mysql.MEDIUMBLOB(), "mysql")),
    )

    @validator("binary_blob", pre=True, always=True)
    def decode_string_to_bytes(cls, v) -> bytes | None:
        if v is None or isinstance(v, bytes):
            return v
        if not isinstance(v, str):
            raise TypeError("`binary_blob` can only be bytes, str, or None.")
        return base64.b64decode(v)

    def dict(self, *args, **kwargs):
        # Defining it as a `Config` does not work for some reason.
        item_dict = super().dict(*args, **kwargs)
        item = jsonable_encoder(
            item_dict, custom_encoder={bytes: lambda v: base64.b64encode(v).decode("utf-8")}
        )
        return item


def distribution_factory(table_from: str, distribution_name="distribution") -> Type:
    name = f"{distribution_name}_{table_from}"
    DistributionORM = create_model(
        name,
        __base__=(DistributionBase,),
        __cls_kwargs__={"table": True},
        identifier=(int | None, Field(primary_key=True)),
        asset_identifier=(
            str | None,
            Field(
                sa_column=Column(
                    IDENTIFIER_TYPE,
                    ForeignKey(table_from + ".identifier", ondelete="CASCADE"),
                )
            ),
        ),
    )
    # Pydantic will issue a warning for non-default dunder attributes, so we add it after creation
    DistributionORM.__tablename__ = name
    return DistributionORM


class Distribution(DistributionBase):
    """All or part of an AIAsset in downloadable form"""
