# Changelog

Changes to the AIoD REST API, grouped by production deployment date.

## 2026-10-30

### Added

- New `FundingOpportunity` resource, inheriting the news fields and adding funder, type, opening/closing dates, contribution range, announcement page, and submission platform. ([#295](https://github.com/aiondemand/AIOD-rest-api/issues/295))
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
