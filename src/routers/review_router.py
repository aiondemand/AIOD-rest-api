import datetime
import enum
from routers.resource_routers import versioned_routers

from http import HTTPStatus
from typing import Sequence, Literal, cast, Any

from fastapi import APIRouter, HTTPException, Depends, Query
from sqlmodel import select, Session
from starlette import status

from authentication import KeycloakUser, get_user_or_raise
from database.authorization import (
    PermissionType,
    register_user,
    user_can_administer,
    user_is_granted,
)
from database.session import DbSession, get_session
from database.review import (
    Submission,
    Review,
    SubmissionView,
    SubmissionBase,
    ReviewCreate,
    Decision,
    SubmissionCreate,
    AssetReview,
)
from database.model.concept.aiod_entry import EntryStatus, AIoDEntryORM
from database.model.concept.concept import AIoDConcept
from routers.helper_functions import get_router_by_type
from routers.resource_router import lock_entry_for_submission
from routers.link_visibility import hide_unpublished_links
from database.model.helper_functions import get_asset_type_by_abbreviation
from dependencies.rate_limiter import check_submission_rate_limit
from versioning import Version


def _may_review(user: KeycloakUser) -> bool:
    """Whether the user may see and review the submissions of all users."""
    return user.is_reviewer or user.is_admin


def create(url_prefix: str, version: Version) -> APIRouter:
    router = APIRouter()

    router.post(
        "/submissions/retract/{submission_identifier}",
        tags=["Reviewing"],
        description="Retract an asset under review, setting its status to 'draft'.",
    )(retract_submission)

    @router.get(
        "/submissions/{identifier}",
        tags=["Reviewing"],
        description="Retrieve a specific submission.",
        response_model=SubmissionView,
    )
    def get_submission(
        identifier: int,
        get_image: bool = Query(False, description="Include image bytes in response?"),
        user: KeycloakUser = Depends(get_user_or_raise),  # noqa: B008
        session: Session = Depends(get_session),  # noqa: B008
    ) -> Any:
        submission = session.get(Submission, identifier)
        if not submission:
            raise HTTPException(
                status_code=HTTPStatus.NOT_FOUND,
                detail=f"No submission with identifier {identifier} found.",
            )
        if not _may_review(user) and submission.requestee_identifier != user._subject_identifier:
            raise HTTPException(
                status_code=HTTPStatus.FORBIDDEN,
                detail=f"You do not have permission to view submission "
                f"with identifier {identifier}.",
            )

        # GET THE CONVERTERS FOR THIS VERSION
        orm_to_read = {
            r.resource_class.__tablename__: r.orm_to_read
            for r in versioned_routers.get(version, [])
        }

        # APPLY CONVERTERS TO EACH ASSET
        deserialized_assets = []
        for asset in submission.assets:
            converter = orm_to_read.get(asset.__tablename__)
            if converter:
                deserialized_assets.append(converter(asset))
            else:
                deserialized_assets.append(asset)
        hide_unpublished_links(session, deserialized_assets, user)

        # REMOVE IMAGE BYTES UNLESS REQUESTED
        if not get_image:
            for asset in deserialized_assets:
                for media in getattr(asset, "media", None) or []:
                    media.binary_blob = None

        return SubmissionView(
            identifier=submission.identifier,
            request_date=submission.request_date,
            comment=submission.comment,
            requestee_identifier=submission.requestee_identifier,
            reviews=submission.reviews,
            assets=deserialized_assets,
        )

    router.get(
        "/submissions",
        tags=["Reviewing"],
        description="List the submissions for review. Reviewers and platform administrators "
        "see the submissions of all users, other users see only their own. With "
        "`asset_identifier`, only the submissions that hold that asset are listed, and "
        "administrators of the asset also see those that another user made.",
        response_model=Sequence[SubmissionBase],
    )(list_submissions)

    router.post(
        "/reviews",
        tags=["Reviewing"],
        description="Review an asset.",
        response_model=Review,
    )(_review_resource)

    router.post(
        path="/submissions",
        tags=["Reviewing"],
        description="Submit an asset for review.",
    )(_submit_resource)

    return router


class ListMode(enum.StrEnum):
    OLDEST = enum.auto()
    NEWEST = enum.auto()
    ALL = enum.auto()
    PENDING = enum.auto()
    COMPLETED = enum.auto()


def _filter_submissions(
    submissions: Any,
    *,
    from_requestee: str | None,
    asset_identifier: str | None,
) -> Any:
    if from_requestee is not None:
        submissions = submissions.where(Submission.requestee_identifier == from_requestee)
    if asset_identifier is not None:
        holds_asset = (
            select(1)
            .where(
                AssetReview.review_identifier == Submission.identifier,
                AssetReview.asset_identifier == asset_identifier,
            )
            .exists()
        )
        submissions = submissions.where(holds_asset)
    return submissions


def _get_single_submission(
    *,
    which: Literal[ListMode.NEWEST, ListMode.OLDEST],
    from_requestee: str | None = None,
    asset_identifier: str | None = None,
) -> Submission | None:
    with DbSession() as session:
        has_review = select(1).where(Submission.identifier == Review.submission_identifier).exists()
        submissions = select(Submission).where(~has_review)
        # The identifier decides between submissions with the same date
        order = (Submission.request_date, Submission.identifier)
        if which == ListMode.NEWEST:
            submissions = submissions.order_by(*(column.desc() for column in order))  # type: ignore[attr-defined]
        else:
            submissions = submissions.order_by(*order)
        submissions = _filter_submissions(
            submissions, from_requestee=from_requestee, asset_identifier=asset_identifier
        )
        return session.scalars(submissions).first()


def _get_submissions_by_state(
    *,
    which: Literal[ListMode.COMPLETED, ListMode.PENDING, ListMode.ALL],
    from_requestee: str | None = None,
    asset_identifier: str | None = None,
) -> Sequence[Submission]:
    with DbSession() as session:
        has_review = select(1).where(Submission.identifier == Review.submission_identifier).exists()
        submissions = select(Submission)
        if which == ListMode.PENDING:
            submissions = submissions.where(~has_review)
        if which == ListMode.COMPLETED:
            submissions = submissions.where(has_review)
        submissions = _filter_submissions(
            submissions, from_requestee=from_requestee, asset_identifier=asset_identifier
        )
        return session.scalars(submissions).all()


def _can_administer_submitted_asset(user: KeycloakUser, asset_identifier: str) -> bool:
    """Whether the user is an administrator of this asset, and the asset was ever submitted."""
    with DbSession() as session:
        query = (
            select(AIoDEntryORM)
            .join(AssetReview, AssetReview.aiod_entry_identifier == AIoDEntryORM.identifier)
            .where(AssetReview.asset_identifier == asset_identifier)
        )
        aiod_entry = session.scalars(query).first()
        return aiod_entry is not None and user_can_administer(user, aiod_entry)


def list_submissions(
    mode: ListMode = ListMode.NEWEST,
    asset_identifier: str | None = Query(  # noqa: B008
        default=None,
        description="Optional. Only list the submissions that hold the asset with this "
        "identifier. Use it with `mode=pending` to find the submission to retract before "
        "the asset can be changed or deleted.",
        examples=["pub_n8DhfFgMYv4beBnVurHa13ZS"],
    ),
    user: KeycloakUser = Depends(get_user_or_raise),  # noqa: B008
) -> Sequence[Submission]:
    # Administrators of an asset may retract its submission, also if another user made it (see
    # retract_submission), so they must be able to find it.
    sees_all_users = _may_review(user) or (
        asset_identifier is not None and _can_administer_submitted_asset(user, asset_identifier)
    )
    user_filter = None if sees_all_users else user._subject_identifier
    # mypy does not do type narrowing properly: https://github.com/python/mypy/issues/12535
    if mode in [ListMode.NEWEST, ListMode.OLDEST]:
        submission = _get_single_submission(
            which=mode,  # type: ignore[arg-type]
            from_requestee=user_filter,
            asset_identifier=asset_identifier,
        )
        return [submission] if submission else []
    if mode in [ListMode.PENDING, ListMode.COMPLETED, ListMode.ALL]:
        return _get_submissions_by_state(
            which=mode,  # type: ignore[arg-type]
            from_requestee=user_filter,
            asset_identifier=asset_identifier,
        )
    raise ValueError(f"`mode` should be one of {ListMode!r} but is {mode!r}.")

    return submission


def _submit_resource(
    submission: SubmissionCreate,
    user: KeycloakUser = Depends(get_user_or_raise),  # noqa: B008
    _rate_check: None = Depends(check_submission_rate_limit),
):
    id_to_type = {
        identifier: get_asset_type_by_abbreviation().get(identifier.split("_")[0])
        for identifier in submission.asset_identifiers
    }
    invalid_identifier = next(
        (identifier for identifier, type_ in id_to_type.items() if type_ is None), None
    )
    if invalid_identifier:
        raise HTTPException(
            status_code=HTTPStatus.UNPROCESSABLE_ENTITY,
            detail=f"{invalid_identifier} is not a valid resource identifier.",
        )

    with DbSession() as session:
        review_request = Submission(
            requestee_identifier=user._subject_identifier,
            comment=submission.comment,
        )
        # Lock the assets in a fixed order: concurrent submissions of the same assets in a
        # different order would deadlock while waiting for each other's locks.
        for identifier, asset_type in sorted(id_to_type.items()):
            router = get_router_by_type()[cast(type[AIoDConcept], asset_type)]
            resource = router._retrieve_resource(identifier=identifier, session=session)  # type: ignore
            lock_entry_for_submission(session, resource.aiod_entry)

            if not resource.aiod_entry.status == EntryStatus.DRAFT:
                msg = (
                    f"Cannot submit {router.resource_name} {identifier} "
                    f"since it has '{resource.aiod_entry.status}' status."
                )
                raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=msg)

            if not user_can_administer(user, resource.aiod_entry):
                # Could choose to instead give same error as if resource does not exist.
                msg = f"You do not have permission to submit {router.resource_name} {identifier}."
                raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail=msg)

            resource.aiod_entry.status = EntryStatus.SUBMITTED
            review_request._assets.append(
                AssetReview(
                    asset_identifier=resource.identifier,
                    aiod_entry_identifier=resource.aiod_entry.identifier,
                )
            )
        session.add(review_request)
        session.commit()
        return {"submission_identifier": review_request.identifier}


def _review_resource(
    review: ReviewCreate,
    user: KeycloakUser = Depends(get_user_or_raise),  # noqa: B008
    session: Session = Depends(get_session),  # noqa: B008
):
    if not _may_review(user):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="You must have reviewing privileges to use this endpoint.",
        )

    submission = session.get(Submission, review.submission_identifier)
    if submission is None:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"No submission with identifier {review.submission_identifier} found.",
        )
    if not submission.is_pending:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Submission is no longer pending review, no new decision may be made.",
        )
    register_user(user, session)

    for asset_to_review in submission._assets:
        aiod_entry = cast(
            AIoDEntryORM, session.get(AIoDEntryORM, asset_to_review.aiod_entry_identifier)
        )
        # Ownership comes from the asset's permissions only: the admin role gives write
        # access to every asset, and would otherwise keep every administrator from reviewing.
        if user_is_granted(user, aiod_entry, at_least=PermissionType.WRITE):
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail=(
                    f"Review request contains asset {asset_to_review.asset_identifier!r}, "
                    "which you own or can edit. You do not have permission to review your "
                    "own assets."
                ),
            )

        if review.decision == Decision.ACCEPTED:
            new_status = EntryStatus.PUBLISHED
            if aiod_entry.date_made_public is None:  # Set once: when it first became public
                aiod_entry.date_made_public = datetime.datetime.now(datetime.UTC)
        else:
            new_status = EntryStatus.DRAFT
        aiod_entry.status = new_status

    review = Review(
        reviewer_identifier=user._subject_identifier,
        comment=review.comment,
        decision=review.decision,
        submission_identifier=submission.identifier,
    )
    session.add(review)
    session.commit()
    return review


def retract_submission(
    submission_identifier: int,
    user: KeycloakUser = Depends(get_user_or_raise),  # noqa: B008
):
    with DbSession() as session:
        submission = session.get(Submission, submission_identifier)
        if submission is None:
            raise HTTPException(
                status_code=HTTPStatus.NOT_FOUND,
                detail=f"Submission {submission_identifier} not found.",
            )

        if not submission.is_pending:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Cannot retract this submission, as it is not under review.",
            )

        if not any(
            user_can_administer(user, session.get(AIoDEntryORM, a.aiod_entry_identifier))
            for a in submission._assets
        ):
            msg = "You must be administrator of at least one asset in the review to retract the submission."  # noqa: E501
            raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail=msg)

        retraction = Review(
            decision=Decision.RETRACTED,
            reviewer_identifier=user._subject_identifier,
            submission_identifier=submission.identifier,
        )
        for asset in submission.assets:
            asset.aiod_entry.status = EntryStatus.DRAFT
        session.add(retraction)
        session.commit()
        return {
            "review_identifier": retraction.identifier,
            "submission_identifier": submission.identifier,
            "decision": retraction.decision,
        }
