# Contributing

You're looking to contribute to the AI-on-Demand metadata catalogue, that's great!
AI-on-Demand is an open project and we welcome contributions by all, no matter their experience or background.

## Types of Contributions
There are many types of contributions to be made to the metadata catalogue, and this section
covers a non-exhaustive list. If you find something that's not outlined here, just reach out to us!

### No Code
Good examples for contributions that do not require any coding include:

 - Giving [our GitHub repository](https://github.com/aiondemand/AIOD-rest-api) a star ⭐️
 - [Helping people on the GitHub issue tracker](#helping-people-on-github) 🤝
 - [Reporting bugs](#reporting-bugs) 🐛

### Documentation
You can help improve our documentation by correcting mistakes, such as typos, adding clarifications,
or even adding new sections. For small changes, documentation can be edited directly on GitHub by
finding the related markdown file and clicking the pencil icon in the top-right corner (✐).

If you intend to make bigger changes, please first open a new issue the documents the suggested change.
That way, we can give you feedback before you write, and verify that it is actually a change we would be interested in adopting.
For big changes, we also recommend you to follow the instructions on ["Setting up a development environment"](#setting-up-a-development-environment)
so that you can render the changed documentation locally.

### Code
For code changes, please first coordinate with the developers on what you will work on.
You can do this by either leaving a comment on an existing issue that you would like to help with,
or by opening a new issue proposing your change. By first communicating with the developers, they
can let you know ahead of time whether or not the change is wanted, make sure they have time to
support you, and provide any feedback. We really want to avoid a scenario where you may work hard on a contribution
only to find out that it is not in line with the vision of the project and thus will not be accepted.
When starting your first code contribution, visit the ["Setting up a development environment"](#setting-up-a-development-environment)
section for more information on how to get started.

## Helping people on GitHub
Helping people on the [GitHub issue tracker](https://github.com/aiondemand/AIOD-rest-api/issues) just requires a GitHub account.
You can help by people by answering their questions, or weighing in on discussions.
Even if you do not have an answer, you can verify that you can reproduce the behavior they report or
ask clarifying questions to make their bug report better (see also ["Reporting Bugs"](#reporting-bugs)).
This helps the core contributors resolve the issue with more ease and is hugely appreciated.
As always, please be kind and patient with others.

## Reporting Bugs
When you find a bug and want to report it, the first step is to check that it has not already been reported.
Use the search functionality of the GitHub issue tracker to find identical or related issues.
If your issue or bug has already been reported, please do not open a new issue.
Instead, either "upvote" the original report by leaving a 👍 reaction or,
if you have additional information which may be relevant to the discussion, leave a comment on that issue.

If your bug isn't reported yet, create a new issue.
Provide a clear explanation of the expected behavior and the observed behavior, and explain why you think this is a bug.
Add instructions on how to reproduce the expected behavior through a [Minimal Reproducible Example](https://stackoverflow.com/help/minimal-reproducible-example).
Without it, it may be very hard for contributors to solve the issue (or may not even understand it).

## Setting up a development environment

These steps run the whole metadata catalogue on your computer with your local code:
the REST API, its MySQL database, Keycloak for logins, and Elasticsearch with Logstash for `/search`.

### Prerequisites

- [Git](https://git-scm.com/downloads).
- [Docker](https://docs.docker.com/get-docker/) with Docker Compose 2.21 or higher.
  The services use about 4.5 GB of memory: on Docker Desktop, give Docker at least 6 GB
  (Settings → Resources).
- Python 3.11 or higher, to run the tests and the pre-commit hooks.
- Free ports on your computer: 80 (nginx), 8000 (REST API), 8080 (Keycloak), 9200 and 9300 (Elasticsearch),
  and 5001, 5044 and 9600 (Logstash). To use other ports, set the `AIOD_*_PORT` variables of `.env` in your `override.env`.

### Cloning
If you have write access to this repository, clone it:

```commandline
git clone https://github.com/aiondemand/AIOD-rest-api.git
cd AIOD-rest-api
```

If you do not have write access, first [fork it](https://docs.github.com/en/pull-requests/collaborating-with-pull-requests/working-with-forks/fork-a-repo),
and clone your fork instead (substituting `USERNAME` for your GitHub username):

```commandline
git clone https://github.com/USERNAME/AIOD-rest-api.git
```

### Configuration
Create an `override.env` file in the project's root directory. It overrides `.env` and is not committed.

```.env
# Mount ./src into the containers, and start nginx so the API is served on http://localhost
USE_LOCAL_DEV=true

# Optional: sync the database to Elasticsearch every 5 seconds instead of every hour,
# so that /search shows your changes quickly
LOGSTASH_SYNC_SCHEDULE="*/5 * * * * *"
LOGSTASH_RM_SCHEDULE="*/5 * * * * *"
```

Without `USE_LOCAL_DEV=true`, the containers run the code that was copied into the image when it was built,
and nginx does not start: `http://localhost` then does not answer, only the API on port 8000 does.

Settings of the REST API itself go in `src/config.override.toml`, which overrides `src/config.default.toml`.
For example, to restart the API automatically when you save a file:

```toml
[dev]
reload = true
```

### Starting the services
Build the images, then start the services:

```commandline
./scripts/build.sh
./scripts/up.sh
```

The first start takes a few minutes: the database and the search indices are created, and Keycloak imports its users.
Check that everything runs with `docker ps`: `apiserver`, `sqlserver`, `keycloak`, `elasticsearch`, `logstash`, `nginx`
and `deletion` should be "Up". `es_logstash_setup` runs once and then exits.

Then open:

| Address | What it is |
|---|---|
| [http://localhost/docs](http://localhost/docs) | The REST API documentation, where you can try every endpoint |
| [http://localhost:8000/docs](http://localhost:8000/docs) | The same, directly from the API container (without nginx) |
| [http://localhost/aiod-auth](http://localhost/aiod-auth) | The Keycloak console: username `admin`, password `password` |

To log in on the API documentation page, click "Authorize", go to "OpenIdConnect (OAuth2, password)",
and use one of these users. They all have the password `password`:

| User | Can |
|---|---|
| `user` | Create, edit and submit their own assets |
| `reviewer` | Also review submissions |
| `admin` | Also edit and delete every asset |

See ["Authentication"](developer/authentication.md) for details.

To fill the database with example assets, start the services with the `examples` profile:

```commandline
./scripts/up.sh examples
```

### Installing Dependencies
To run the tests and the pre-commit hooks, install the project in a local Python environment,
for example with the built-in `venv` module:

```commandline
python -m venv venv
source venv/bin/activate
python -m pip install -e ".[dev, docs]"
```

The optional `dev` (developer) and `docs` (documentation) dependencies are needed to run the tests
and to build the documentation.

### Running the Tests
From the project's root directory:

```commandline
pytest src/tests -n auto
```

The tests use an SQLite database (configured in `src/tests/.env`), so they do not need the Docker services.
`-n auto` runs them in parallel.
Note that SQLite behaves differently from MySQL in a few ways, for example it ignores row locks:
check changes to queries against the MySQL database of your local services too.

### Pre-commit
Configure your [pre-commit](https://pre-commit.com) hooks using `pre-commit install`.
They run before every commit: the `ruff` linter and formatter, a spell check of the documentation,
and checks of file formats (JSON, TOML, YAML, whitespace, large files).
They also refuse commits made directly on `main` or `master`: commit on a branch.
The hooks do not run the tests: run `pytest` yourself before you push.

### Building the Documentation
To see your changes to the documentation as you write them:

```commandline
mkdocs serve
```

and open [http://localhost:8000](http://localhost:8000).
This uses the same port as the REST API: stop the services first, or use another port with `mkdocs serve -a localhost:8001`.

### Day to Day

| Task | Command |
|---|---|
| Stop all services | `./scripts/down.sh` |
| Start them again | `./scripts/up.sh` |
| Apply a code change (without `reload = true`) | `docker restart apiserver` |
| See the logs of the API | `docker logs -f apiserver` |
| Open a MySQL client on the database | `./scripts/database-connect.sh` |
| Delete all local data and start from scratch | `./scripts/down.sh`, then `./scripts/clean.sh` and `./scripts/up.sh` |

`./scripts/clean.sh` permanently deletes the database, the search index and the Keycloak data in `data/`.

**After pulling new changes:**

1. If `pyproject.toml` changed, rebuild the images with `./scripts/build.sh`, and update your Python environment
   with `python -m pip install -e ".[dev, docs]"`.
2. Recreate the containers with `./scripts/down.sh` and `./scripts/up.sh`.
   Docker reuses stopped containers, so a container that was created before the rebuild keeps running the old image.
3. If there are new files in `alembic/alembic/versions`, your local database needs the migration:
   see ["Schema Migration"](developer/schema/migration.md). Starting from scratch with `./scripts/clean.sh` also works,
   if you do not need your local data.

### Troubleshooting

- **`ModuleNotFoundError` in a container's logs** (e.g. `No module named 'nh3'`): the image is older than the dependencies
  in `pyproject.toml`. Rebuild with `./scripts/build.sh`, then recreate the containers with `./scripts/down.sh` and `./scripts/up.sh`.
- **`http://localhost` does not answer**: check that `override.env` contains `USE_LOCAL_DEV=true`, since nginx only starts with it.
  `http://localhost:8000/docs` works without nginx.
- **A service stops or restarts by itself**: Docker may be out of memory. Give Docker more memory,
  or check `docker stats` to see which service uses it.
- **"port is already allocated"**: another program uses one of the ports above.
  Stop it, or move the service to another port in `override.env` (e.g. `AIOD_NGINX_PORT=8081`).
- **An error with a `reference`**: find the details in the logs, see ["Troubleshooting"](developer/troubleshooting.md).

## Making Code Changes
See the ["Developer Documentation"](developer/index.md) for the technical documentation of this project.

[//]: # (## Setting up a pull request)
