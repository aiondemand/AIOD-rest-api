# Changelog

Changes to the AIoD REST API, newest first. Sections with a time are pushes to the `aiodp-dev` branch; sections with only a date are production deployments.

## 2026-12-22 14:06 (UTC+02:00)

### Changed

- **`same_as`, `relevant_link`, `funding_link` and `registration_link` are checked like `content_url`.** On `POST` and `PUT`, each must be an `http` or `https` url with a public host name and without a username or password. Other values, such as `www.example.com` (no scheme), a url with a space before or after it, `javascript:` urls, or `localhost` and private IP addresses, return `422 Unprocessable Entity`, and nothing is changed. An empty `same_as`, `funding_link` or `registration_link` (`""`) counts as no link and is accepted. The descriptions of these fields and of `content_url` in `/openapi.json` state the rule. **Before deploying to production:** 16 stored links there would fail this check (without a scheme, not a url, or with a space around them). A `PUT` that sends them back unchanged returns `422`, so correct them first.

## 2026-12-22 13:52 (UTC+02:00)

### Fixed

- **The html cleaning keeps the markup of the texts migrated from AI4Europe.** These texts were approved with this markup, but the cleaning of 2026-12-01 removed it when they were saved. `<figure>` and `<figcaption>` are now kept, and so are these classes, only on these tags: `ai4europe-summary`, `ai4europe-summary--combined`, `ai4europe-lead`, `ai4europe-body` and `ai4europe-section-header` on `div`, `ai4europe-news--source` on `p`, and `ai4europe-media--copyright` and `ai4europe-media--contrast` on `figcaption`. Any other class is still removed, and so is any class on another tag. Texts that were already saved since 2026-12-01 do not get their markup back.

## 2026-12-18 12:46 (UTC+02:00)

### Changed

- The identifier of `POST /submissions/retract/{submission_identifier}` is an integer, like the one of `GET /submissions/{identifier}`: `/openapi.json` showed it as a string. An identifier that is not a number (e.g. `/submissions/retract/abc`) now answers `422 Unprocessable Entity`, like the `GET`; before, it answered `404 Not Found`, as if the submission did not exist.

### Fixed

- `POST` and `PUT /organisations/{identifier}/image` and `/projects/{identifier}/image` answer `404 Not Found` for an organisation or project that does not exist. Before, they answered `500 Internal Server Error`: the error handling of these routes failed on the `404`, because the resource it refers to was never found.
- **An asset can no longer link to itself.** A `PUT` with the asset's own identifier in `has_part`, `is_part_of`, `relevant_resource` or `relevant_to` now answers `422 Unprocessable Entity`, and nothing is changed. Before, it answered `200 OK`, and the asset could list itself on both sides (e.g. in `has_part` and `is_part_of`). Self-links that are already stored are not removed: they stay until the asset is saved without them.
- `POST /bookmarks` only accepts assets that the user can read. It answers `404 Not Found` for a deleted asset, also if the user bookmarked it before it was deleted, and `403 Forbidden` for a draft or submitted asset that the user may not see. Before, it answered `200 OK` and stored the bookmark. Bookmarks that are already stored are not removed: `GET /bookmarks` still lists them, and `DELETE /bookmarks` removes them.
- `GET /submissions?mode=oldest` sorts by date. Before, it had no sorting, so it was not guaranteed to return the submission that waits the longest. `oldest` and `newest` use the identifier to decide between submissions with the same date.

### Internal

- Tests no longer affect each other: a test that fails inside `logged_in_user` logs the user out, and the submission rate limit is reset before every test. Two tests that sort by date no longer fail when the system clock gives two requests the same time.

## 2026-12-18 12:21 (UTC+02:00)

### Added

- New `asset_identifier` filter on `GET /submissions`: only the submissions that hold that asset. With `mode=pending`, a client finds the submission to retract before it changes or deletes an asset under review, in one request. Before, it had to read the pending submissions one by one with `GET /submissions/{identifier}`. Administrators of the asset also find submissions that another user made, because they may retract them. Without the filter, the list does not change, and users still only see their own submissions (reviewers and platform administrators see all).

### Changed

- **`GET /assets/{identifier}` and `GET /search/{assets}` with `get_all=true` return image files only with `get_image=true`**, like `GET /organisations/{identifier}` and `GET /submissions/{identifier}`. Before, they always returned every image as base64: on staging, an organisation was 320,985 bytes through `/assets` and 1,017 bytes through `/organisations` (2026-11-03). A client that needs the files adds `get_image=true`, or uses `GET /organisations/{identifier}/image`. The deprecated `GET /agents/{identifier}`, `GET /ai_resources/{identifier}` and `GET /ai_assets/{identifier}` do the same.

### Fixed

- **Platform administrators can review submissions.** `POST /reviews` accepted users with the `admin_aiod_resources` role, and then refused all of them with "which you own", because that role gives write access to every asset. Now an administrator can review the assets of others. Nobody, administrator or not, can review an asset they own or can edit through the asset's own permissions. Administrators without the reviewer role can also see what to review: `GET /submissions` lists the submissions of all users, and `GET /submissions/{identifier}` returns them. Before, they only saw their own.
- `GET /user/{user}/resources` answers `404 Not Found` for an unknown subject identifier. Before, it answered `500`. When Keycloak refuses the user lookup, the `500` now names the missing role. **Deployment:** the service account of the API's Keycloak client (`service-account-aiod-api`) needs the role `view-users` of the client `realm-management`. Without it, the route answers `500` for every user. It was added on staging and production on 2026-12-17; dev already had it.
- The Logstash pipelines connect to the `host` and `port` of `[database]` in the configuration (`sqlserver:3306` by default). Before, they always connected to `aiod-metadata-catalogue-mysql-svc`, the Kubernetes service name of MySQL, which only worked in Docker Compose through a network alias of the MySQL service. The alias is removed: in a local setup, run `./scripts/build.sh` and `./scripts/up.sh`, or Logstash cannot reach MySQL. **Deployment:** on Kubernetes, the Logstash setup job needs the API's configuration, or it connects to `sqlserver`: mount the API's ConfigMap as `/app/config.override.toml` before the job runs an image with this change.
- **Every `500 Internal Server Error` is JSON with a `reference`**, like the other errors, and the log has the same reference with the error. Before, an unexpected error answered 21 bytes of plain text, so a user's report could not be found in the log.
- `GET /search/{assets}` answers `200` with no results when Elasticsearch has no index for the type, and `503 Service Unavailable` when Elasticsearch cannot be reached. Before, both answered `500`: on staging for services (its index was missing), on dev for every type (dev has no Elasticsearch).
- Assets with a very long text value (e.g. a long HTML description) are found by search. Elasticsearch rejected them: 2 news were missing on production, staging and dev. **Deployment:** the setup job (`es_logstash_setup`) updates the existing indices; restart Logstash afterwards to index the assets that were rejected.
- When the delete of an asset under review is refused, the message names the pending submission of the asset. Before, it could name an older submission, whose retraction fails. ([#761](https://github.com/aiondemand/AIOD-rest-api/issues/761), from [#762](https://github.com/aiondemand/AIOD-rest-api/pull/762))

### Internal

- The tests of the Elasticsearch setup can run from any folder. Before, they failed when `pytest` ran from the root of the repository.

### Documentation

- The API documentation describes every field that a client sends to create an asset. About 20 fields had no description, most of them shared by every asset type, e.g. `name`, `description`, `is_part_of`, `has_part`, `relevant_resource`, `relevant_to`, `license`, `distribution`, `content` and `location`. The descriptions are based on those of the upload template of the metadata catalogue. Only `aiod_entry` and the `copyright` and `description` of a distribution have no description yet.
- The upload guide explains how to find the pending submission of an asset. The authentication guide explains which submissions platform administrators can view and review.

## 2026-12-10 13:00 (UTC+02:00)

### Added

- New `date_made_public_after` filter (`yyyy-mm-dd`, inclusive) on `GET /search/{assets}`, like the one on the resource list endpoints. Search results with `get_all=false` now also return `aiod_entry.date_made_public`. The field is new in the search indices: after deploying, run `es_logstash_setup` and restart Logstash once. The setup adds the field to the existing indices, and Logstash fills it in for the assets that are already indexed when it starts. Until then, the filter returns no results.
- New `date_changed_after` filter (`yyyy-mm-dd`, inclusive) on the resource list endpoints and on `GET /search/{assets}`: the assets that were modified or made public since that date. It is meant for clients that keep a copy of the assets. `date_modified_after` and `date_made_public_after` in one request only return the assets that match both, so an asset that was edited on Monday and approved on Thursday is not in the result for Wednesday; a client had to send two requests and merge them.

### Changed

- **A `PUT` removes a nested object that is `null` or left out**, like every other field. This applies to `description`, `content`, `size`, `spatial_coverage`, and the `address` and `geo` of a location. Before, the stored object was kept and the API answered `200`: e.g. a contact moved to a new address without coordinates kept the coordinates of the old address, and a description could only be emptied (`{"plain": ""}`), never removed. Sending the object updates it, as before. `aiod_entry` is set by the server and is still kept when it is left out.
- The `includes_external_reference` URLs of resource bundles can be up to 2000 characters, like `relevant_link`. Before, the limit was 256.
- `GET /external_resources` is removed. It listed the external references of all resource bundles, including drafts, to anyone. It returns `[]` on production: no resource bundle has external references.

### Fixed

- `date_made_public` is only set by the first approval of an asset. It was documented as set once, but every approval overwrote it. No asset is affected: at the moment an asset cannot be approved twice.
- **`relevant_link` and `includes_external_reference` keep the case of URLs.** Before, the API stored them in lowercase, which breaks case-sensitive links: YouTube videos, Google Drive and Docs files, bit.ly links and file paths on GitHub. All 2,242 links on production are lowercase (2026-12-09). They stay lowercase until the asset is saved again with the original link: the database no longer contains their original case. Deployment: run the database migration `a4d81c6e2f97` (`alembic upgrade head`). It changes the empty `external_resource` table only.
- `POST /submissions/retract/{identifier}` returns `404 Not Found` for a submission that does not exist. Before, it answered `200 OK` with the error in the body (`{"status_code": 404, "detail": "Submission … not found."}`), so a client could not tell that nothing was retracted.
- **An asset can no longer be in two pending submissions.** Two submissions of the same asset at the same time (e.g. a double click, or a client that retries) both read the status `draft` before either was saved, so both were accepted. A review decision on one submission then changed the asset again when the other was decided: an accepted asset went back to draft, or edits made after a rejection were published without review. `POST /submissions` and `POST /v2/{assets}/submit/{identifier}` now lock the assets while their status is checked: the second request answers `400 Bad Request`. Two submissions with the same assets in a different order also answer `400` now, instead of `500` (a database deadlock). No asset on staging or production is in two pending submissions (2026-12-10).

### Documentation

- The Elasticsearch guide explains how to add a field to all search indices.

## 2026-12-07 16:53 (UTC+02:00)

Drafts can no longer be read through the generic endpoints, and the view statistics no longer list drafts or deleted assets. There are also size limits on what users send, so that a single user cannot make assets, submissions or requests arbitrarily large. All limits are in the new `[limits]` section of the configuration. None of the assets or submissions on production exceed them.

### Changed

- **Drafts can no longer be read through `GET /ai_resources/{identifier}`, `GET /ai_assets/{identifier}` and `GET /agents/{identifier}`.** These generic endpoints now apply the same check as `GET /{assets}/{identifier}`: for a draft or submitted asset they return `401 Unauthorized` without login and `403 Forbidden` for users who may not see it. Before, they returned any asset in full to anyone who knew its identifier. They also hide links from drafts, as the other endpoints do.
- **`GET /stats/top/{resource_type}` and `GET /stats/top/all` only list published assets that are not deleted.** Views are counted for every asset, including an owner's views of their own draft, so the most viewed identifiers included drafts, and deleted assets kept their place (e.g. only 4 of the top 10 datasets of My Library's "Trending" still existed). The views of a draft count once it is published.
- Only `GET` requests are counted as views. Before, every request to an asset that answered `200`, such as an owner's `PUT` or `DELETE`, was counted too.
- `GET /submissions/{identifier}` returns the image files of the submitted assets only with `get_image=true`, like `GET /organisations/{identifier}`. Before, it always returned all of them as base64. ([#757](https://github.com/aiondemand/AIOD-rest-api/issues/757), from [#758](https://github.com/aiondemand/AIOD-rest-api/pull/758))
- **Array fields have a maximum number of items on `POST` and `PUT`.** Every array field of every asset type (e.g. `keyword`, `alternate_name`, `contact`, `media`) accepts at most 100 items, and `has_part`, `is_part_of`, `relevant_resource`, `relevant_to` and `distribution` at most 1000. Requests with more items return `422 Unprocessable Entity`, naming the field. The limits apply to connectors too, can be changed with `[limits]` in the configuration, and are shown as `maxItems` in the request schemas. Responses are not limited, so assets stored with more items can still be read; a `PUT` on such an asset must stay within the limits. No asset on production exceeds them.
- **A submission contains at most 10 assets.** `POST /submissions` returns `422 Unprocessable Entity` when `asset_identifiers` has more than 10 identifiers (`[limits] max_assets_per_submission`), lists an identifier twice, or is empty. Before, empty submissions and duplicates were accepted, and there was no maximum. The largest submission on production had 4 assets.
- The deprecated `POST /v2/{assets}/submit/{identifier}` now has the same rate limit as `POST /submissions` (10 submissions per hour, connectors exempt). Before, it had none.
- **An organisation or project has at most 10 images.** `POST /organisations/{identifier}/image` and `POST /projects/{identifier}/image` return `409 Conflict` when the asset already has 10 images (`[limits] max_images_per_asset`). Before, any number of 1 MB images could be added. Replacing (`PUT`) and deleting images is unchanged. The most images on production is 4.
- **The images of an unpublished organisation or project are no longer public.** `GET /organisations/{identifier}/image` and `GET /projects/{identifier}/image` now apply the same check as `GET /organisations/{identifier}`: for a draft or submitted asset they return `401 Unauthorized` without login and `403 Forbidden` for users who may not see the asset. Before, anyone could download them.
- **A request body is at most 2 MB.** Larger requests are rejected with `413 Request Entity Too Large` before they are read: at once when `Content-Length` is larger, and as soon as the limit is passed for chunked requests (`[limits] max_request_bytes`). Before, the API read a body of any size into memory before checking it. An uploaded image is now also read only up to its 1 MB limit.
- The log message of a rejected request contains at most the first 1000 characters of its body, and no bytes of uploaded files. It is only built when it is logged: before, every `4xx` response copied and re-encoded the whole body, even with debug logging off.
- **An asset can receive at most 1000 links per link field from other assets.** `has_part`/`is_part_of` and `relevant_resource`/`relevant_to` are shown on both linked assets, so many assets could each add a link to the same asset without limit. A `POST` or `PUT` that adds a link to an asset whose matching field already has 1000 links (the `max_items` of that field) now returns `409 Conflict`, and nothing is stored. Links an asset already has can always be kept. Hidden links from drafts count too, since they are still stored and loaded. The most links any asset has on production is 526.

### Fixed

- `GET /stats/top/all` always returned an empty list, because `GET /stats/top/{resource_type}` also matched it, with `all` as the resource type.
- `GET /ai_resources/{identifier}` and the other generic endpoints raised an unhandled error instead of the intended `500` message when an asset's parent existed but the asset itself did not.

### Internal

- The local nginx accepts request bodies up to 2 MB (`client_max_body_size 2m`), the same as the API. Its default of 1 MB rejected an image upload of 1 MB.

### Documentation

- The upload guide lists the limits on request bodies, array fields, submissions, images and links between assets.

## 2026-12-06 11:30 (UTC+02:00)

### Changed

- **Published assets can no longer be changed by their owners.** This replaces the change of 2026-12-01, where an owner's edit set a published asset back to draft. A published asset is the version the reviewer accepted. `PUT /{assets}/{identifier}`, and adding, replacing or deleting an image of an organisation or project, now return `403 Forbidden` for a published asset, and nothing is changed. Platform administrators, users with the `update_<assets>` role (e.g. `update_datasets`) and the connector of the asset's own platform can still change it, and it stays published. Owners can still delete their published assets, and should contact the platform administrators if one needs a correction.
- Deleting an image of an organisation or project under submission now returns `403 Forbidden`, as adding or replacing one already did.
- **Links from unpublished assets are no longer shown on other assets.** `has_part`/`is_part_of` and `relevant_resource`/`relevant_to` are shown on both linked assets, so a draft could change what a published asset shows. A link is now only shown when the other asset is published, or when the viewer may see it anyway: its owners and the people they shared it with, platform administrators, and reviewers while it is under submission. A link from a draft therefore appears once the draft is accepted. This applies to `GET /{assets}`, `GET /{assets}/{identifier}`, `GET /assets/{identifier}`, `GET /user/resources`, `GET /submissions/{identifier}` and search with `get_all=true`. A `PUT` keeps the links its sender cannot see, so sending a `GET` response back does not remove them.

### Documentation

- The upload guide explains that published assets can no longer be changed by their owners, and when a link appears on the other asset. The notes for reviewers are updated.

## 2026-12-01 14:56 (UTC+02:00)

### Changed

- **Editing a published asset sets it back to draft** (replaced on 2026-12-06: published assets can no longer be changed by their owners). A review only covers the version the reviewer saw. When the owner edits a published asset with `PUT`, or adds or replaces the image of an organisation or project, its status changes from `PUBLISHED` to `DRAFT`. The asset is no longer public until it is submitted and accepted again. Connectors, platform administrators and users with the `update_<assets>` role (e.g. `update_datasets`) can still edit without changing the status.
- `content_url` is checked on `POST` and `PUT`. Every `content_url` in `distribution` and `media` must be an `http` or `https` url with a public host name and without a username or password. Other urls, such as `javascript:`, `data:` or `file:` urls, `localhost` or private, loopback and link-local IP addresses, return `422 Unprocessable Entity`. Domain names are not resolved, so clients that follow these urls must still protect themselves.
- The `html` of text fields, such as `description` and `content`, is cleaned on `POST` and `PUT` with an allowlist (`nh3`). Elements and attributes that can run code, such as `<script>`, `style` or `onerror`, are removed without an error. Formatting tags, links and images are kept. Links get `rel="noopener noreferrer nofollow"`.
- `GET /{assets}/{identifier}/content` and `/content/{distribution_idx}` return `404 Not Found` instead of redirecting when the distribution has no `content_url`, or when the stored url is not a valid `http(s)` url (for example, one stored before the check above). The OpenAPI documentation of these endpoints now describes the `303` redirect and the `400`, `404` and `409` responses, and warns that the url is provided by the asset owner.

### Fixed

- Requests no longer fail after MySQL restarts or closes an idle connection. Pooled database connections are now checked before use (`pool_pre_ping`) and reconnected if they are dead.
- Docker Compose: Logstash could not reach MySQL, because the Logstash templates use the Kubernetes service name of MySQL. The MySQL service now has the network alias `aiod-metadata-catalogue-mysql-svc`.

### Internal

- `connectors/fill-examples.sh` now also loads the example datasets.

### Documentation

- The upload guide describes the `content_url` and `html` checks, explains that editing a published asset sets it back to draft, and adds guidance for reviewers on checking links.
- The OpenAPI schema describes `content_url` and `html` as content provided by the asset owner.
- The Elasticsearch guide explains how to set the Logstash sync schedule in Docker Compose.

## 2026-10-30

### Added

- Assets now have a `date_made_public` field in `aiod_entry`: the date and time (UTC) the asset first became `PUBLISHED`. It is set when a reviewer accepts a submission or a connector publishes the asset, and never changes after that. A migration fills it in for assets that are already published, using the date their review was accepted, or `date_created` if they were never reviewed.
- New `date_made_public_after` filter (`yyyy-mm-dd`, inclusive) on the resource list endpoints.
- New `GET /user/{user}/resources` endpoint: platform administrators can list the assets another user administers, by username or Keycloak subject identifier. Other callers get `403 Forbidden`; an unknown user gives `404 Not Found`.
- Submissions now include `requestee_identifier`: the Keycloak identifier of the user who submitted the assets for review.
- The Logstash sync schedule can be configured with `LOGSTASH_SYNC_SCHEDULE` and `LOGSTASH_RM_SCHEDULE` in Docker Compose, or `setupJob.syncSchedule` and `setupJob.rmSchedule` in the Elasticsearch Helm chart.

### Changed

- **Search results now update hourly by default.** Changed assets sync to Elasticsearch on the hour and removed assets at half past; before, both ran every 5 seconds. Search results can lag the database by up to an hour. Use the schedule settings above to change this.
- Logstash closes idle MySQL connections (before, they stayed open for about 25 days), reads in pages of 1,000 rows, and handles empty `date_modified`/`date_deleted` values.
- Users whose token has no `username`, such as EGI Check-in users, are now shown by `preferred_username`, or by their subject identifier if that is missing too. Before, these requests failed.
- The database password is now read from the `MYSQL_ROOT_PASSWORD` environment variable first, then from the configuration file.
- Helm: Alembic migrations run as a pre-upgrade Job on every deploy. The API, MySQL and Elasticsearch now have resource requests and limits.

### Fixed

- Uploading an image larger than 65,535 bytes returned `500` on MySQL. The `binary_blob` columns are now `MEDIUMBLOB`, so images up to the endpoints' 1 MiB limit are stored. The migration changes 21 tables, and MySQL copies each table to do it. ([#755](https://github.com/aiondemand/AIOD-rest-api/issues/755))
- Accepted submissions now appear in search. The sync now also picks up assets by `date_made_public`, so assets published after review are no longer skipped. ([#763](https://github.com/aiondemand/AIOD-rest-api/issues/763))
- Fixed a connection-pool deadlock under concurrent requests. Checking for soft-deleted related assets during serialization now reuses the request's database session instead of opening a second one per item.
- The Docker image did not build because Debian 11 security packages return 404. The image now uses Debian 13 (trixie). The `mysql` command-line client in the new image verifies the server certificate; the API itself does not use that client. ([#748](https://github.com/aiondemand/AIOD-rest-api/issues/748))

### Internal

- Added a k6 load-test suite under `loadtest/`, with a Kubernetes job and an HTML report.
- Versioned tests now run in a fixed order, so the number of warnings is the same on every run. ([#749](https://github.com/aiondemand/AIOD-rest-api/issues/749))

## 2026-08-31

### Added

- Configurable per-user rate limits for asset uploads, using rolling windows and returning `429 Too Many Requests` when limits are exceeded. ([#661](https://github.com/aiondemand/AIOD-rest-api/issues/661))
- Configurable per-user rate limits for review submissions to protect the review pipeline from excessive requests. ([#663](https://github.com/aiondemand/AIOD-rest-api/issues/663))

### Changed

- `GET /submissions/{identifier}` now returns fully deserialized assets, including nested relationships, with updated OpenAPI schema documentation. ([#525](https://github.com/aiondemand/AIOD-rest-api/issues/525))
- Modernized datetime handling for Python 3.12+ compatibility and improved synchronization logic. ([#737](https://github.com/aiondemand/AIOD-rest-api/issues/737))
- Replaced `traceback.print_exc()` with `logging.exception()` in core exception handlers so tracebacks are captured by the logging pipeline. ([#739](https://github.com/aiondemand/AIOD-rest-api/issues/739))
- Added request-body capture to validation and HTTP exception logs to improve asset-upload diagnostics. ([#485](https://github.com/aiondemand/AIOD-rest-api/issues/485))
- Updated Docker Compose container names with project-specific prefixes to reduce naming collisions. ([#455](https://github.com/aiondemand/AIOD-rest-api/issues/455))

### Fixed

- Fixed repository initialization failures caused by missing modules, mismatched function signatures, and invalid example JSON data. ([#712](https://github.com/aiondemand/AIOD-rest-api/issues/712))
- Prevented deletion of assets pending review. Deletion now returns `403 Forbidden` until the submission is retracted, avoiding orphaned review requests. ([#652](https://github.com/aiondemand/AIOD-rest-api/issues/652))
- Standardized identifier columns using a shared `IDENTIFIER_TYPE` with case-sensitive `utf8mb3_bin` collation on MySQL, aligning fresh databases with migrated installations. ([#648](https://github.com/aiondemand/AIOD-rest-api/issues/648))
- Excluded soft-deleted assets from serialized relationships to prevent deleted resources from appearing in API responses. ([#636](https://github.com/aiondemand/AIOD-rest-api/issues/636))
- Enforced `Content-Type` validation on write requests. Missing or invalid headers now return `415 Unsupported Media Type` instead of silently ignoring updates. ([#622](https://github.com/aiondemand/AIOD-rest-api/issues/622))
- Improved asset deletion performance by replacing full-table scans in orphan-deletion triggers with targeted relationship checks and adding indexes to link columns. ([#553](https://github.com/aiondemand/AIOD-rest-api/issues/553))
- Resolved race conditions during concurrent term creation using savepoints, locking reads, and a consistent insertion order to avoid duplicate entries and deadlocks. ([#442](https://github.com/aiondemand/AIOD-rest-api/issues/442))
- Fixed configuration-write permission errors in the `es_logstash_setup` container by setting an explicit container user in Docker Compose. ([#224](https://github.com/aiondemand/AIOD-rest-api/issues/224))
- Preserved the requested API version when serializing nested resources and relationships. ([#633](https://github.com/aiondemand/AIOD-rest-api/issues/633))
- Preserved database result ordering when retrieving multi-table user resources, fixing pagination and sorting inconsistencies. ([#654](https://github.com/aiondemand/AIOD-rest-api/issues/654))
- Restored validation of mutually exclusive `person` and `organisation` references in contacts. Providing both now returns `400 Bad Request`; regression tests were re-enabled. ([#518](https://github.com/aiondemand/AIOD-rest-api/issues/518))
- Prevented empty strings from being stored as enum values during ingestion. ([#292](https://github.com/aiondemand/AIOD-rest-api/issues/292))

### Documentation

- Added a comprehensive repository README with setup and contributor onboarding instructions. ([#733](https://github.com/aiondemand/AIOD-rest-api/issues/733))
- Updated REST API documentation, upload guides, and migration guidance to reflect the replacement of `contact_details` on Person and Organisation with the generic `contacts` mapping at the AIResource level. ([#563](https://github.com/aiondemand/AIOD-rest-api/issues/563))

### Issues closed without code changes

The following issues were closed administratively and do not represent fixes delivered in this release:

- Connector directory isolation: closed because connectors are not currently used. ([#488](https://github.com/aiondemand/AIOD-rest-api/issues/488))
- Zenodo dataset import failure: closed because connectors are not currently used. ([#456](https://github.com/aiondemand/AIOD-rest-api/issues/456))
- Platform validation endpoint: closed because there are currently no plans to add new platforms. ([#308](https://github.com/aiondemand/AIOD-rest-api/issues/308))
