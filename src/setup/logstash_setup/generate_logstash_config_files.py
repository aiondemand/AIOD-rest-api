#!/usr/bin/env python3
# -*- coding: utf-8 -*-

"""Generates the logstash configuration and pipelines files

This file generates the logstash configuration file in logstash/config, the
pipelines configuration files in logstash/pipelines/conf and the pipelines
sql sentences in logstash/pipelines/sql.

Launched by the es_logstash_setup container in the docker-compose file.
"""

import logging
import os
from pathlib import Path
from jinja2 import Template

from config import DB_CONFIG
from routers.search_routers import router_list
from setup.logstash_setup.templates.config import TEMPLATE_CONFIG
from setup.logstash_setup.templates.file_header import FILE_IS_GENERATED_COMMENT
from setup.logstash_setup.templates.init_table import TEMPLATE_INIT_TABLE
from setup.logstash_setup.templates.sql_init import TEMPLATE_SQL_INIT
from setup.logstash_setup.templates.sql_rm import TEMPLATE_SQL_RM
from setup.logstash_setup.templates.sql_sync import TEMPLATE_SQL_SYNC
from setup.logstash_setup.templates.sync_table import TEMPLATE_SYNC_TABLE
from setup_logger import setup_logger

PATH_BASE = Path("/logstash/config")
PATH_CONFIG = PATH_BASE / "config"
PATH_PIPELINE = PATH_BASE / "pipeline"
PATH_SQL = PATH_BASE / "sql"

# The database of the API's configuration: `sqlserver` in Docker Compose (the default), a
# config.override.toml for other setups (e.g. the Kubernetes service of the database).
DB_HOST = DB_CONFIG["host"]
DB_PORT = DB_CONFIG["port"]
DB_USER = "root"
DB_PASS = os.environ["MYSQL_ROOT_PASSWORD"]
ES_USER = os.environ["ES_USER"]
ES_PASS = os.environ["ES_PASSWORD"]

# When Logstash looks for changed (sync) and removed (rm) assets, as rufus-scheduler cron
# expressions with a leading seconds field. Every run scans the asset tables in MySQL, so
# frequent runs keep the database busy; search results lag MySQL by up to one interval.
SYNC_SCHEDULE = os.environ.get("LOGSTASH_SYNC_SCHEDULE") or "0 0 * * * *"  # hourly, on the hour
RM_SCHEDULE = os.environ.get("LOGSTASH_RM_SCHEDULE") or "0 30 * * * *"  # hourly, at half past


def generate_file(file_path, template, file_data):
    with open(file_path, "w") as f:
        f.write(Template(FILE_IS_GENERATED_COMMENT).render(file_data))
        f.write(Template(template).render(file_data))


def format_linked_field(linked_field):
    return (
        f"GROUP_CONCAT(DISTINCT {linked_field}.name "
        f"ORDER BY {linked_field}.name ASC SEPARATOR ',') {linked_field}"
    )


def format_linked_join(es_index, linked_field):
    return (
        f"LEFT JOIN aiod.{es_index}_{linked_field}_link ON "
        f"aiod.{es_index}.identifier=aiod.{es_index}_{linked_field}_link.from_identifier"
        f"\nLEFT JOIN aiod.{linked_field} ON "
        f"aiod.{es_index}_{linked_field}_link.linked_identifier=aiod.{linked_field}.identifier"
    )


def main():
    setup_logger()
    for path in (PATH_CONFIG, PATH_PIPELINE, PATH_SQL):
        path.mkdir(parents=True, exist_ok=True)
    entities = {
        router.es_index: (list(router.extra_indexed_fields), list(router.linked_fields))
        for router in router_list
    }
    render_parameters = {
        "file": os.path.basename(__file__),
        "path": os.path.dirname(__file__).replace("/app", "src"),
        "comment_tag": "#",
        "es_user": ES_USER,
        "es_pass": ES_PASS,
        "db_host": DB_HOST,
        "db_port": DB_PORT,
        "db_user": DB_USER,
        "db_pass": DB_PASS,
        "entities": entities.keys(),
        "sync_schedule": SYNC_SCHEDULE,
        "rm_schedule": RM_SCHEDULE,
    }
    logging.info("Generating configuration files...")
    config_file = os.path.join(PATH_CONFIG, "logstash.yml")
    config_init_file = os.path.join(PATH_PIPELINE, "init_table.conf")
    config_sync_file = os.path.join(PATH_PIPELINE, "sync_table.conf")
    generate_file(config_file, TEMPLATE_CONFIG, render_parameters)
    generate_file(config_init_file, TEMPLATE_INIT_TABLE, render_parameters)
    generate_file(config_sync_file, TEMPLATE_SYNC_TABLE, render_parameters)

    render_parameters["comment_tag"] = "--"
    logging.info("Generating configuration files completed.")
    logging.info("Generating sql files...")
    for es_index, (extra_fields, linked_fields) in entities.items():
        render_parameters["entity_name"] = es_index
        render_parameters["extra_fields"] = (
            ",\n    " + ",\n    ".join(extra_fields) if extra_fields else ""
        )
        if linked_fields:
            formated_linked_fields = [
                format_linked_field(linked_field) for linked_field in linked_fields
            ]
            render_parameters["linked_fields"] = ",\n    " + ",\n    ".join(formated_linked_fields)
            formated_linked_joins = [
                format_linked_join(es_index, linked_field) for linked_field in linked_fields
            ]
            render_parameters["linked_joins"] = "\n" + "\n".join(formated_linked_joins)
            render_parameters["group_by"] = f"\nGROUP BY {es_index}.identifier"
        else:
            render_parameters["linked_fields"] = ""
            render_parameters["linked_joins"] = ""
            render_parameters["group_by"] = ""

        sql_init_file = os.path.join(PATH_SQL, f"init_{es_index}.sql")
        sql_sync_file = os.path.join(PATH_SQL, f"sync_{es_index}.sql")
        sql_rm_file = os.path.join(PATH_SQL, f"rm_{es_index}.sql")
        generate_file(sql_init_file, TEMPLATE_SQL_INIT, render_parameters)
        generate_file(sql_sync_file, TEMPLATE_SQL_SYNC, render_parameters)
        generate_file(sql_rm_file, TEMPLATE_SQL_RM, render_parameters)
    logging.info("Generating configuration files completed.")


if __name__ == "__main__":
    main()
