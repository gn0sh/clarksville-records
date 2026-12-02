BEGIN { rq = "\"$ROOT\" --out \"$OUT\" --requested \"$ROOT/config/national/requested.yml\" --" }
{ sub(/\r$/, "") }
/^[ \t]*#/ { next }
{ sub(/[ \t]+#.*$/, ""); sub(/[ \t]+$/, "") }
/^[^ \t]/ { injobs = ($0 ~ /^jobs:$/) }
{ match($0, /^ */); ind = RLENGTH; w = (injobs && job != "") ? job : "top"
  if (inblk && ($0 == "" || ind > bi)) blk = 1; else { blk = 0; inblk = 0 } }
!blk && /[\\]/ { esc = esc "," w }
!blk && /^[ \t]*(- )?[A-Za-z0-9_-]+:[ \t]+[|>][-+0-9]*$/ { inblk = 1; bi = ind }
envm != "" && !blk && $0 != "" && ind <= 4 { if (envn == "") denv = denv "," envm ":not-bare"; envm = "" }
!blk && /environment/ { if ($0 ~ /^    environment:$/ && w != "top") { envm = w; envn = "" }
  else if ($0 ~ /^    environment:[ \t]/) { v = $0; sub(/^    environment:[ \t]*/, "", v)
    denv = denv "," w ":" ((v ~ /^[A-Za-z0-9_-]+$/) ? v : "not-bare") }
  else denv = denv "," w ":not-bare" }
envm != "" && !blk && $0 != "" && ind > 4 { if ($0 ~ /^      name:/) { v = $0; sub(/^      name:[ \t]*/, "", v)
    envn = (v ~ /^[A-Za-z0-9_-]+$/) ? v : "not-bare"; denv = denv "," envm ":" envn }
  else if ($0 !~ /^      url:/) denv = denv "," envm ":not-bare" }
/(^|[^A-Za-z0-9_])secrets([^A-Za-z0-9_]|$)/ { v = $0; sub(/^[ \t]+[A-Za-z0-9_]+: /, "", v)
  dsec = dsec "," w ":" ((v == "${{ secrets.BUTTONDOWN_API_KEY }}" || v == "${{ secrets.MORNING_NOTE_CANARY_IDS }}") \
    ? substr(v, 13, length(v) - 15) : "other") }
/^permissions:/ { top = $0 }
/(^|[^A-Za-z0-9_])secrets([^A-Za-z0-9_]|$)/ { sec = sec "," ((injobs && job != "") ? job : "top") ":" \
  (($0 == "          BUTTONDOWN_API_KEY: ${{ secrets.BUTTONDOWN_COUNTS_KEY }}") ? "BUTTONDOWN_COUNTS_KEY" : "other") }
/request-counts|BUTTONDOWN_COUNTS_KEY/ { rc = rc "," ((injobs && job != "") ? job : "top") }
!injobs { next }
/^  [A-Za-z0-9_-]+:$/ { job = $0; sub(/^  /, "", job); sub(/:$/, "", job); pblk = ""; next }
/^    [A-Za-z0-9_-]+:/ { pblk = ($0 ~ /^    permissions:$/) ? job : "" }
job == "counts" && pblk == "counts" && /^      [A-Za-z0-9_-]+:/ { k = $0; gsub(/[ \t]/, "", k); cperm = cperm "," k }
job == "counts" && /^[ \t]+(- )?uses:/ { u = $0; sub(/^[ \t]+(- )?uses:[ \t]*/, "", u); sub(/@.*$/, "", u); cuses = cuses "," u }
job == "counts" && /^[ \t]+(- )?cache[A-Za-z0-9_-]*:/ { ccache = ccache ",cache" }
job == "counts" && /^    needs:/ { cn = $0; sub(/^    needs:[ \t]*/, "", cn) }
/^[ \t]+attestations:[ \t]*write$/ { attw = attw "," job }
/^[ \t]+contents:[ \t]*write$/ { contw = contw "," job }
/^[ \t]+pull-requests:[ \t]*write$/ { prw = prw "," job }
/^[ \t]+id-token:[ \t]*write$/ { idw = idw "," job }
/^[ \t]+[A-Za-z0-9_-]+:[ \t]*.?write.?$/ { k = $0; sub(/^[ \t]+/, "", k); sub(/:.*$/, "", k); wr = wr "," job ":" k }
/^    environment:/ { v = $0; sub(/^    environment:[ \t]*/, "", v); envs = envs "," job ":" v }
/^    uses:/ { juses = juses "," job }
/^    permissions:[ \t]*[^ \t]/ && !/^    permissions:[ \t]*[{][}]$/ { inl = inl "," job }
/^[ \t]+(- )?name:/ { n = $0; sub(/^[ \t]+(- )?name:[ \t]*/, "", n)
  if (n == gs) gate = gate "," job; if (n == os) oldpr = oldpr "," job }
job == "push" && /^    needs:/ { pn = $0; sub(/^    needs:[ \t]*/, "", pn) }
job == "counts" && /tools[.]national[.]request_counts import main/ { t = $0
  claunch = claunch "," ((gsub(/--requested/, "", t) == 1 && index($0, rq)) ? "requested" : "no-requested") }
END { if (envm != "" && envn == "") denv = denv "," envm ":not-bare"
  printf "denv=%s\ndsec=%s\nesc=%s\nclaunch=%s\n", substr(denv, 2), substr(dsec, 2), substr(esc, 2), substr(claunch, 2)
  printf "top=%s\ngate=%s\nattw=%s\ncontw=%s\nprw=%s\ninl=%s\noldpr=%s\npn=%s\n", top, substr(gate, 2),
  substr(attw, 2), substr(contw, 2), substr(prw, 2), substr(inl, 2), substr(oldpr, 2), pn
  printf "idw=%s\nwr=%s\nenvs=%s\njuses=%s\nsec=%s\n", substr(idw, 2), substr(wr, 2), substr(envs, 2),
  substr(juses, 2), substr(sec, 2)
  printf "cn=%s\ncperm=%s\ncuses=%s\nccache=%s\nrc=%s\n", cn, substr(cperm, 2), substr(cuses, 2), substr(ccache, 2),
  substr(rc, 2) }
