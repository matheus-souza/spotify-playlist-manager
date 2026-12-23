# Existing local data

The earlier CLI stored progress in `state/controle_adicao.db`.
That database does not store a playlist ID for each track.
The new application uses `state/playlist_manager.sqlite3`.
It stores progress separately for each playlist.

Keep the old database as a backup.
Do not copy its `added` statuses into a new playlist.
First compare the target playlist with the source CSV.
Then import only tracks that are missing from that playlist.

The application does not migrate old progress automatically.
This avoids assigning old statuses to the wrong playlist.
