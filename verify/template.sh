set -euo pipefail
target_log() { docker logs "$(docker ps --format '{{.Names}}' | grep -E "$1" | grep -vE 'lod|gateway' | head -1)" 2>&1; }
imports() { grep -ciE 'importchannel|importcontent|Downloading data for channel|studio.learningequality' <<<"$1" || true; }
timed() { local s=$SECONDS; "$@"; echo "EVIDENCE $((SECONDS - s)) s: $*"; }
git worktree add --quiet ../second HEAD
timed ac run web -- ls -la --time-style=full-iso /cache/templates
first="$(target_log web)"; echo "$first" | tail -40
echo "EVIDENCE first start import lines: $(imports "$first")"
before="$(ac run web -- sh -c 'stat -c "%n %i %Y" /cache/templates/[0-9a-f]*')"
ac stop --purge
cd ../second
timed ac run web -- kolibri manage shell -c 'from kolibri.core.content.models import ContentNode; print("EVIDENCE nodes available", ContentNode.objects.filter(available=True).count())'
second="$(target_log web)"; echo "$second" | tail -40
echo "EVIDENCE second worktree import lines: $(imports "$second")"
[ "$before" = "$(ac run web -- sh -c 'stat -c "%n %i %Y" /cache/templates/[0-9a-f]*')" ] && echo "EVIDENCE PASS same template: $before"
ac run web -- sh -c 'touch -d "8 days ago" /cache/templates/[0-9a-f]*'
ac stop --purge
timed ac run web -- true
after="$(ac run web -- sh -c 'stat -c "%n %i %Y" /cache/templates/[0-9a-f]*')"
[ "$before" != "$after" ] && echo "EVIDENCE PASS stale template rebuilt: $after"
