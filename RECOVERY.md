# Safe world recovery

Do not restart or redeploy a live instance with only ephemeral storage until
both the complete world JSON and the event JSONL have been downloaded and checked.
The public web snapshot is intentionally incomplete and is not a restorable backup.

1. Copy the running instance's `terrarium_state.json` and `terrarium_log.jsonl`
   off the container using Railway's authenticated service-file access; validate
   the JSON, record file hashes, and retain a private (not Git-tracked) copy.
   Take a fresh backup immediately before cutover if the world changed.
2. Prepare a persistent volume mounted at `/data`. Configure
   `TERRARIUM_STATE_DIR=/data`, `TERRARIUM_REQUIRE_STATE=1`,
   and `TERRARIUM_GUILD_ID` to the authorized Discord guild.
3. Deploy the reviewed recovery branch. With required state enabled the process
   waits for a verified restore marker instead of creating a fresh world.
4. Upload the saved files to the volume, verify their bytes/hashes against the
   backup, then upload an empty `/data/.restore-ready` marker. Never publish the
   world JSON or the event log to a repository or public endpoint.
5. Check the starting tick, colony name, inhabitants and history against the
   backup. Verify at least two subsequent saved ticks and the public feed.
   An actual extinction remains paused; saved living inhabitants restart unless
   a deliberate manual pause is persisted. Keep the original backup unchanged.
6. Confirm the role checks with offline tests rather than trying destructive
   commands on the live world. Ordinary observation and adoption remain available.

The deterministic fallback uses existing game actions while the model service
is unavailable. There is a retry cooldown (default 300 seconds), not a new
model or paid provider. The real model is retried after the cooldown.
