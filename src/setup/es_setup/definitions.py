BASE_MAPPING = {
    "mappings": {
        "properties": {
            "date_modified": {"type": "date"},
            "date_made_public": {"type": "date"},
            "identifier": {"type": "keyword"},
            "name": {"type": "text", "fields": {"keyword": {"type": "keyword"}}},
            "platform": {"type": "text", "fields": {"keyword": {"type": "keyword"}}},
            "description_plain": {"type": "text", "fields": {"keyword": {"type": "keyword"}}},
            "description_html": {"type": "text", "fields": {"keyword": {"type": "keyword"}}},
        }
    }
}

# Fields of BASE_MAPPING that were added after the first indices were created. They are added to
# the indices that already exist, see generate_elasticsearch_indices.py.
FIELDS_ADDED_TO_BASE_MAPPING = {
    name: BASE_MAPPING["mappings"]["properties"][name] for name in ("date_made_public",)
}
