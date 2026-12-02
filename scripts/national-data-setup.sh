#!/usr/bin/env bash
# Set up branch national-data and its ruleset R-N (ADR 0013 decision 6; docs/tasks/daylight-national.md D1 and D-ISO
# nit e; docs/ops/u3-positive-control.md "national-data"; runbook docs/ops/digest-switch-on.md step 1): the bash twin
# of scripts/national-data-setup.ps1, which is the one Brian runs. Brian's PC only: ruleset writes are his (U3-0 = no),
# so it refuses to run in a cloud session or CI, except --seed, which reads and writes nothing on GitHub.
#
# The seed: one parentless commit whose tree is exactly data/national/health.json "{}\n" and
#   data/national/proposals.json "[]\n" (what the national CLI writes for a directory with nothing to read), built
#   from git alone (hash-object, a temporary index, write-tree, commit-tree) with a fixed author, committer, date and
#   message, so every machine builds the same commit. national-update.yml's gate accepts it only while its listing's
#   sha256 (git ls-tree -r -z <seed> -- data) equals the gate's NATIONAL_DATA_SEED_DIGEST, so this refuses unless the
#   tree, the commit and the listing digest equal the pins below and main's national-update.yml pins that digest.
# Writes, in this order (each only if missing; a re-run changes nothing that is already right):
#   R-N  scripts/national-data-ruleset.json   national-data: no deletion, no force push, no bypass (created, or updated
#        if one of that name differs: that is how Brian restores it after lifting it for a reset)
#   the branch national-data at the seed, pushed as a new branch (never forced). The ruleset goes first, so the branch
#        is never on GitHub without it (records-data's seed had that window: data-off-main/seed-window).
# Refuses, changing nothing: a cloud session or CI; an origin (fetch or push URL, as git expands it) that is not
#   github.com/gn0sh/clarksville-records (git reads main and pushes the seed there; gh writes that repository); a seed that differs from the pins; main's pin not this seed's
#   digest; a scripts/national-data-ruleset.json that is not main's copy, or that is not exactly "no deletion, no force
#   push, no bypass, national-data only"; gh signed in as anyone but gn0sh; more than one ruleset of R-N's name, or one
#   that is not for branch national-data alone (never written over); a national-data whose history does not start at the seed (its one
#   root commit must be the seed: anything else is the team's to check, and a reset is Brian's, hard stop 2); a failed
#   read.
# Then it reads everything back: exactly one ruleset of R-N's name, equal to the file; the rules on national-data, from
#   every ruleset, exactly deletion and non_fast_forward (any other rule could stop the national update's fast-forward
#   push); national-data the seed, or commits on it that the gate accepts: only the national collector's files, and a
#   listing attested by national-update.yml on main from a commit on main's first-parent line (the gate's own check;
#   a head this run cannot show that for is NOT OK: the gate decides). A ruleset read without its bypass_actors (an
#   answer to a caller without admin rights), or any other refused or failed read, is NOT OK.
# After this run's own writes, each read that confirms one is read until it shows what was written (up to 10 reads,
#   3 s apart: docs/architecture/read-after-write-invariant.md); with --check every read is read once.
# --check: no writes on GitHub, only the checks. --seed: only the seed and main's pin (git fetch of main; nothing on
#   GitHub read through gh, nothing pushed), allowed in a cloud session.
# The seed's objects and the fetched refs refs/national-setup/main and refs/national-setup/national-data are written to
# this checkout's own repository only.
# Exit: 0 OK; 1 refused or NOT OK, with nothing changed on GitHub by this run; 2 stopped or NOT OK after this run
#   changed something on GitHub (the last lines say what).
# Run: bash scripts/national-data-setup.sh [--check | --seed]
set -uo pipefail
mode=setup
usage="Usage: bash scripts/national-data-setup.sh [--check | --seed]"
while [ "$#" -gt 0 ]; do
  case "$1" in
    --check) [ "$mode" = setup ] || { echo "$usage"; exit 1; }; mode=check; shift ;;
    --seed) [ "$mode" = setup ] || { echo "$usage"; exit 1; }; mode=seed; shift ;;
    *) echo "$usage"; exit 1 ;;
  esac
done
repo=gn0sh/clarksville-records
owner=gn0sh
branch=national-data
here=$(cd "$(dirname "$0")" && pwd)
rsfile="$here/national-data-ruleset.json"
# The pins (the same values in the .ps1 twin; a test keeps SEED_DIGEST equal to national-update.yml's
# NATIONAL_DATA_SEED_DIGEST and rebuilds the tree and the commit with git):
SEED_DIGEST=daf2f7c6e65e95d605b37b567eb7084337b9a27c4651b2ded3fb70ab291dcdd8   # sha256 of git ls-tree -r -z <seed> -- data
SEED_TREE=33c4c281823987d03598934ef17c735602c00e76
SEED_COMMIT=3eba78a54bd4ab88fbbe49affa9992dcaadc38d7
SEED_WHO=clarksville-records
SEED_EMAIL=seed@national-data.invalid
SEED_DATE='1795132800 +0000'   # 2026-11-20T00:00:00Z
SEED_MSG='national-data seed: data/national/health.json {} and proposals.json [] (ADR 0013 decision 6)'
refuse() { echo "REFUSED: $1. Nothing was changed on GitHub."; exit 1; }
if [ "$mode" != seed ]; then
  for v in CLAUDE_CODE_REMOTE GITHUB_ACTIONS CI; do
    if [ -n "${!v:-}" ]; then
      refuse "$v is set: national-data-setup runs only from Brian's PC (ruleset writes are his; --seed runs anywhere)"
    fi
  done
fi
command -v git >/dev/null 2>&1 || refuse "git not found: install it, then run this again"
top=$(git rev-parse --show-toplevel 2>/dev/null) || refuse "run this inside the clarksville-records checkout"
cd "$top" || refuse "could not enter $top"
# origin is this repository (national-setup/origin-not-pinned): git fetches main's pin and pushes the seed to origin,
# while gh reads and writes $repo, so every fetch and push URL (insteadOf and pushInsteadOf expanded) must be it
origin_re='^(git@github\.com:|https://github\.com/|ssh://git@github\.com/)gn0sh/clarksville-records(\.git)?/?$'
for how in 'fetch URL' 'push URL'; do
  if [ "$how" = 'push URL' ]; then urls=$(git remote get-url --push --all origin 2>/dev/null); else urls=$(git remote get-url --all origin 2>/dev/null); fi \
    && [ -n "$urls" ] || refuse "this checkout has no remote origin: run this in a clone of github.com/$repo"
  while IFS= read -r u; do
    [[ "$u" =~ $origin_re ]] || refuse "origin's $how is '$u', not github.com/$repo: run this in a clone of github.com/$repo"
  done <<< "$urls"
done
work=$(mktemp -d) || refuse "could not make a temporary folder"
trap 'rm -rf "$work"' EXIT

# ---------------------------------------------------------------------------------------------- the seed (git only)
build_seed() {   # sets seed_tree, seed and seed_digest
  local h p
  printf '{}\n' > "$work/health.json" && printf '[]\n' > "$work/proposals.json" || return 1
  h=$(git hash-object -w --no-filters "$work/health.json") || return 1
  p=$(git hash-object -w --no-filters "$work/proposals.json") || return 1
  rm -f "$work/seed.index"
  GIT_INDEX_FILE="$work/seed.index" git update-index --add --cacheinfo "100644,$h,data/national/health.json" || return 1
  GIT_INDEX_FILE="$work/seed.index" git update-index --add --cacheinfo "100644,$p,data/national/proposals.json" || return 1
  seed_tree=$(GIT_INDEX_FILE="$work/seed.index" git write-tree) || return 1
  seed=$(GIT_AUTHOR_NAME=$SEED_WHO GIT_AUTHOR_EMAIL=$SEED_EMAIL GIT_AUTHOR_DATE=$SEED_DATE \
         GIT_COMMITTER_NAME=$SEED_WHO GIT_COMMITTER_EMAIL=$SEED_EMAIL GIT_COMMITTER_DATE=$SEED_DATE \
         git -c commit.gpgSign=false -c i18n.commitEncoding=UTF-8 commit-tree --no-gpg-sign "$seed_tree" -m "$SEED_MSG") \
    || return 1
  git ls-tree -r -z "$seed" -- data > "$work/listing" || return 1
  seed_digest=$(sha256sum < "$work/listing") || return 1
  seed_digest=${seed_digest%% *}
}
build_seed || refuse "could not build the seed commit with git"
echo "Seed: commit $seed, tree $seed_tree, listing sha256 $seed_digest (git ls-tree -r -z <seed> -- data)."
[ "$seed_tree" = "$SEED_TREE" ] || refuse "the seed's tree is $seed_tree, not the pinned $SEED_TREE"
[ "$seed_digest" = "$SEED_DIGEST" ] || refuse "the seed's listing sha256 is $seed_digest, not the pinned $SEED_DIGEST"
[ "$seed" = "$SEED_COMMIT" ] || refuse "git built the seed commit $seed, not the pinned $SEED_COMMIT (a git setting changed the commit; send this output to the team)"
# main's pin: exactly one env line NATIONAL_DATA_SEED_DIGEST: "<64 hex>" in main's national-update.yml (anchored, so
# the bash "${NATIONAL_DATA_SEED_DIGEST:-}" lines never count)
git fetch -q --no-tags origin "+refs/heads/main:refs/national-setup/main" || refuse "could not fetch main from origin"
main_sha=$(git rev-parse --verify -q "refs/national-setup/main^{commit}") || refuse "could not read the fetched main"
wf=$(git show "refs/national-setup/main:.github/workflows/national-update.yml" 2>/dev/null) \
  || refuse "main ($main_sha) has no .github/workflows/national-update.yml"
n_pin=$(printf '%s\n' "$wf" | grep -cE '^[[:space:]]*NATIONAL_DATA_SEED_DIGEST:' || true)
pin=$(printf '%s\n' "$wf" | sed -nE 's/^[[:space:]]*NATIONAL_DATA_SEED_DIGEST:[[:space:]]*"([0-9a-f]{64})".*$/\1/p')
[ "$n_pin" = 1 ] && [[ "$pin" =~ ^[0-9a-f]{64}$ ]] \
  || refuse "main ($main_sha)'s national-update.yml pins no single 64-hex NATIONAL_DATA_SEED_DIGEST"
echo "Main ($main_sha) pins NATIONAL_DATA_SEED_DIGEST $pin."
[ "$pin" = "$SEED_DIGEST" ] || refuse "main's national-update.yml pins $pin, not this seed's $SEED_DIGEST: the gate would refuse this seed"
if [ "$mode" = seed ]; then
  echo "OK: the seed is commit $SEED_COMMIT and its listing sha256 equals main's NATIONAL_DATA_SEED_DIGEST (nothing was pushed; nothing on GitHub was written)."
  exit 0
fi

# ---------------------------------------------------------------------------------------------- the ruleset file
# R-N is written from this checkout's file, so it must be main's reviewed copy (the bytes git would commit: a CRLF
# checkout still matches) and say exactly what R-N is for, whatever else is in it (national-setup/local-ruleset-trusted).
command -v jq >/dev/null 2>&1 || refuse "jq not found: install it, then run this again"
main_rs=$(git rev-parse --verify -q "refs/national-setup/main:scripts/national-data-ruleset.json") \
  || refuse "main ($main_sha) has no scripts/national-data-ruleset.json (merge the reviewed setup first)"
local_rs=$(git hash-object -- "$rsfile" 2>/dev/null) || refuse "could not read scripts/national-data-ruleset.json"
[ "$local_rs" = "$main_rs" ] \
  || refuse "scripts/national-data-ruleset.json differs from main's copy ($main_sha): check out main, then run this again"
jq -e '.target == "branch" and .enforcement == "active" and .bypass_actors == []
  and .rules == [{"type": "deletion"}, {"type": "non_fast_forward"}]
  and .conditions.ref_name.include == ["refs/heads/national-data"] and .conditions.ref_name.exclude == []' \
  "$rsfile" >/dev/null 2>&1 \
  || refuse "scripts/national-data-ruleset.json is not exactly: active, branch national-data only, rules deletion and non_fast_forward, no bypass actors"
ND_NAME=$(jq -r '.name // empty' "$rsfile" 2>/dev/null) || ND_NAME=""
[ -n "$ND_NAME" ] || refuse "could not read scripts/national-data-ruleset.json"
export ND_NAME

# ---------------------------------------------------------------------------------------------- GitHub reads
command -v gh >/dev/null 2>&1 || refuse "GitHub CLI not found: install it, run gh auth login, then run this again"
gh auth status >/dev/null 2>&1 || refuse "not signed in: run gh auth login (as $owner)"
# the repository's owner: another account could not write R-N, and could read it without its bypass list
login=$(gh api user --jq '.login' 2>/dev/null) || refuse "could not read who gh is signed in as: run gh auth login (as $owner)"
[ "$login" = "$owner" ] || refuse "gh is signed in as '$login', not $owner: run gh auth login (as $owner), then run this again"
# The one whitelist (the same text as scripts/protect-main.sh): every comparison goes through it.
wl='def wl: {name, target, enforcement, conditions,
  bypass_actors: ([.bypass_actors[]? | {actor_id, actor_type, bypass_mode}] | sort_by(.actor_type, .actor_id, .bypass_mode)),
  rules: ([.rules[]? | if .parameters == null then {type} else {type, parameters} end] | sort_by(.type))}; wl'
# read-only or unknown fields inside a rule or bypass actor (the whitelist would hide them in a comparison)
extras='[(.rules[]? | keys[] | select(. != "type" and . != "parameters") | "rules." + .),
  (.bypass_actors[]? | keys[] | select(. != "actor_id" and . != "actor_type" and . != "bypass_mode") | "bypass_actors." + .)] | join(",")'
ids_line() {   # the ids of the rulesets named R-N's name (any target), sorted, joined by ','
  local x
  x=$(gh api --paginate "repos/$repo/rulesets?per_page=100" --jq '.[] | select(.name == $ENV.ND_NAME) | .id') || return 1
  printf '%s\n' "$x" | { grep . || true; } | sort | paste -sd, -
}
live_wl() {   # $1 id: the live ruleset into $work/live.json, printed whitelisted
  # without bypass_actors in the answer (a caller without admin rights) the bypass list is unknown: not read
  gh api "repos/$repo/rulesets/$1" > "$work/live.json" 2>/dev/null \
    && jq -e '.id != null and has("bypass_actors")' "$work/live.json" >/dev/null 2>&1 && jq -S -c "$wl" "$work/live.json"
}
nd_types() {   # the rule types on national-data from every active ruleset, sorted and joined by ','
  local t
  t=$(gh api "repos/$repo/rules/branches/$branch" --jq '.[].type') || return 1
  printf '%s\n' "$t" | { grep . || true; } | sort -u | paste -sd, -
}
read_branch() {   # national-data's head on origin; '' when there is none; fails when it could not be read
  local out rc=0 sha ref got=""
  out=$(git ls-remote --exit-code origin "refs/heads/$branch") || rc=$?
  if [ "$rc" = 2 ]; then return 0; fi
  [ "$rc" = 0 ] || return 1
  # a pattern matches the end of a ref name, so only the line naming exactly refs/heads/national-data counts
  while IFS=$'\t' read -r sha ref; do
    if [ "$ref" = "refs/heads/$branch" ]; then got=$sha; fi
  done <<< "$out"
  [ -z "$got" ] || [[ "$got" =~ ^[0-9a-f]{40}$ ]] || return 1
  [ -z "$got" ] || printf '%s\n' "$got"
}
# read-after-write (docs/architecture/read-after-write-invariant.md): after a write to GitHub, its confirming read may
# lag. read_until <what> <expected> <cmd...> runs <cmd> up to 10 times, 3 s apart (never after the last), and returns 0
# on the first read that exits 0 and prints exactly <expected>; a failed read or any other value is "not yet". Else it
# says what it read last and returns 1. The write is never retried. Sets rlast (the last read) and rrc (its exit code).
# The same text in every script that uses it (tests pin that).
read_until() {
  local what=$1 want=$2 i
  shift 2
  rlast=""; rrc=1
  for i in 1 2 3 4 5 6 7 8 9 10; do
    if rlast=$("$@"); then rrc=0; else rrc=$?; fi
    [ "$rrc" = 0 ] && [ "$rlast" = "$want" ] && return 0
    [ "$i" = 10 ] || sleep 3
  done
  if [ "$rrc" = 0 ]; then echo "$what reads '$rlast', not '$want', after 10 reads."
  else echo "$what: could not read the state, not '$want', after 10 reads."; fi
  return 1
}
# where an existing national-data stands: sets base_ok (1 when its one root commit is the seed) and desc
base_of() {   # $1 head
  local got roots n
  base_ok=0; desc="unread"
  git fetch -q --no-tags origin "+refs/heads/$branch:refs/national-setup/$branch" || return 1
  got=$(git rev-parse --verify -q "refs/national-setup/$branch^{commit}") || return 1
  if [ "$got" != "$1" ]; then desc="moved while this ran ($1, then $got)"; return 0; fi
  roots=$(git rev-list --max-parents=0 "$got") || return 1
  roots=$(printf '%s\n' "$roots" | grep . | paste -sd, -)
  n=$(git rev-list --count "$got") || return 1
  if [ "$roots" != "$SEED_COMMIT" ]; then desc="$n commit(s) whose root commit(s) $roots are not the pinned seed $SEED_COMMIT"; return 0; fi
  base_ok=1
  if [ "$got" = "$SEED_COMMIT" ]; then desc="the pinned seed (no parents; listing sha256 $SEED_DIGEST)"
  else desc="$((n - 1)) commit(s) on the pinned seed $SEED_COMMIT"; fi
}
# national-data's head when it is not the seed: national-update.yml's gate check, run here (national-setup/
# ok-on-unattested-head). Its tree holds only data/, data/ only the national collector's files (the gate's NPATHS,
# the same line), and its listing is attested by national-update.yml on main from a commit on main's first-parent
# line. Sets gate_digest; gate_why when it returns 1.
NPATHS=$'^100644 blob [0-9a-f]{40}\tdata/national/(health\\.json|proposals\\.json|requests\\.json|bodies/(place-[0-9]{7}|county-[0-9]{5}|cousub-[0-9]{10}|(sdu|sds|sde)-[0-9]{7})\\.json|cache/(place-[0-9]{7}|county-[0-9]{5}|cousub-[0-9]{10}|(sdu|sds|sde)-[0-9]{7})/[0-9]{1,12}\\.json)$'
ND_SIGNER=https://github.com/gn0sh/clarksville-records/.github/workflows/national-update.yml@refs/heads/main
ND_SOURCE_REF=refs/heads/main
export ND_SIGNER ND_SOURCE_REF
gate_ok() {   # $1 the head, fetched by base_of
  local top total matched src s
  gate_digest=""; gate_why="could not read the tree of $1"
  top=$(git ls-tree "$1") || return 1
  [[ "$top" =~ ^040000\ tree\ [0-9a-f]{40}$'\t'data$ ]] || { gate_why="data/ is not the only entry of its tree"; return 1; }
  git ls-tree -r -z "$1" -- data > "$work/head-listing" || return 1
  total=$(LC_ALL=C tr -cd '\000' < "$work/head-listing" | wc -c) || return 1
  matched=$(LC_ALL=C grep -zacE -- "$NPATHS" "$work/head-listing") || [ $? = 1 ] || return 1
  total=${total//[[:space:]]/}
  if ! [ "$total" -ge 1 ] || [ "$matched" != "$total" ]; then
    gate_why="data/ holds files that are not the national collector's: $matched of $total entries fit"; return 1
  fi
  gate_digest=$(sha256sum < "$work/head-listing") || return 1
  gate_digest=${gate_digest%% *}
  src=$(gh attestation verify "$work/head-listing" --repo "$repo" --cert-identity "$ND_SIGNER" --source-ref "$ND_SOURCE_REF" \
        --predicate-type https://slsa.dev/provenance/v1 --deny-self-hosted-runners --limit 1000 --format json \
        --jq '.[] | .verificationResult.signature.certificate | select(.buildSignerURI == $ENV.ND_SIGNER and .sourceRepositoryRef == $ENV.ND_SOURCE_REF) | .sourceRepositoryDigest') \
    || { gate_why="its listing (sha256 $gate_digest) is not attested by national-update.yml on main (or gh could not verify it)"; return 1; }
  [ "$(git rev-parse --is-shallow-repository)" = false ] \
    || { gate_why="this checkout is shallow, so main's first-parent line is unknown (git fetch --unshallow origin)"; return 1; }
  git rev-list --first-parent refs/national-setup/main > "$work/mainline" || { gate_why="could not read main's history"; return 1; }
  for s in $src; do
    if [[ "$s" =~ ^[0-9a-f]{40}$ ]] && grep -Fxq -- "$s" "$work/mainline"; then return 0; fi
  done
  gate_why="its listing (sha256 $gate_digest) is attested by national-update.yml on main, but by no run of a commit on main's first-parent line"
  return 1
}

head=$(read_branch) || refuse "could not read branch $branch on origin"
echo "national-data before: ${head:-none}"
base_ok=0; desc="none"
if [ -n "$head" ]; then
  base_of "$head" || refuse "could not fetch national-data"
  echo "national-data is $desc."
fi
ids=$(ids_line "$rsfile") || refuse "could not list the rulesets (signed in as $owner?)"
echo "Rulesets named '$ND_NAME' before: ${ids:-none}"
n_ids=$(printf '%s' "$ids" | tr , '\n' | grep -c . || true)

# ---------------------------------------------------------------------------------------------- writes
changed=""
pushed=0
want_ids=""
stopped() {
  echo "STOPPED ($(date -u +%Y-%m-%dT%H:%M:%SZ)): $1"
  echo "This run changed: ${changed:-nothing it could confirm}."
  echo "NOT OK: run this again (it writes only what is missing or different); send this output to the team if it repeats."
  exit 2
}
if [ "$mode" = check ]; then
  echo "CHECK ONLY: nothing is written; the checks below read the live state."
else
  [ "$n_ids" -le 1 ] || refuse "$n_ids rulesets are named '$ND_NAME' ($ids): delete the extra ones in Settings > Rules > Rulesets first, then run this again"
  if [ -n "$head" ] && [ "$base_ok" != 1 ]; then
    refuse "national-data exists at $head, $desc: nothing is protected or pushed by this script; send this output to the team (a reset of national-data is Brian's decision, hard stop 2)"
  fi
  if [ "$n_ids" = 0 ]; then
    echo "R-N: no ruleset yet, creating it from scripts/national-data-ruleset.json."
    # a 2xx write is its own read (read-after-write rule 6): the new id comes from the answer, not from a list
    id=$(gh api -X POST "repos/$repo/rulesets" --input "$rsfile" --jq '.id') || stopped "creating R-N failed (see the message above)"
    [[ "$id" =~ ^[0-9]+$ ]] || stopped "creating R-N: GitHub's answer names no ruleset id ('$id'); check Settings > Rules > Rulesets"
    changed="created ruleset $id (R-N)"
    want_ids=$id
  else
    live_wl "$ids" > /dev/null || refuse "could not read ruleset $ids"
    if [ -z "$(jq -r "$extras" "$work/live.json" 2>/dev/null)" ] \
       && [ "$(jq -S -c "$wl" "$work/live.json")" = "$(jq -S -c "$wl" "$rsfile")" ]; then
      echo "R-N: ruleset $ids matches scripts/national-data-ruleset.json; not written."
    else
      # a ruleset of R-N's name that is not for national-data alone is not R-N: never written over (national-setup/
      # put-over-same-name)
      t_live=$(jq -r '.target' "$work/live.json") && inc_live=$(jq -c '.conditions.ref_name.include' "$work/live.json") \
        || refuse "could not read ruleset $ids"
      [ "$t_live" = branch ] && [ "$inc_live" = '["refs/heads/national-data"]' ] \
        || refuse "ruleset $ids is named '$ND_NAME' but is not for branch national-data alone (target $t_live, include $inc_live): it is not R-N, so it is not written over; rename or delete it in Settings > Rules > Rulesets, then run this again"
      echo "R-N: ruleset $ids differs from scripts/national-data-ruleset.json, updating it."
      gh api -X PUT "repos/$repo/rulesets/$ids" --input "$rsfile" --silent \
        || stopped "updating R-N (ruleset $ids) failed (see the message above); it may be unchanged"
      changed="updated ruleset $ids (R-N)"
    fi
    want_ids=$ids
  fi
  if [ -z "$head" ]; then
    echo "national-data: none yet, pushing the seed $SEED_COMMIT as a new branch (never forced)."
    git push --quiet origin "$SEED_COMMIT:refs/heads/$branch" \
      || stopped "could not push the seed to national-data (see git's message above)"
    pushed=1
    changed="${changed:+$changed; }created branch national-data at the seed $SEED_COMMIT"
  else
    echo "national-data exists ($desc): not pushed."
  fi
fi

# ---------------------------------------------------------------------------------------------- checks
problems=0
problem() { echo "  NOT OK: $1"; problems=$((problems + 1)); }
unread() { problem "could not read $1 (a refused or failed read counts as NOT OK)"; }
once() { if rlast=$("$@"); then rrc=0; else rrc=$?; fi; }   # one read; sets rlast and rrc as read_until does
settled() {   # <what> <expected> <cmd...>: a read that confirms this run's writes waits for them; --check reads once
  if [ "$mode" = check ]; then once "${@:3}"; else read_until "$@" || true; fi
}
rs_id=""
# read-after-write row 4: after a POST a lagging list shows no id, after a PUT a lagging GET the old body
settled "R-N: the rulesets named '$ND_NAME'" "$want_ids" ids_line "$rsfile"
if [ "$rrc" != 0 ]; then unread "the rulesets"
else
  ids=$rlast
  n=$(printf '%s' "$ids" | tr , '\n' | grep -c . || true)
  if [ "$mode" = setup ] && [ "$ids" != "$want_ids" ]; then
    problem "R-N: the rulesets named '$ND_NAME' read '$ids', not the ruleset this run wrote or kept ($want_ids)"
  elif [ "$n" = 0 ]; then
    problem "R-N: no ruleset named '$ND_NAME' (run this without --check to create it)"
  elif [ "$n" != 1 ]; then
    problem "R-N: $n rulesets named '$ND_NAME', expected exactly 1"
  else
    settled "R-N: ruleset $ids" "$(jq -S -c "$wl" "$rsfile")" live_wl "$ids"
    if [ "$rrc" != 0 ]; then unread "ruleset $ids (R-N)"
    elif [ -n "$(jq -r "$extras" "$work/live.json" 2>/dev/null)" ]; then
      problem "R-N: ruleset $ids has fields this script does not write: $(jq -r "$extras" "$work/live.json")"
    elif [ "$(jq -S -c "$wl" "$work/live.json")" = "$(jq -S -c "$wl" "$rsfile")" ]; then
      rs_id=$ids
      echo "R-N: ruleset $ids matches scripts/national-data-ruleset.json (no deletion, no force push, no bypass)."
    else
      echo "  It differs from national-data-ruleset.json:"
      echo "    expected: $(jq -S -c "$wl" "$rsfile")"
      echo "    live:     $(jq -S -c "$wl" "$work/live.json")"
      problem "R-N: ruleset $ids does not match scripts/national-data-ruleset.json"
    fi
  fi
fi
# read-after-write row 5: the branch's rules come from every active ruleset, so the listing must equal the whole
# expected string (a view while the rulesets propagate never matches)
settled "Rules on national-data" "deletion,non_fast_forward" nd_types
if [ "$rrc" = 0 ]; then
  echo "Rules on national-data: ${rlast:-none}"
  [ "$rlast" = "deletion,non_fast_forward" ] \
    || problem "national-data's rules must be exactly deletion,non_fast_forward (from every ruleset: no force push, no deletion, and nothing that could stop the national update's fast-forward push)"
else unread "the rules on national-data"; fi
# read-after-write row 7: after the push, a lagging read shows no branch
if [ "$pushed" = 1 ]; then read_until national-data "$SEED_COMMIT" read_branch || true; else once read_branch; fi
now=$rlast
if [ "$rrc" != 0 ]; then unread "branch national-data"
elif [ -z "$now" ]; then problem "national-data does not exist (run this without --check to create it)"
elif [ "$now" != "$head" ] && [ "$pushed" != 1 ]; then
  problem "national-data moved while this ran ($head, then $now): run this again"
elif [ "$pushed" = 1 ] && [ "$now" = "$SEED_COMMIT" ]; then
  desc="the pinned seed (no parents; listing sha256 $SEED_DIGEST)"
  echo "national-data: $now, $desc."
elif [ "$pushed" = 1 ]; then
  problem "national-data reads $now after the push, not the seed $SEED_COMMIT"
elif [ "$base_ok" = 1 ] && [ "$now" = "$SEED_COMMIT" ]; then echo "national-data: $now, $desc."
elif [ "$base_ok" = 1 ] && gate_ok "$now"; then
  desc="$desc, its listing (sha256 $gate_digest) attested by national-update.yml on main from a commit on main's first-parent line"
  echo "national-data: $now, $desc."
elif [ "$base_ok" = 1 ]; then
  problem "national-data at $now is $desc, and head is not the seed: the gate decides, and this run could not show it would accept this head: $gate_why"
else problem "national-data at $now is $desc (a reset is Brian's decision, hard stop 2)"; fi

if [ "$problems" = 0 ]; then
  echo "OK: national-data is ready for the national update: $now, $desc; ruleset $rs_id blocks its deletion and force pushes with no bypass, and its rules are exactly deletion,non_fast_forward."
  exit 0
fi
if [ -n "$changed" ]; then
  echo "This run changed: $changed."
  echo "NOT OK: $problems problem(s) above. Run this again with --check in a minute; send this output to the team if it repeats."
  exit 2
fi
echo "NOT OK: $problems problem(s) above. Nothing was changed on GitHub. Send this output to the team."
exit 1
