# inbox/

Drop exported Champions team pastes here as `.txt`, then run:

    python -m champions_ingest.cli run local-pastes

Empty by default so that a fresh database contains only real ingested teams.
See `../examples/example-teams.txt` for the expected format, including the
optional front matter block that supplies event, player, date and source URL.
