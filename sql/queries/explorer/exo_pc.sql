-- Select one published shelf. A work can have several editions and some
-- ScummVM works have ports outside the physical IBM PC shelf.
WITH works AS MATERIALIZED (
    SELECT b.* FROM catalog.exo_browse b
    WHERE b.scope_id=__SCOPE__
    __SELECTION__
)
SELECT json_agg(json_build_object(
    'work', w.work_key, 'title', w.work_title, 'names', w.search_names,
    'media', w.media, 'editions', e.items
) ORDER BY lower(w.work_title),w.work_key)
FROM works w CROSS JOIN LATERAL (
    SELECT json_agg(json_build_object(
        'environment',d.environment, 'source',e.source_list,
        'genre',e.facts->'genre', 'year',left(e.facts->'release_date'->>0,4),
        'developer',e.facts->'developer', 'publisher',e.facts->'publisher'
        __DETAILS__
    ) ORDER BY d.entry_key<>w.entry_key, d.is_mod, d.environment, d.label, d.edition_key) AS items
    FROM catalog.exo_edition d
    JOIN catalog.exo_entry e ON e.entry_key=d.entry_key
    WHERE d.work_key=w.work_key AND __EDITIONS__
) e WHERE e.items IS NOT NULL
