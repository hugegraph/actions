#!/usr/bin/env bash
# Dispatch only the public Doc validator. Default to a printable command.
set -euo pipefail
if (( $# < 6 || $# > 7 )) || [[ $# == 7 && $7 != --dispatch ]]; then
  echo "Usage: $0 VERSION YEAR SVN_PATH SERVER_STAGE_ID GPG_FINGERPRINT OPTIONAL_COMPONENTS [--dispatch]" >&2
  exit 2
fi
[[ $1 =~ ^[0-9]+\.[0-9]+\.[0-9]+$ && $2 =~ ^[1-9][0-9]{3}$ ]] || exit 2
[[ $3 == "$1" || ($3 == "$1/"* && ${3#*/} =~ ^[Rr][Cc][0-9]+$) ]] || exit 2
[[ $4 =~ ^orgapachehugegraph-[0-9]+$ && $5 =~ ^[a-fA-F0-9]{40}$ ]] || exit 2
case $6 in
  auto|ai|computer|vermeer|ai+computer|ai+vermeer) ;;
  *) exit 2 ;;
esac
repo=hugegraph/hugegraph-doc
expected=$(gh api repos/apache/hugegraph-doc/commits/master --jq .sha)
actual=$(gh api "repos/$repo/commits/master" --jq .sha)
if [[ ! $expected =~ ^[0-9a-f]{40}$ || $actual != "$expected" ]]; then
  echo "Doc master differs from ASF. Check the validator revision before dispatch." >&2
  exit 1
fi
args=(api -X POST "repos/$repo/actions/workflows/validate-release.yml/dispatches"
  -f ref=master -F return_run_details=true -f 'inputs[mode]=rc'
  -f "inputs[release_version]=$1" -f "inputs[release_year]=$2" -f "inputs[svn_path]=$3"
  -f "inputs[staging_repository]=https://repository.apache.org/content/repositories/$4/"
  -f "inputs[gpg_user]=$5" -f "inputs[optional_components]=$6" -F 'inputs[all_platforms]=true')
if [[ ${7:-} != --dispatch ]]; then
  printf 'gh %q ' "${args[0]}"
  printf '%q ' "${args[@]:1}"
  printf '\n'
  exit 0
fi
id=$(gh "${args[@]}" --jq .workflow_run_id)
[[ $id =~ ^[0-9]+$ ]] || { echo 'Check recent Doc runs before retrying.' >&2; exit 1; }
echo "https://github.com/$repo/actions/runs/$id"
observed=$(gh api "repos/$repo/actions/runs/$id" --jq .head_sha)
[[ $observed == "$expected" ]] || { echo "Validator changed during dispatch. Inspect run $id." >&2; exit 1; }
