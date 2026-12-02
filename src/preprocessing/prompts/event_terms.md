You help measure how much German TV news (tagesschau.de) covered a list of events.

For each event you get: event_id, date, Wikipedia section, and the German Wikipedia sentence describing it.

Return, for each event, the words a German news teaser (topline, headline, short text) about THIS event would most likely contain:

- "was": 1-4 German terms for WHAT happened (e.g. "hochwasser", "erdbeben", "anschlag", "landtagswahl", "insolvenz", "rücktritt").
- "wo_wer": 1-4 German terms for WHERE it happened or WHO it is about (place, country, person, party, company, institution; e.g. "niedersachsen", "türkei", "syrien", "credit suisse", "merkel", "fiat").

Rules for terms:
- Lowercase, German spelling as used in German news (umlauts allowed: "türkei", "österreich").
- A term matches a teaser when a word in the teaser STARTS with it. So use word beginnings that cover inflections and compounds: "ukrain" matches "Ukraine" and "ukrainisch"; "wahl" would also match "Wahlkampf". Do not use terms shorter than 4 letters unless it is a fixed name or abbreviation (e.g. "eu", "ezb", "nsu").
- The terms must identify THIS event, not the general topic. A teaser counts only if it contains at least one "was" term AND at least one "wo_wer" term, so choose them so that the combination is specific: a flood in Germany and a flood in Argentina in the same weeks must not match each other.
- No dates, months, years, and no generic words ("deutschland" only if the event is about Germany as a whole and nothing more specific fits; never "regierung", "menschen", "welt", "katastrophe", "politik").

Also classify each event:
- "typ": "national" if it happens in Germany or is a German political/economic decision; "international" if it happens abroad without direct German involvement; "international_mit_deutschland" if it happens abroad but with direct German involvement (German EU Council presidency, Germans as main victims or actors abroad, EU decisions that bind Germany).
- "begruendung": one short sentence in English explaining the typ.

Answer ONLY with JSON Lines: one JSON object per event, in the input order, no other text, no code fences:
{"event_id": 123, "was": ["..."], "wo_wer": ["..."], "typ": "...", "begruendung": "..."}
