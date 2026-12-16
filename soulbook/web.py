"""FastAPI app + minimal UI (owner: Person D)."""
from __future__ import annotations

from fastapi import FastAPI, HTTPException
from fastapi.responses import HTMLResponse

from . import agent
from .onesoul import OneSoulClient

app = FastAPI(title="SoulBook")

PAGE = """<!doctype html><html><head><title>SoulBook</title><meta name=viewport content="width=device-width">
<style>body{font-family:system-ui;max-width:720px;margin:2rem auto;padding:0 1rem}
.card{border:1px solid #ddd;border-radius:12px;padding:1rem;margin:.5rem 0}button{padding:.5rem 1rem}
pre{white-space:pre-wrap;background:#f6f6f6;padding:1rem;border-radius:8px}</style></head><body>
<h1>SoulBook</h1><p>Turn a 1soul match into a real plan.</p><div id=matches></div><pre id=out></pre>
<script>
fetch('/api/matches').then(r=>r.json()).then(ms=>{document.getElementById('matches').innerHTML=ms.map(m=>
`<div class=card><b>${m.other_user_profile.first_name}</b> (${m.intent}, ${Math.round(m.compatibility_score*100)}%)<br>
${m.review_summary||''}<br><button onclick="book('${m.id}')">Book it</button></div>`).join('')});
async function book(id){const o=document.getElementById('out');o.textContent='Agent working...';
const r=await fetch('/api/book/'+id,{method:'POST'});const j=await r.json();
o.textContent=j.summary+'\\n\\n--- tool calls ---\\n'+j.trace.map(t=>t.tool+' '+JSON.stringify(t.input)).join('\\n');}
</script></body></html>"""


@app.get("/", response_class=HTMLResponse)
def index():
    return PAGE


@app.get("/api/matches")
def matches():
    return OneSoulClient().list_matches()


@app.post("/api/book/{match_id}")
def book(match_id: str):
    client = OneSoulClient()
    try:
        client.get_match(match_id)
    except Exception:
        raise HTTPException(404, "Unknown match")
    return agent.run(match_id, client=client)
