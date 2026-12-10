TEMPLATE_SQL_SYNC = """SELECT
    {{entity_name}}.identifier,
    {{entity_name}}.name,
    {{entity_name}}.platform,
    text.plain as 'description_plain',
    text.html as 'description_html',
    aiod_entry.date_modified as 'date_modified',
    aiod_entry.date_made_public as 'date_made_public',
    GREATEST(aiod_entry.date_modified, COALESCE(aiod_entry.date_made_public, \
aiod_entry.date_modified)) as 'date_synced'{{extra_fields}}{{linked_fields}}
FROM aiod.{{entity_name}}
INNER JOIN aiod.aiod_entry ON aiod.{{entity_name}}.aiod_entry_identifier=aiod.aiod_entry.identifier
LEFT JOIN aiod.text ON aiod.{{entity_name}}.description_identifier\
=aiod.text.identifier{{linked_joins}}
WHERE aiod.{{entity_name}}.date_deleted IS NULL \
AND GREATEST(aiod.aiod_entry.date_modified, COALESCE(aiod.aiod_entry.date_made_public, \
aiod.aiod_entry.date_modified)) > :sql_last_value \
AND aiod.aiod_entry.status='PUBLISHED'{{group_by}}
"""
