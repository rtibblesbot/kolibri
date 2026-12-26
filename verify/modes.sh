set -uo pipefail
mode='from kolibri.utils.conf import OPTIONS; print("EVIDENCE RUN_MODE", OPTIONS["Deployment"]["RUN_MODE"], OPTIONS["Urls"]["DATA_PORTAL_SYNCING_BASE_URL"])'
facility='from kolibri.core.auth.models import Facility; print(Facility.objects.first().id)'
fail=0
ac run "$1" -- kolibri manage shell -c "$mode" | grep 'EVIDENCE RUN_MODE agent-containers' || fail=1
id="$(ac run "$1" -- kolibri manage shell -c "$facility" | tail -1)"
if ac run "$1" -- kolibri manage sync --noninteractive --facility "$id" > sync.log 2>&1; then echo "EVIDENCE FAIL sync succeeded"; fail=1; else echo "EVIDENCE PASS sync failed: $(tail -3 sync.log)"; fi
if [ "$1" = web ]; then
  lod="$(docker ps --format '{{.Names}}' | grep lod)"
  docker exec "$lod" python -m kolibri manage shell -c "$mode" | grep 'EVIDENCE RUN_MODE agent-containers' || fail=1
  docker exec "$lod" python -m kolibri manage sync --noninteractive --facility "$id" > sync.log 2>&1 && fail=1
  echo "EVIDENCE lod sync: $(tail -3 sync.log)"
fi
docker ps --format 'EVIDENCE RUNNING {{.Names}}'
exit $fail
