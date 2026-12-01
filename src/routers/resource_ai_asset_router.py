from typing import Annotated

from fastapi import APIRouter, HTTPException, status, Path, Depends
from fastapi.responses import RedirectResponse

from authentication import get_user_or_none, KeycloakUser
from database.model.ai_asset.ai_asset import AIAsset
from versioning import Version
from .resource_router import ResourceRouter
from .untrusted_content import is_safe_content_url


class ResourceAIAssetRouter(ResourceRouter):
    def create(self, url_prefix: str, version: Version = Version.LATEST) -> APIRouter:
        default_kwargs = {
            "response_model_exclude_none": True,
            "deprecated": False,
            "tags": [self.resource_name_plural],
        }

        router = super().create(url_prefix, version)

        content_warning = (
            " The `content_url` is provided by the owner of the asset. It is not hosted, checked "
            "or endorsed by AIoD. Clients running on a server should not follow this redirect "
            "automatically; check the destination first."
        )
        content_responses: dict[int | str, dict] = {
            status.HTTP_303_SEE_OTHER: {
                "description": "Redirect to the `content_url` of the distribution."
            },
            status.HTTP_404_NOT_FOUND: {
                "description": "The asset has no distribution, or the distribution has no "
                "valid http(s) `content_url`."
            },
        }

        router.add_api_route(
            path=f"/{self.resource_name_plural}/{{identifier}}/content",
            endpoint=self.get_resource_content_func(default=True),
            name=self.resource_name,
            description=(
                "Redirect (HTTP 303) to the `content_url` of the first distribution of a "
                f"{self.resource_name}." + content_warning
            ),
            response_class=RedirectResponse,
            status_code=status.HTTP_303_SEE_OTHER,
            responses={
                **content_responses,
                status.HTTP_409_CONFLICT: {
                    "description": "The asset has more than one distribution; use "
                    "`/content/{distribution_idx}`."
                },
            },
            **default_kwargs,
        )

        router.add_api_route(
            path=f"/{self.resource_name_plural}/{{identifier}}/content/{{distribution_idx}}",
            endpoint=self.get_resource_content_func(default=False),
            name=self.resource_name,
            description=(
                "Redirect (HTTP 303) to the `content_url` of the distribution at index "
                f"`distribution_idx` of a {self.resource_name}." + content_warning
            ),
            response_class=RedirectResponse,
            status_code=status.HTTP_303_SEE_OTHER,
            responses={
                **content_responses,
                status.HTTP_400_BAD_REQUEST: {"description": "`distribution_idx` is out of range."},
            },
            **default_kwargs,
        )

        return router

    def get_resource_content_func(self, default: bool):
        """
        Returns a function to download the content from resources.
        This function returns a function (instead of being that function directly) because the
        docstring and the variables are dynamic, and used in Swagger.
        """

        def get_resource_content(
            identifier: Annotated[
                str, Path(description=f"The identifier of the {self.resource_name}")
            ],
            distribution_idx: Annotated[
                int,
                Path(description=f"The index of the distribution within the {self.resource_name}"),
            ],
            user: KeycloakUser | None = Depends(get_user_or_none),  # noqa: B008
        ):
            metadata: AIAsset = self.get_resource(
                identifier=identifier,
                schema="aiod",
                platform=None,
                user=user,
            )  # type: ignore

            distributions = metadata.distribution
            if not distributions:
                raise HTTPException(
                    status_code=status.HTTP_404_NOT_FOUND, detail="Distribution not found."
                )
            elif default and (len(distributions) > 1):
                raise HTTPException(
                    status_code=status.HTTP_409_CONFLICT,
                    detail=(
                        "Multiple distributions encountered. "
                        "Use another endpoint indicating the distribution index `distribution_idx` "
                        "at the end of the url for a specific distribution."
                    ),
                )
            elif distribution_idx >= len(distributions):
                raise HTTPException(
                    status_code=status.HTTP_400_BAD_REQUEST,
                    detail="Distribution index out of range.",
                )
            url = distributions[distribution_idx].content_url
            if not url:
                raise HTTPException(
                    status_code=status.HTTP_404_NOT_FOUND,
                    detail="This distribution has no content url.",
                )
            if not is_safe_content_url(url):
                # Links stored before content urls were checked on write may still be unsafe.
                raise HTTPException(
                    status_code=status.HTTP_404_NOT_FOUND,
                    detail="The content url of this distribution is not a valid http(s) url.",
                )

            return RedirectResponse(url=url, status_code=status.HTTP_303_SEE_OTHER)

        def get_resource_content_default(
            identifier: Annotated[
                str, Path(description=f"The identifier of the {self.resource_name}")
            ],
            user: KeycloakUser | None = Depends(get_user_or_none),  # noqa: B008
        ):
            return get_resource_content(identifier=identifier, distribution_idx=0, user=user)

        if default:
            return get_resource_content_default

        return get_resource_content
