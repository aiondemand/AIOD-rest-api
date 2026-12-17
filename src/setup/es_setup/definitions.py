# A text field that can also be matched as a whole. A keyword cannot be longer than 32766 bytes:
# without ignore_above, Elasticsearch rejects every document with a longer value (e.g. the HTML
# description of a long news item), and the document is missing from search. Values longer than
# ignore_above are still searchable as text, they are only not stored as keyword. 256 is the
# value of the mappings that Elasticsearch creates itself.
TEXT_WITH_KEYWORD = {
    "type": "text",
    "fields": {"keyword": {"type": "keyword", "ignore_above": 256}},
}

BASE_MAPPING = {
    "mappings": {
        "properties": {
            "date_modified": {"type": "date"},
            "date_made_public": {"type": "date"},
            "identifier": {"type": "keyword"},
            "name": TEXT_WITH_KEYWORD,
            "platform": TEXT_WITH_KEYWORD,
            "description_plain": TEXT_WITH_KEYWORD,
            "description_html": TEXT_WITH_KEYWORD,
        }
    }
}

# Fields of BASE_MAPPING that were added after the first indices were created. They are added to
# the indices that already exist, see generate_elasticsearch_indices.py.
FIELDS_ADDED_TO_BASE_MAPPING = {
    name: BASE_MAPPING["mappings"]["properties"][name] for name in ("date_made_public",)
}
