# surf/lib/read.sh — title/url/text/html/attr/count/list/eval. Sourced by surf.sh.

cmd_title() { if _want_json "$@"; then run_js 'JSON.stringify({title:document.title})'; else run_js 'document.title'; fi; }
cmd_url()   { if _want_json "$@"; then run_js 'JSON.stringify({url:location.href})'; else run_js 'location.href'; fi; }

cmd_text() {
  [ "${1-}" ] || die "text needs a selector"
  local sel
  for a in "$@"; do [ "$a" != "--json" ] && sel="$a"; done
  sel="$(_surf_sel "$sel")"
  if _want_json "$@"; then
    run_js "$(printf '(function(){var s=%s;var e=document.querySelector(s);return JSON.stringify({selector:s,found:!!e,text:e?String(e.textContent).trim().slice(0,10000):null})})()' "$(js_str "$sel")")"
    return
  fi
  run_js "$(printf '(function(){var e=document.querySelector(%s);return e?String(e.textContent).trim().slice(0,10000):"NOT_FOUND"})()' "$(js_str "$sel")")"
}
cmd_html() {
  [ "${1-}" ] || die "html needs a selector"
  local sel; for a in "$@"; do [ "$a" != "--json" ] && sel="$a"; done
  sel="$(_surf_sel "$sel")"
  if _want_json "$@"; then
    run_js "$(printf '(function(){var s=%s;var e=document.querySelector(s);return JSON.stringify({selector:s,found:!!e,html:e?e.outerHTML:null})})()' "$(js_str "$sel")")"
  else
    run_js "$(printf '(function(){var e=document.querySelector(%s);return e?e.outerHTML:"NOT_FOUND"})()' "$(js_str "$sel")")"
  fi
}
cmd_count() {
  [ "${1-}" ] || die "count needs a selector"
  local sel
  for a in "$@"; do [ "$a" != "--json" ] && sel="$a"; done
  sel="$(_surf_sel "$sel")"
  if _want_json "$@"; then
    run_js "$(printf 'JSON.stringify({selector:%s,count:document.querySelectorAll(%s).length})' "$(js_str "$sel")" "$(js_str "$sel")")"
    return
  fi
  run_js "$(printf '(function(){return String(document.querySelectorAll(%s).length)})()' "$(js_str "$sel")")"
}
cmd_attr() {
  local sel="" name=""
  for a in "$@"; do case "$a" in --json) ;; *) if [ -z "$sel" ]; then sel="$a"; else [ -z "$name" ] && name="$a"; fi ;; esac; done
  [ -n "$sel" ] && [ -n "$name" ] || die "attr needs <selector> <name>"
  sel="$(_surf_sel "$sel")"
  if _want_json "$@"; then
    run_js "$(printf '(function(){var e=document.querySelector(%s);return JSON.stringify({selector:%s,name:%s,found:!!e,value:e?String(e.getAttribute(%s)):null})})()' "$(js_str "$sel")" "$(js_str "$sel")" "$(js_str "$name")" "$(js_str "$name")")"
  else
    run_js "$(printf '(function(){var e=document.querySelector(%s);return e?String(e.getAttribute(%s)):"NOT_FOUND"})()' "$(js_str "$sel")" "$(js_str "$name")")"
  fi
}
cmd_list() {
  [ "${1-}" ] || die "list needs a selector"
  run_js "$(printf 'JSON.stringify(Array.prototype.slice.call(document.querySelectorAll(%s),0,1000).map(function(e){return String(e.textContent).trim().slice(0,500)}))' "$(js_str "$1")")"
}
cmd_eval()  { [ "${1-}" ] || die "eval needs js"; run_js "$1"; }

# ── table: scrape an HTML <table> to {headers, rows} (pure JS) ─────────────────
# v1 ignores colspan/rowspan (cells taken in source order). First row with <th>
# is treated as headers; else headers=null and every row is data. Rows capped 1000.
cmd_table() {
  local sel="${1-table}"
  for a in "$@"; do [ "$a" != "--json" ] && sel="$a"; done
  local seljson; seljson="$(js_str "$sel")"
  run_js "(function(){var t=document.querySelector($seljson);if(!t)return JSON.stringify({ok:false,err:\"not_found\"});var trs=t.querySelectorAll(\"tr\");var out=[];for(var i=0;i<trs.length;i++){var c=Array.prototype.map.call(trs[i].querySelectorAll(\"td,th\"),function(x){return String(x.textContent).replace(/\\s+/g,\" \").trim()});if(c.length)out.push(c)}var headers=null,rows=out;if(out.length&&trs[0].querySelector(\"th\")){headers=out[0];rows=out.slice(1)}return JSON.stringify({headers:headers,rows:rows.slice(0,1000),truncated:rows.length>1000})})()"
}

# ── cookie: read document.cookie (JS-readable = non-HttpOnly only) ──────────────
# HttpOnly cookies (sessions, auth) are NOT visible to JS by design — that's the
# browser protecting them, not a surf bug. For those you need a CDP tool.
cmd_cookie() {
  local name="" json=false
  for a in "$@"; do case "$a" in --json) json=true ;; *) name="$a" ;; esac; done
  if [ -n "$name" ]; then
    run_js "$(printf '(function(){var m=document.cookie.split(/;\\s*/);for(var i=0;i<m.length;i++){var p=m[i];var idx=p.indexOf("=");var k=decodeURIComponent(idx<0?p:p.slice(0,idx));if(k===%s)return decodeURIComponent(idx<0?"":p.slice(idx+1))}return "NOT_FOUND"})()' "$(js_str "$name")")"
  elif $json; then
    run_js '(function(){var o={};document.cookie.split(/;\s*/).forEach(function(p){if(!p)return;var idx=p.indexOf("=");var k=decodeURIComponent(idx<0?p:p.slice(0,idx));o[k]=idx<0?"":decodeURIComponent(p.slice(idx+1))});return JSON.stringify(o)})()'
  else
    run_js 'document.cookie || "(no readable cookies — HttpOnly cookies are hidden from JS)"'
  fi
}

# ── localstorage: read window.localStorage (fully JS-accessible) ───────────────
cmd_localstorage() {
  local key="" json=false
  for a in "$@"; do case "$a" in --json) json=true ;; *) key="$a" ;; esac; done
  if [ -n "$key" ]; then
    run_js "$(printf '(function(){var v=localStorage.getItem(%s);return v===null?"NOT_FOUND":v})()' "$(js_str "$key")")"
  else
    # dump all keys; cap each value at 2000 chars to stay agent-friendly
    run_js '(function(){var o={};for(var i=0;i<localStorage.length;i++){var k=localStorage.key(i);var v=localStorage.getItem(k)||"";o[k]=v.length>2000?v.slice(0,2000)+"…[truncated]":v}return JSON.stringify(o)})()'
  fi
}

# ── snapshot: compact DOM/a11y snapshot with stable @eN refs ─────────────────
# Stamps data-surf-ref="eN" on visible elements in the live tab so follow-up
# commands (`surf click @e3`, `surf fill @e2 "hi"`, `surf text @e1`) work
# without brittle CSS selectors. `-i` restricts to interactive elements only.
cmd_snapshot() {
  local interactive=false want_json=false max_n=150
  while [ $# -gt 0 ]; do
    case "$1" in
      -i|--interactive) interactive=true; shift ;;
      --json)           want_json=true; shift ;;
      --max)            [ $# -ge 2 ] || die "snapshot: --max needs a number"; max_n="$2"; shift 2 ;;
      -*)               die "snapshot: unknown flag $1 (usage: surf snapshot [-i] [--json] [--max N])" ;;
      *)                die "snapshot: unexpected arg $1" ;;
    esac
  done
  [[ "$max_n" =~ ^[0-9]+$ ]] || die "snapshot: --max needs a number"
  local inter_js="false"; $interactive && inter_js="true"
  local json_js="false"; $want_json && json_js="true"
  run_js "(function(){
    var INTER=${inter_js}, AS_JSON=${json_js}, MAX=${max_n};
    document.querySelectorAll('[data-surf-ref]').forEach(function(el){el.removeAttribute('data-surf-ref')});
    var interSel='a[href],button,input:not([type=\"hidden\"]),textarea,select,[role=\"button\"],[role=\"link\"],[role=\"textbox\"],[role=\"searchbox\"],[role=\"checkbox\"],[role=\"radio\"],[role=\"combobox\"],[role=\"tab\"],[role=\"menuitem\"],[role=\"switch\"],[contenteditable=\"true\"],[tabindex]:not([tabindex=\"-1\"])';
    var fullSel=interSel+',h1,h2,h3,h4,h5,h6,nav,main,form,table,[role=\"heading\"],[role=\"navigation\"],[role=\"main\"],[role=\"dialog\"],[role=\"alert\"]';
    var nodes=document.querySelectorAll(INTER?interSel:fullSel);
    var out=[], idx=0;
    function roleOf(el){
      var r=el.getAttribute('role'); if(r) return r;
      var t=el.tagName;
      if(t==='A') return 'link';
      if(t==='BUTTON') return 'button';
      if(t==='TEXTAREA') return 'textbox';
      if(t==='SELECT') return 'combobox';
      if(t==='INPUT'){
        var tp=(el.getAttribute('type')||'text').toLowerCase();
        if(tp==='submit'||tp==='button'||tp==='reset') return 'button';
        if(tp==='checkbox'||tp==='radio') return tp;
        if(tp==='search') return 'searchbox';
        return 'textbox';
      }
      if(/^H[1-6]$/.test(t)) return 'heading';
      if(el.isContentEditable) return 'textbox';
      return t.toLowerCase();
    }
    // Never print secrets: password / card / one-time-code fields are masked.
    function isSecret(el){
      return el.type==='password'||/(^|\\s)(current-password|new-password|one-time-code|cc-[a-z-]+)(\\s|\$)/i.test(el.getAttribute('autocomplete')||'');
    }
    function labelOf(el){
      var s=el.getAttribute('aria-label')||el.getAttribute('placeholder')||el.getAttribute('title')||el.getAttribute('alt')||'';
      if(!s&&el.id){var lb=document.querySelector('label[for=\"'+CSS.escape(el.id)+'\"]');if(lb)s=lb.textContent||'';}
      if(!s&&(el.tagName==='INPUT'||el.tagName==='TEXTAREA'||el.tagName==='SELECT')) s=(isSecret(el)?'':el.value)||el.name||'';
      if(!s) s=el.textContent||'';
      return String(s).replace(/\\s+/g,' ').trim().slice(0,90);
    }
    for(var i=0;i<nodes.length&&idx<MAX;i++){
      var el=nodes[i];
      var cs=getComputedStyle(el);
      if(cs.display==='none'||cs.visibility==='hidden'||cs.opacity==='0') continue;
      var rect=el.getBoundingClientRect();
      if(rect.width<=0&&rect.height<=0) continue;
      idx++;
      var id='e'+idx;
      el.setAttribute('data-surf-ref',id);
      var item={ref:'@'+id,role:roleOf(el),name:labelOf(el),tag:el.tagName};
      if(el.tagName==='A'&&el.getAttribute('href')) item.href=el.getAttribute('href').slice(0,120);
      if((el.tagName==='INPUT'||el.tagName==='TEXTAREA')&&el.value) item.value=isSecret(el)?'[hidden]':String(el.value).slice(0,60);
      if(el.disabled) item.disabled=true;
      out.push(item);
    }
    if(AS_JSON) return JSON.stringify(out);
    if(!out.length) return '(no matching visible elements)';
    return out.map(function(o){
      var line=o.ref+' ['+o.role+']';
      if(o.name) line+=' \"'+o.name+'\"';
      if(o.value&&o.value!==o.name) line+=' value=\"'+o.value+'\"';
      if(o.disabled) line+=' (disabled)';
      return line;
    }).join('\\n');
  })()"
}
