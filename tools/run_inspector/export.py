"""Export the inspector and recorded evidence as a self-contained offline view."""
import argparse
import json
from pathlib import Path
import re


def read_journal(path):
    if not path:
        return []
    with path.open("rb") as f:
        # A snapshot during a run may have an unfinished last line.
        return [json.loads(line) for line in f if line.endswith(b"\n") and line.strip()]


def load_json(path):
    return json.loads(path.read_text()) if path else None


def safe_json(value):
    return json.dumps(value, ensure_ascii=False, separators=(",", ":")).replace("<", "\\u003c")


def export(journal=None, record=None, context=None, fragment=False):
    events, evidence, annotation = read_journal(journal), load_json(record), load_json(context)
    if not events and not evidence:
        raise ValueError("provide a nonempty journal or evidence recording")
    if evidence and evidence.get("format") != "sr-evidence/1":
        raise ValueError("expected sr-evidence/1")
    if annotation and annotation.get("format") != "model-context/1":
        raise ValueError("expected model-context/1")
    # Do not combine a later or unrelated raw recording with this journal.
    if evidence and events:
        requests = [e.get("data", {}).get("request") for e in events if e.get("data", {}).get("request")]
        recorded = evidence["request"]
        if any({k:v for k,v in q.items() if k!="version"} !=
               {k:v for k,v in recorded.items() if k!="version"} for q in requests):
            raise ValueError("journal and evidence have different model requests")
        for event in events:
            data = event.get("data", {})
            for row in data.get("preview", []):
                i = row["id"]
                if i >= len(evidence["rows"]):
                    raise ValueError("journal and evidence have different state rows")
                reference = evidence["rows"][i]
                if row["truth"] != reference["truth"] or row["actions"] != reference["actions"][:len(row["actions"])]:
                    raise ValueError("journal and evidence have different state rows")
    s = Path(__file__).with_name("index.html").read_text()
    root = "srtl-inspector-preview"
    css = s.split("<style>", 1)[1].split("</style>", 1)[0]

    def scope_rule(match):
        selector = match.group(1).strip()
        if selector.startswith("@"):
            return match.group(1) + "{"
        return "\n" + ",".join("#" + root if x.strip() in (":root", "body")
            else "#" + root + " " + x.strip() for x in selector.split(",")) + "{"

    css = re.sub(r"([^{}]+)\{", scope_rule, css)
    css = css.replace("min-height:calc(100vh - 66px)", "min-height:0")
    css = css.replace("grid-template-columns:252px minmax(0,1fr)", "grid-template-columns:205px minmax(0,1fr)")
    for old, new in {
        "--ink:#172d40": "--ink:light-dark(#172d40,#e5edf4)",
        "--muted:#64758a": "--muted:light-dark(#64758a,#aab9c6)",
        "--line:#dce5e9": "--line:light-dark(#dce5e9,#3a4d5d)",
        "--paper:#fff": "--paper:light-dark(#fff,#253644)",
        "--bg:#f3f6f8": "--bg:light-dark(#f3f6f8,#182834)",
        "--blue:#155d9a": "--blue:light-dark(#155d9a,#a0cdea)",
        "background:#fff;": "background:var(--paper);",
        "background:white;": "background:var(--paper);",
        "background:#f4f7f9;": "background:light-dark(#f4f7f9,#1d2e3b);",
        "background:#f5f8fa;": "background:light-dark(#f5f8fa,#192b39);",
        "background:#edf5fa;": "background:light-dark(#edf5fa,#294050);",
        "color:#315b73;": "color:light-dark(#315b73,#c0ddee);",
        "background:#fff6f5;": "background:light-dark(#fff6f5,#442c2e);",
        "color:#6f5350": "color:light-dark(#6f5350,#f0c1b9)",
    }.items():
        css = css.replace(old, new)
    css += '''
#srtl-inspector-preview{color-scheme:light dark;border:1px solid var(--line);border-radius:12px;overflow:hidden;min-width:0}
#srtl-inspector-preview .main{padding:20px 18px 25px}
#srtl-inspector-preview .timeline{display:flex;align-items:center;gap:8px;flex-wrap:wrap;padding:12px 18px;background:var(--paper);border-bottom:1px solid var(--line)}
#srtl-inspector-preview .timeline input[type=range]{flex:1;min-width:100px;accent-color:#187767}
#srtl-inspector-preview .timeline-count{font-variant-numeric:tabular-nums;color:var(--muted);min-width:84px;text-align:center}
#srtl-inspector-preview .timeline button{min-width:40px}
#srtl-inspector-preview .tablewrap{overflow:auto}
@media(max-width:800px){#srtl-inspector-preview .layout{grid-template-columns:178px minmax(0,1fr)}#srtl-inspector-preview .split{grid-template-columns:1fr}#srtl-inspector-preview .grid{grid-template-columns:repeat(2,minmax(0,1fr))}#srtl-inspector-preview .main{padding:16px 12px}}
@media(max-width:690px){#srtl-inspector-preview .layout{display:block}#srtl-inspector-preview nav{display:flex;overflow-x:auto;gap:4px}#srtl-inspector-preview .stage{min-width:max-content;display:flex;min-height:44px}#srtl-inspector-preview .stage small,#srtl-inspector-preview .side-note,#srtl-inspector-preview aside .eyebrow{display:none}#srtl-inspector-preview aside{padding:8px}#srtl-inspector-preview .top,#srtl-inspector-preview .timeline{padding:10px}}
'''
    body = s.split("<body>", 1)[1].split("<script>", 1)[0].strip()
    body = re.sub(r'<span class="status" id="connection">.*?</button></div></header>',
                  '<span class="status ok" id="connection">Recorded run</span></div></header>', body, count=1)
    body = body.replace("</header>", '''</header>
<div class="timeline" id="journal-timeline">
  <label for="journal-pos"><strong>Run replay</strong></label>
  <button type="button" class="btn cursor-interaction" id="journal-back" aria-label="Previous recorded event">‹</button>
  <input type="range" id="journal-pos" min="0" max="0" value="0" aria-label="Recorded event position">
  <button type="button" class="btn cursor-interaction" id="journal-next" aria-label="Next recorded event">›</button>
  <span class="timeline-count" id="journal-count">0 / 0</span>
  <button type="button" class="btn cursor-interaction" id="journal-start">Rewind</button>
  <button type="button" class="btn primary cursor-interaction" id="journal-end">End</button>
</div>''', 1)
    body = body.replace("Local viewer · No evidence leaves your browser or local server. Results describe the supplied finite model and selected requirements.", "Recorded finite-model evidence · findings concern the model and scope shown.")
    js = s.split("<script>", 1)[1].split("</script>", 1)[0]
    js = js[:js.index("function stopLive()")]
    js = js.replace("const $=id=>document.getElementById(id);",
                    "const root=document.getElementById('srtl-inspector-preview');\nconst $=id=>root.querySelector('#'+id);")
    js = js.replace("b.type='button';b.onclick=fn;", "b.type='button';b.classList.add('cursor-interaction');b.onclick=fn;")
    js = js.replace("Open a saved sr-evidence/1 JSON recording or a modelcheck-run/1 JSONL journal. Choose Example run to explore a small illustrative model.", "Advance the replay to see recorded events. No checker report is available yet.")
    js += "\nconst recordedEvidence=" + safe_json(evidence) + ";\nconst recordedEvents=" + safe_json(events) + ";\nconst providedContext=" + safe_json(annotation) + ";\n"
    js += '''
source='offline';
current='harness';
let eventPosition=recordedEvents.length;
const updateReplay=(value)=>{
  const prior={current,active,focus,picked,tracePos,filter,logicFilter};
  reset();
  eventPosition=Math.max(0,Math.min(recordedEvents.length,Number(value)));
  if(!recordedEvents.length&&recordedEvidence)loadEvidence(recordedEvidence);
  else {
    for(const ev of recordedEvents.slice(0,eventPosition))recordEvent(ev);
    if(eventPosition===recordedEvents.length&&recordedEvidence){
      for(const b of actualBackends()){if(b.stats&&b.report)b.fullRows=recordedEvidence.rows}
      state.differences=recordedEvidence.differences||[];
    }
  }
  if(providedContext){state.modelContext=providedContext;state.name=providedContext.title||state.name}
  current=prior.current;
  if(state.backends.has(prior.active))active=prior.active;
  focus=prior.focus;picked=prior.picked;tracePos=prior.tracePos;
  filter=prior.filter;logicFilter=prior.logicFilter;
  $('journal-pos').value=String(eventPosition);
  $('journal-count').textContent=eventPosition+' / '+recordedEvents.length;
  $('journal-back').disabled=eventPosition===0;
  $('journal-next').disabled=eventPosition===recordedEvents.length;
  $('journal-start').disabled=eventPosition===0;
  $('journal-end').disabled=eventPosition===recordedEvents.length;
  $('connection').textContent=recordedEvents.length?(eventPosition===recordedEvents.length?'Recorded journal · end':'Replay · event '+eventPosition):'Recorded evidence';
  $('connection').className='status '+(eventPosition===recordedEvents.length?'ok':'live');
  $('message').replaceChildren();
  render();
};
$('backend').onchange=()=>{active=$('backend').value;focus=state.request?.initial?.[0]??0;tracePos=0;render()};
$('journal-pos').max=String(recordedEvents.length);
$('journal-pos').oninput=e=>updateReplay(e.target.value);
$('journal-back').onclick=()=>updateReplay(eventPosition-1);
$('journal-next').onclick=()=>updateReplay(eventPosition+1);
$('journal-start').onclick=()=>updateReplay(0);
$('journal-end').onclick=()=>updateReplay(recordedEvents.length);
if(!recordedEvents.length)$('journal-timeline').style.display='none';
updateReplay(recordedEvents.length);
'''
    result = '<div id="' + root + '">\n<style>' + css + '</style>\n' + body + '\n<script>\n(()=>{\n' + js + '\n})();\n</script>\n</div>\n'
    if fragment:
        return result
    return '<!doctype html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>Recorded Run Inspector</title></head><body style="margin:0">' + result + '</body></html>'


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--journal", type=Path)
    p.add_argument("--record", type=Path)
    p.add_argument("--context", type=Path)
    p.add_argument("--fragment", action="store_true", help="Embeddable offline fragment for AI tools")
    p.add_argument("--output", "-o", type=Path, required=True)
    p.add_argument("--max-bytes", type=int, default=None)
    a = p.parse_args()
    try:
        result = export(a.journal, a.record, a.context, a.fragment)
        size = len(result.encode())
        cap = a.max_bytes if a.max_bytes is not None else (1_000_000 if a.fragment else 64*1024*1024)
        if size > cap:
            raise ValueError(f"export exceeds {cap} bytes; omit full evidence and export the bounded journal, or choose a larger standalone limit")
        a.output.write_text(result)
    except (OSError, ValueError) as exc:
        p.error(str(exc))
    print(f"Saved {a.output} ({size} bytes)")


if __name__ == "__main__":
    main()
