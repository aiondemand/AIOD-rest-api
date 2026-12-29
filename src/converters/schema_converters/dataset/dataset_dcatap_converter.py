import re
from typing import Type

from sqlmodel import Session

from converters.schema.dcat import (
    DcatApWrapper,
    DcatAPDataset,
    VCardIndividual,
    DcatAPIdentifier,
    DcatAPDistribution,
    SpdxChecksum,
    DcatAPObject,
    XSDDateTime,
)
from converters.schema_converters.schema_converter import SchemaConverter
from database.model.agent.contact import Contact
from database.model.ai_asset.distribution import Distribution
from database.model.dataset.dataset import Dataset


class DatasetConverterDcatAP(SchemaConverter[Dataset, DcatApWrapper]):
    """
    Convert an AIoD Dataset into a dcat-ap json-ld representation.
    """

    @property
    def to_class(self) -> Type[DcatApWrapper]:
        return DcatApWrapper

    def convert(self, session: Session, aiod: Dataset) -> DcatApWrapper:
        release_date = (
            XSDDateTime(value_=aiod.date_published) if aiod.date_published is not None else None
        )
        update_date = XSDDateTime(value_=aiod.aiod_entry.date_modified)

        if aiod.description and aiod.description.plain:
            description = aiod.description.plain
        elif aiod.description and aiod.description.html:
            description = aiod.description.html
        else:
            description = None
        dataset = DcatAPDataset(
            id_=aiod.identifier,
            description=description,
            title=aiod.name,
            keyword=[k.name for k in aiod.keyword],
            landing_page=[aiod.same_as] if aiod.same_as is not None else [],
            release_date=release_date,
            update_date=update_date,
            version=aiod.version,
        )
        graph: list[DcatAPObject] = [dataset]
        for contact in filter(None, map(_vcard, aiod.contact)):
            graph.append(contact)
            dataset.contact_point = [DcatAPIdentifier(id_=contact.id_)]
        for creator in filter(None, map(_vcard, aiod.creator)):
            if creator.id_ not in {obj.id_ for obj in graph}:
                graph.append(creator)
            dataset.creator = [DcatAPIdentifier(id_=creator.id_)]

        for aiod_distribution in aiod.distribution:
            # DCAT-AP requires an access url, so a file without one cannot be a distribution.
            if aiod_distribution.content_url is None:
                continue
            if (checksum := _checksum(aiod_distribution)) is not None:
                graph.append(checksum)
            distribution = DcatAPDistribution(
                id_=aiod_distribution.content_url,
                title=aiod_distribution.name,
                access_url=aiod_distribution.content_url,
                checksum=DcatAPIdentifier(id_=checksum.id_) if checksum is not None else None,
                download_url=aiod_distribution.content_url,
                description=aiod_distribution.description,
                format=aiod_distribution.encoding_format,
                license=aiod.license.name if aiod.license else None,  # type: ignore[attr-defined]
            )
            dataset.distribution.append(DcatAPIdentifier(id_=aiod_distribution.content_url))
            graph.append(distribution)
        return DcatApWrapper(graph_=graph)


def _vcard(contact: Contact) -> VCardIndividual | None:
    """A vcard requires a name, so there is none for a contact without any name."""
    name = contact.name or contact.contact_name
    # contact_name does not read the `name` of the linked person or organisation.
    if not name and (linked := contact.organisation or contact.person):
        name = linked.name
    if not name:
        return None
    return VCardIndividual(id_=_replace_special_chars("individual_{}".format(name)), fn=name)


def _checksum(distribution: Distribution) -> SpdxChecksum | None:
    """A checksum cannot be verified without knowing its algorithm, so both are required."""
    if distribution.checksum is None or distribution.checksum_algorithm is None:
        return None
    return SpdxChecksum(
        id_=distribution.checksum,
        algorithm=distribution.checksum_algorithm,
        checksumValue=distribution.checksum,
    )


def _replace_special_chars(name: str) -> str:
    """Replace special characters with underscores.

    Args:
        name: a name of a json-ld object.

    Returns:
        a sanitized version of the name
    """
    return re.sub("[^A-Za-z0-9]", "_", name)
