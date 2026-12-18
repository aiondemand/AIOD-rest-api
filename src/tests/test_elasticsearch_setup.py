"""
The Elasticsearch indices accept documents with long text values.
"""

import importlib
import sys
from pathlib import Path
from unittest.mock import Mock

from routers.search_routers import router_list
from routers.search_routers.elasticsearch import ElasticsearchSingleton


ES_SETUP_PATH = str(Path(__file__).parents[1] / "setup" / "es_setup")


def _setup_module():
    sys.path.insert(0, ES_SETUP_PATH)  # the script imports `definitions` as it runs
    try:
        return importlib.import_module("setup.es_setup.generate_elasticsearch_indices")
    finally:
        sys.path.remove(ES_SETUP_PATH)


def test_every_keyword_subfield_ignores_long_values():
    module = _setup_module()
    for router in router_list:
        mapping = module.generate_mapping(router.extra_indexed_fields)
        for name, definition in module.text_fields(mapping).items():
            keyword = definition["fields"]["keyword"]
            assert keyword.get("ignore_above") == 256, f"{router.es_index}.{name}"  # noqa: S101
        assert module.text_fields(mapping), router.es_index  # noqa: S101


def test_existing_indices_get_ignore_above():
    module = _setup_module()
    es = Mock()
    ElasticsearchSingleton().patch(es)

    module.main()

    updated = [
        call.kwargs["properties"]
        for call in es.indices.put_mapping.call_args_list
        if "description_html" in call.kwargs["properties"]
    ]
    assert len(updated) == len(router_list), "Each index should get the text fields."  # noqa: S101
    for properties in updated:
        assert properties["description_html"]["fields"]["keyword"]["ignore_above"] == 256  # noqa: S101
