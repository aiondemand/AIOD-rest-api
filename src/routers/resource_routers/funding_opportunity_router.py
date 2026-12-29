from database.model.news.funding_opportunity import FundingOpportunity, funding_opportunity_versions
from routers.resource_router import ResourceRouter


class FundingOpportunityRouter(ResourceRouter):
    @property
    def version(self) -> int:
        return 1

    @property
    def resource_name(self) -> str:
        return "funding_opportunity"

    @property
    def resource_name_plural(self) -> str:
        return "funding_opportunities"

    @property
    def resource_class(self) -> type[FundingOpportunity]:
        return FundingOpportunity


funding_opportunity_routers = {
    version: FundingOpportunityRouter(versioned_resource)
    for version, versioned_resource in funding_opportunity_versions.items()
}
