#!/usr/bin/env bash
# Runs the k6 load test as a Kubernetes Job, streams its output, and collects
# the results. Works from CI and from a workstation with a kubeconfig.
#
# Required:
#   LOADTEST_NAMESPACE   namespace to run the Job in, e.g. ncsr
#   LOADTEST_BASE_URL    API to test, e.g. http://aiod-metadata-catalogue-api-svc.ncsr.svc.cluster.local:8000
# Optional:
#   LOADTEST_PROFILE        smoke | load | stress (default: smoke)
#   LOADTEST_RUN_ID         unique id of the run (default: CI_PIPELINE_ID or a timestamp)
#   LOADTEST_K6_IMAGE       default: grafana/k6:2.3.0
#   LOADTEST_PULL_SECRET    imagePullSecret for the k6 image, if it comes from a private registry
#   LOADTEST_RESULTS_DIR    where k6.log, summary.json, junit.xml and report.html go (default: loadtest-results)
#   LOADTEST_DEADLINE_SECONDS, LOADTEST_CPU_REQUEST, LOADTEST_CPU_LIMIT,
#   LOADTEST_MEMORY_REQUEST, LOADTEST_MEMORY_LIMIT
#   LOADTEST_ENV_<NAME>=<value>   passed to k6 as <NAME>=<value>, e.g.
#                                 LOADTEST_ENV_LOAD_PEAK_VUS=100
#
# Exit status: k6's own exit status (0 = all thresholds passed,
# 99 = a threshold failed), or 1 when the Job could not run.
set -euo pipefail

: "${LOADTEST_NAMESPACE:?Set LOADTEST_NAMESPACE}"
: "${LOADTEST_BASE_URL:?Set LOADTEST_BASE_URL}"

PROFILE="${LOADTEST_PROFILE:-smoke}"
case "$PROFILE" in
  smoke) default_deadline=2700 ;;
  load) default_deadline=7200 ;;
  stress) default_deadline=5400 ;;
  *) echo "LOADTEST_PROFILE must be smoke, load or stress, got '$PROFILE'" >&2; exit 1 ;;
esac

NAMESPACE="$LOADTEST_NAMESPACE"
RUN_ID="${LOADTEST_RUN_ID:-${CI_PIPELINE_ID:-$(date +%Y%m%d%H%M%S)}}"
RUN_ID="$(printf '%s' "$RUN_ID" | tr '[:upper:]' '[:lower:]' | tr -c 'a-z0-9-' '-')"
NAME="aiod-loadtest-${PROFILE}-${RUN_ID}"
NAME="${NAME:0:52}"
CONFIGMAP="${NAME}-scripts"
RESULTS_DIR="${LOADTEST_RESULTS_DIR:-loadtest-results}"
DEADLINE_SECONDS="${LOADTEST_DEADLINE_SECONDS:-$default_deadline}"
ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"

mkdir -p "$RESULTS_DIR"

cleanup() {
  kubectl -n "$NAMESPACE" delete configmap "$CONFIGMAP" --ignore-not-found >/dev/null 2>&1 || true
}
trap cleanup EXIT

yaml_quote() {
  local value="${1//\\/\\\\}"
  printf '"%s"' "${value//\"/\\\"}"
}

# Replaces every occurrence of $2 in $1 with $3, literally. ${s//pat/rep}
# treats quotes and '&' in the replacement differently across bash versions.
replace_all() {
  local rest="$1" out=""
  while [[ "$rest" == *"$2"* ]]; do
    out+="${rest%%"$2"*}$3"
    rest="${rest#*"$2"}"
  done
  printf '%s' "$out$rest"
}

render_job() {
  local tpl extra_env="" pull_secrets="" var name
  tpl="$(cat "$ROOT/k8s/job.yaml")"

  while IFS='=' read -r var _; do
    name="${var#LOADTEST_ENV_}"
    extra_env+="            - name: ${name}"$'\n'
    extra_env+="              value: $(yaml_quote "${!var}")"$'\n'
  done < <(env | grep -E '^LOADTEST_ENV_[A-Z0-9_]+=' | sort || true)

  if [ -n "${LOADTEST_PULL_SECRET:-}" ]; then
    pull_secrets="      imagePullSecrets:"$'\n'"        - name: ${LOADTEST_PULL_SECRET}"
  fi

  tpl="$(replace_all "$tpl" "            # __EXTRA_ENV__" "${extra_env%$'\n'}")"
  tpl="$(replace_all "$tpl" "      # __IMAGE_PULL_SECRETS__" "$pull_secrets")"
  tpl="$(replace_all "$tpl" __NAME__ "$NAME")"
  tpl="$(replace_all "$tpl" __NAMESPACE__ "$NAMESPACE")"
  tpl="$(replace_all "$tpl" __PROFILE__ "$PROFILE")"
  tpl="$(replace_all "$tpl" __RUN_ID__ "$RUN_ID")"
  tpl="$(replace_all "$tpl" __BASE_URL__ "$LOADTEST_BASE_URL")"
  tpl="$(replace_all "$tpl" __IMAGE__ "${LOADTEST_K6_IMAGE:-grafana/k6:2.3.0}")"
  tpl="$(replace_all "$tpl" __CONFIGMAP__ "$CONFIGMAP")"
  tpl="$(replace_all "$tpl" __DEADLINE_SECONDS__ "$DEADLINE_SECONDS")"
  tpl="$(replace_all "$tpl" __CPU_REQUEST__ "${LOADTEST_CPU_REQUEST:-1}")"
  tpl="$(replace_all "$tpl" __CPU_LIMIT__ "${LOADTEST_CPU_LIMIT:-2}")"
  tpl="$(replace_all "$tpl" __MEMORY_REQUEST__ "${LOADTEST_MEMORY_REQUEST:-1Gi}")"
  tpl="$(replace_all "$tpl" __MEMORY_LIMIT__ "${LOADTEST_MEMORY_LIMIT:-4Gi}")"
  printf '%s\n' "$tpl"
}

job_state() {
  kubectl -n "$NAMESPACE" get job "$NAME" \
    -o jsonpath='{.status.succeeded}/{.status.failed}' 2>/dev/null || true
}

pod_name() {
  kubectl -n "$NAMESPACE" get pods -l "job-name=$NAME" \
    -o jsonpath='{.items[0].metadata.name}' 2>/dev/null || true
}

echo "Load test ${NAME}: profile=${PROFILE} target=${LOADTEST_BASE_URL}"

kubectl -n "$NAMESPACE" create configmap "$CONFIGMAP" --from-file="$ROOT/scripts" \
  --dry-run=client -o yaml | kubectl -n "$NAMESPACE" apply -f - >/dev/null
kubectl -n "$NAMESPACE" label configmap "$CONFIGMAP" \
  app.kubernetes.io/name=aiod-loadtest "aiod-loadtest/run=$RUN_ID" --overwrite >/dev/null

render_job > "$RESULTS_DIR/job.yaml"
kubectl apply -f "$RESULTS_DIR/job.yaml"

# Wait until the pod has started (or failed to).
pod=""
for _ in $(seq 1 120); do
  pod="$(pod_name)"
  if [ -n "$pod" ]; then
    phase="$(kubectl -n "$NAMESPACE" get pod "$pod" -o jsonpath='{.status.phase}' 2>/dev/null || true)"
    reason="$(kubectl -n "$NAMESPACE" get pod "$pod" \
      -o jsonpath='{.status.containerStatuses[0].state.waiting.reason}' 2>/dev/null || true)"
    case "$phase" in Running | Succeeded | Failed) break ;; esac
    case "$reason" in
      ErrImagePull | ImagePullBackOff | CreateContainerConfigError | InvalidImageName)
        kubectl -n "$NAMESPACE" describe pod "$pod" | tail -20
        echo "The k6 pod cannot start: $reason" >&2
        exit 1 ;;
    esac
  fi
  sleep 5
done
if [ -z "$pod" ]; then
  kubectl -n "$NAMESPACE" describe job "$NAME" | tail -20
  echo "No pod was created for job $NAME" >&2
  exit 1
fi

# Live output, without the machine-readable K6_* lines. The stream may be cut
# on long runs; the full log is fetched below.
kubectl -n "$NAMESPACE" logs -f "$pod" | grep --line-buffered -v '^K6_' || true

give_up_at=$(( $(date +%s) + DEADLINE_SECONDS + 600 ))
while true; do
  state="$(job_state)"
  case "$state" in
    1/* | */1) break ;;
  esac
  if [ "$(date +%s)" -gt "$give_up_at" ]; then
    echo "Job $NAME did not finish in time (state '$state')" >&2
    exit 1
  fi
  sleep 15
done

kubectl -n "$NAMESPACE" logs "$pod" > "$RESULTS_DIR/k6.log" 2>&1 || true
grep '^K6_SUMMARY_JSON ' "$RESULTS_DIR/k6.log" | sed 's/^K6_SUMMARY_JSON //' > "$RESULTS_DIR/summary.json" || true
grep '^K6_JUNIT_B64 ' "$RESULTS_DIR/k6.log" | sed 's/^K6_JUNIT_B64 //' | base64 -d > "$RESULTS_DIR/junit.xml" 2>/dev/null || true
grep '^K6_REPORT_B64 ' "$RESULTS_DIR/k6.log" | sed 's/^K6_REPORT_B64 //' | tr -d '\n' | base64 -d > "$RESULTS_DIR/report.html" 2>/dev/null || true
[ -s "$RESULTS_DIR/summary.json" ] || rm -f "$RESULTS_DIR/summary.json"
[ -s "$RESULTS_DIR/junit.xml" ] || rm -f "$RESULTS_DIR/junit.xml"
[ -s "$RESULTS_DIR/report.html" ] || rm -f "$RESULTS_DIR/report.html"

exit_code="$(kubectl -n "$NAMESPACE" get pod "$pod" \
  -o jsonpath='{.status.containerStatuses[0].state.terminated.exitCode}' 2>/dev/null || true)"
if [ -z "$exit_code" ]; then
  echo "k6 did not finish (deadline of ${DEADLINE_SECONDS}s reached?)" >&2
  exit 1
fi
case "$exit_code" in
  0) echo "Load test passed." ;;
  99) echo "Load test finished, but at least one threshold failed." ;;
  *) echo "k6 exited with status $exit_code." ;;
esac
exit "$exit_code"
