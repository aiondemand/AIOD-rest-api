from typing import Type

from database.model.named_relation import create_taxonomy, Taxonomy

FundingOpportunityType: Type[Taxonomy] = create_taxonomy(
    class_name="FundingOpportunityType",
    table_name="funding_opportunity_type",
    plural_name="funding opportunity types",
)
