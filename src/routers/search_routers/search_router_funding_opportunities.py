from database.model.news.funding_opportunity import FundingOpportunity
from routers.search_router import SearchRouter


class SearchRouterFundingOpportunities(SearchRouter[FundingOpportunity]):
    @property
    def es_index(self) -> str:
        return "funding_opportunity"

    @property
    def resource_name_plural(self) -> str:
        return "funding_opportunities"

    @property
    def resource_class(self):
        return FundingOpportunity

    @property
    def extra_indexed_fields(self) -> set[str]:
        return {"headline", "alternative_headline", "announcement_page"}
