#!/usr/bin/env bash
# Deletes the waitlist entries whose consent is more than 12 months old, as the privacy notice promises. On the
# feedback board it also removes the email, the consent text and the hashed network address from ideas sent more
# than 12 months ago (also from an idea whose email was already removed on request) and deletes rejected ideas 30
# days after they were sent (counted from the day the idea was sent, not the day it was rejected). It also replaces
# the hash of every vote cast more than 12 months ago (of the browser's token or, without JavaScript, of the network
# address) with a random value, so the vote still counts.
# Runs on the VPS every night from root's crontab, before the backup (see "Backups and the waitlist purge" in the
# README):
#   30 2 * * * /path/to/repo/scripts/purge_waitlist.sh >> /var/log/app-purge.log 2>&1
set -euo pipefail

# Every exit with a non-zero status writes a dated FAILED line to the log, even a silent one (psql or docker killed
# without a message, exit 137).
on_exit() {
  local status=$?
  if [ "$status" -ne 0 ]; then
    echo "$(date -u '+%F %T') UTC: purge FAILED (exit $status)" >&2
  fi
}
trap on_exit EXIT

cd "$(dirname "$0")/.."  # docker compose needs the repo's compose.yaml and .env

# psql prints the command tag, "DELETE <rows>" or "UPDATE <rows>". With ON_ERROR_STOP it exits non-zero if the
# statement fails, and set -e stops the script before it reports anything (or runs the next statement).
psql_c() {
  docker compose exec -T db psql -U app app -v ON_ERROR_STOP=1 -c "$1"
}

tag=$(psql_c "DELETE FROM waitlist WHERE consent_at < now() - interval '12 months'")
echo "$(date -u '+%F %T') UTC: deleted ${tag##* } waitlist entries with consent older than 12 months"

tag=$(psql_c "UPDATE feedback_idea SET email = NULL, consent_text = NULL, ip_hash = NULL WHERE (email IS NOT NULL OR ip_hash IS NOT NULL) AND created_at < now() - interval '12 months'")
echo "$(date -u '+%F %T') UTC: removed the email, consent text and hashed address from ${tag##* } feedback ideas sent more than 12 months ago"

# The votes go with the idea (ON DELETE CASCADE).
tag=$(psql_c "DELETE FROM feedback_idea WHERE status = 'rejected' AND created_at < now() - interval '30 days'")
echo "$(date -u '+%F %T') UTC: deleted ${tag##* } rejected feedback ideas sent more than 30 days ago"

# A random value per row keeps the primary key (idea_id, voter_hash) unique; the prefix skips the ones already done.
tag=$(psql_c "UPDATE feedback_vote SET voter_hash = 'expired:' || gen_random_uuid() WHERE created_at < now() - interval '12 months' AND voter_hash NOT LIKE 'expired:%'")
echo "$(date -u '+%F %T') UTC: removed the voter hash from ${tag##* } feedback votes cast more than 12 months ago"
