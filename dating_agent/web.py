"""Giao diện web nhỏ chạy trên máy bạn (127.0.0.1) để dán tin nhắn, duyệt nháp và xem đánh giá."""

from __future__ import annotations

from fastapi import FastAPI, HTTPException
from fastapi.responses import HTMLResponse
from pydantic import BaseModel

from . import assessor, drafter, simulator
from .app import App, load_app, parse_pasted
from .llm import RefusedError


class NewMatch(BaseModel):
    name: str
    app: str = ""
    bio: str = ""


class Paste(BaseModel):
    text: str
    sender: str | None = None  # 'them' / 'me'; bỏ trống để tự nhận dạng theo tiền tố 'Tên:'


class DraftReq(BaseModel):
    hint: str = ""


class LevelReq(BaseModel):
    level: str


class NotesReq(BaseModel):
    notes: str


class SimStart(BaseModel):
    name: str
    level: str | None = None
    bio: str = ""


class SimTurnReq(BaseModel):
    text: str | None = None
    hint: str = ""


class SimCorrect(BaseModel):
    text: str


class ApproveReq(BaseModel):
    variant: int = 1
    edited_text: str | None = None


def create_app(app_ctx: App | None = None) -> FastAPI:
    ctx = app_ctx or load_app()
    api = FastAPI(title="Dating agent")

    def match_or_404(name: str):
        try:
            return ctx.store.get_match(name)
        except KeyError as e:
            raise HTTPException(404, str(e))

    @api.get("/", response_class=HTMLResponse)
    def index():
        return PAGE

    @api.get("/api/report")
    def report():
        return assessor.pipeline_report(ctx.store, ctx.profile)

    @api.get("/api/levels")
    def levels():
        return [{"id": lv.id, "name": lv.name, "confirm": lv.requires_owner_confirmation}
                for lv in ctx.profile.relationship_levels]

    @api.get("/api/sims")
    def sims():
        out = []
        for m in ctx.store.list_matches(sandbox=True):
            lv = ctx.profile.level(m.level)
            out.append({"name": m.name, "level": lv.name if lv else "", "messages": len(ctx.store.messages(m.id))})
        return out

    @api.post("/api/sims")
    def sim_start(body: SimStart):
        try:
            simulator.start(ctx.store, ctx.profile, body.name.strip(), body.level or None, body.bio)
        except ValueError as e:
            raise HTTPException(400, str(e))
        return {"ok": True}

    @api.post("/api/sims/{name}/turn")
    def sim_turn(name: str, body: SimTurnReq):
        match_or_404(name)
        try:
            return simulator.turn(ctx.store, ctx.llm, ctx.profile, name, body.text, body.hint).__dict__
        except ValueError as e:
            raise HTTPException(400, str(e))
        except RefusedError as e:
            raise HTTPException(422, str(e))

    @api.post("/api/sims/drafts/{draft_id}/correct")
    def sim_correct(draft_id: int, body: SimCorrect):
        try:
            simulator.correct(ctx.store, draft_id, body.text)
        except (KeyError, ValueError) as e:
            raise HTTPException(400, str(e))
        return {"ok": True}

    @api.post("/api/matches")
    def add_match(body: NewMatch):
        try:
            ctx.store.add_match(body.name.strip(), body.app, body.bio)
        except Exception as e:  # trùng tên
            raise HTTPException(400, str(e))
        return {"ok": True}

    @api.get("/api/matches/{name}")
    def match_detail(name: str):
        m = match_or_404(name)
        return {
            "match": m.__dict__,
            "messages": [x.__dict__ for x in ctx.store.messages(m.id)],
            "drafts": [d.__dict__ for d in ctx.store.pending_drafts() if d.match_id == m.id],
            "assessment": ctx.store.latest_assessment(m.id),
            "levels": [{"id": lv.id, "name": lv.name, "confirm": lv.requires_owner_confirmation}
                       for lv in ctx.profile.relationship_levels],
            "level": (lv.id if (lv := ctx.profile.level(m.level)) else None),
        }

    @api.post("/api/matches/{name}/level")
    def set_level(name: str, body: LevelReq):
        match_or_404(name)
        if body.level not in {lv.id for lv in ctx.profile.relationship_levels}:
            raise HTTPException(400, f"Không có mức '{body.level}'")
        ctx.store.set_match_level(name, body.level)
        return {"ok": True}

    @api.post("/api/matches/{name}/notes")
    def set_notes(name: str, body: NotesReq):
        match_or_404(name)
        ctx.store.set_match_notes(name, body.notes)
        return {"ok": True}

    @api.post("/api/matches/{name}/messages")
    def add_messages(name: str, body: Paste):
        m = match_or_404(name)
        if body.sender in ("me", "them"):
            rows = [(body.sender, body.text)]
        else:
            rows = parse_pasted(body.text, ctx.profile.me.name)
        for sender, text in rows:
            ctx.store.add_message(m.id, sender, text)
        return {"added": len(rows)}

    @api.post("/api/matches/{name}/draft")
    def make_draft(name: str, body: DraftReq):
        match_or_404(name)
        try:
            res = drafter.draft_reply(ctx.store, ctx.llm, ctx.profile, name, body.hint)
        except RefusedError as e:
            raise HTTPException(422, str(e))
        return {"draft_id": res.draft_id}

    @api.post("/api/drafts/{draft_id}/approve")
    def approve(draft_id: int, body: ApproveReq):
        try:
            return {"final": drafter.approve(ctx.store, draft_id, body.variant, body.edited_text)}
        except (KeyError, ValueError) as e:
            raise HTTPException(400, str(e))

    @api.post("/api/drafts/{draft_id}/reject")
    def reject(draft_id: int):
        drafter.reject(ctx.store, draft_id)
        return {"ok": True}

    @api.post("/api/matches/{name}/assess")
    def assess(name: str):
        match_or_404(name)
        try:
            return assessor.assess(ctx.store, ctx.llm, ctx.profile, name)
        except RefusedError as e:
            raise HTTPException(422, str(e))

    return api


PAGE = """<!DOCTYPE html>
<html lang="vi"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>Dating agent</title>
<style>
 body{font-family:system-ui,sans-serif;margin:0;background:#f6f6f8;color:#222}
 header{background:#fff;border-bottom:1px solid #ddd;padding:12px 20px;font-weight:600}
 main{display:grid;grid-template-columns:320px 1fr;gap:16px;padding:16px;max-width:1200px;margin:auto}
 .card{background:#fff;border:1px solid #e2e2e6;border-radius:10px;padding:14px;margin-bottom:12px}
 .m{cursor:pointer}.m:hover{border-color:#999}.sel{border-color:#d33}
 .score{float:right;font-weight:700}.muted{color:#777;font-size:13px}
 .msg{padding:6px 10px;border-radius:12px;margin:4px 0;max-width:75%;white-space:pre-wrap}
 .me{background:#fde2e4;margin-left:auto}.them{background:#eef}
 .flag{color:#a40;font-size:13px}.variant{border:1px solid #ddd;border-radius:8px;padding:8px;margin:6px 0}
 textarea,input{width:100%;box-sizing:border-box;font:inherit;padding:6px;margin:4px 0}
 button{font:inherit;padding:6px 12px;border-radius:6px;border:1px solid #bbb;background:#fff;cursor:pointer;margin:2px}
 button.primary{background:#d33;color:#fff;border-color:#d33}
</style></head><body>
<header>Dating agent · nháp và duyệt</header>
<main>
 <section>
  <div class="card"><b>Thêm đối tượng</b>
   <input id="nm" placeholder="Tên"><input id="na" placeholder="App (tinder, facebook...)">
   <textarea id="nb" rows="2" placeholder="Bio / ghi chú"></textarea>
   <button onclick="addMatch()">Thêm</button></div>
  <div id="list"></div>
  <div class="card"><b>Giả lập chat</b> <span class="muted">bạn đóng vai người kia, agent trả lời như bạn</span>
   <input id="sn" placeholder="Tên nhân vật bạn đóng vai"><select id="sl"></select>
   <textarea id="sb" rows="2" placeholder="Mô tả nhân vật (không bắt buộc)"></textarea>
   <button onclick="startSim()">Bắt đầu / làm mới</button></div>
  <div id="sims"></div>
 </section>
 <section id="detail"><div class="card muted">Chọn một đối tượng bên trái.</div></section>
</main>
<script>
let cur=null;
const esc=s=>String(s??'').replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
async function j(url,opt){const r=await fetch(url,opt);const d=await r.json();if(!r.ok)throw new Error(d.detail||r.status);return d}
const post=(url,body)=>j(url,{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(body||{})});
async function loadList(){
 const rows=await j('/api/report');
 document.getElementById('list').innerHTML=rows.map(r=>`<div class="card m ${r.name===cur?'sel':''}" data-n="${esc(r.name)}">
  <span class="score">${r.score??'--'}</span><b>${esc(r.name)}</b> <span class="muted">${esc(r.app)}</span>
  <div class="muted">${esc(r.stage)}${r.level?' · '+esc(r.level):''}${r.stale?' · cần đánh giá lại':''} · ${r.messages} tin${r.waiting_on==='bạn'?' · <b>đến lượt bạn</b>':''}${r.pending_drafts?' · '+r.pending_drafts+' nháp':''}</div>
  ${r.red_flags.length?`<div class="flag">⚠ ${esc(r.red_flags.join('; '))}</div>`:''}</div>`).join('');
 document.querySelectorAll('.m').forEach(e=>e.onclick=()=>{cur=e.dataset.n;loadList();loadDetail()});
}
let simLast=null;
async function loadSims(){
 const [lv,ss]=await Promise.all([j('/api/levels'),j('/api/sims')]);
 sl.innerHTML=lv.map(l=>`<option value="${esc(l.id)}">${esc(l.name)}</option>`).join('');
 sims.innerHTML=ss.map(r=>`<div class="card m sim ${r.name===cur?'sel':''}" data-n="${esc(r.name)}">🧪 <b>${esc(r.name)}</b> <span class="muted">${esc(r.level)} · ${r.messages} tin</span></div>`).join('');
 document.querySelectorAll('.sim').forEach(e=>e.onclick=()=>{cur=e.dataset.n;simLast=null;loadSims();loadDetail()});
}
async function startSim(){try{await post('/api/sims',{name:sn.value,level:sl.value,bio:sb.value});cur=sn.value;simLast=null;sn.value=sb.value='';loadSims();loadDetail()}catch(e){alertBox(e)}}
async function simSend(useText){
 const t=useText?simText.value.trim():null;const h=useText?'':simHint.value.trim();if(useText&&!t)return;
 simBtn.disabled=true;simBtn.textContent='Đang trả lời...';
 try{if(t){simText.value=''}simLast=await post(`/api/sims/${encodeURIComponent(cur)}/turn`,{text:t,hint:h})}catch(e){alertBox(e)}
 loadSims();loadDetail();
}
function simEdit(){const box=document.getElementById('simEditBox');box.innerHTML=`<textarea id="simFix" rows="3">${esc(simLast.reply)}</textarea><button class="primary" onclick="simSave()">Lưu bản sửa</button>`}
async function simSave(){const t=simFix.value.trim();if(!t)return;await post(`/api/sims/drafts/${simLast.draft_id}/correct`,{text:t});simLast.reply=t;simLast.edited=true;loadDetail()}
function simView(d){
 const L=simLast;
 return `<div class="card"><b>🧪 Giả lập: ${esc(d.match.name)}</b> <span class="muted">${esc((d.levels.find(l=>l.id===d.level)||{}).name||'')} · ${esc(d.match.bio)}</span>
  <div style="margin-top:8px">${d.messages.map(m=>`<div class="msg ${m.sender}">${esc(m.text)}</div>`).join('')||'<div class="muted">Chưa có tin nhắn. Gõ tin của nhân vật, hoặc để agent mở lời.</div>'}</div>
  ${L?`<div class="card"><div class="muted">Lượt vừa rồi${L.edited?' · đã sửa':''}</div>
   ${L.would_pause?'<div class="flag">⏸ Ngoài đời, agent sẽ dừng ở đây để bạn tự quyết.</div>':''}
   ${L.flags.map(f=>`<div class="flag">⚠ ${esc(f)}</div>`).join('')}
   ${L.alternatives.map(a=>`<div class="variant muted">Phương án khác: ${esc(a)}</div>`).join('')}
   <div class="muted">${esc(L.rationale)}</div>
   <div id="simEditBox"><button onclick="simEdit()">Sửa câu trả lời này</button> <span class="muted">agent sẽ học từ bản sửa</span></div></div>`:''}
  <textarea id="simText" rows="2" placeholder="Bạn (đóng vai ${esc(d.match.name)}) nhắn..."></textarea>
  <button class="primary" id="simBtn" onclick="simSend(true)">Gửi</button>
  <input id="simHint" placeholder="Gợi ý cho agent khi tự nhắn (không bắt buộc)">
  <button onclick="simSend(false)">Để agent tự nhắn tiếp</button></div>`;
}
async function addMatch(){
 try{await post('/api/matches',{name:nm.value,app:na.value,bio:nb.value});cur=nm.value;nm.value=na.value=nb.value='';loadList();loadDetail()}catch(e){alertBox(e)}
}
function alertBox(e){document.getElementById('err')?.remove();document.getElementById('detail').insertAdjacentHTML('afterbegin',`<div id="err" class="card flag">${esc(e.message||e)}</div>`)}
async function loadDetail(){
 if(!cur)return;
 const d=await j('/api/matches/'+encodeURIComponent(cur));
 const a=d.assessment;LV=d.levels;
 if(d.match.sandbox){document.getElementById('detail').innerHTML=simView(d);return}
 document.getElementById('detail').innerHTML=`
 <div class="card"><b>${esc(d.match.name)}</b> <span class="muted">${esc(d.match.app)} · ${esc(d.match.bio)}</span>
  ${d.levels.length?`<div>Mức quan hệ: <select onchange="pickLevel(this, ${esc(JSON.stringify(d.level))})">${d.levels.map(l=>`<option value="${esc(l.id)}" ${l.id===d.level?'selected':''}>${esc(l.name)}</option>`).join('')}</select></div>`:''}
  <details ${d.match.notes?'open':''}><summary class="muted">Ghi chú bạn xác nhận (ký ức chung, inside joke, điều được phép chia sẻ)</summary>
   <textarea id="notes" rows="3">${esc(d.match.notes)}</textarea><button onclick="saveNotes()">Lưu ghi chú</button></details>
  <div style="margin-top:8px">${d.messages.map(m=>`<div class="msg ${m.sender}">${esc(m.text)}</div>`).join('')||'<div class="muted">Chưa có tin nhắn.</div>'}</div></div>
 <div class="card"><b>Dán tin nhắn mới của đối phương</b>
  <textarea id="paste" rows="3" placeholder="Dán tin nhắn. Nhiều dòng dạng 'Tên: nội dung' cũng được, dòng 'Me:' là của bạn."></textarea>
  <button onclick="addMsg('them')">Tin của đối phương</button><button onclick="addMsg(null)">Tự nhận dạng theo tiền tố</button></div>
 <div class="card"><b>Soạn nháp</b><input id="hint" placeholder="Chỉ dẫn thêm (không bắt buộc), vd: hỏi về công việc">
  <button class="primary" id="bd" onclick="mkDraft()">Soạn nháp</button>
  ${d.drafts.map(dr=>`<div class="card">
   <div class="muted">Nháp #${dr.id}${dr.needs_human?' · <b class="flag">cần bạn tự quyết</b>':''}</div>
   ${dr.variants.map((v,i)=>`<div class="variant">${esc(v)}<br><button onclick="approve(${dr.id},${i+1})">Duyệt phương án ${i+1}</button><button onclick="edit(${dr.id},${i+1},this)">Sửa</button></div>`).join('')}
   <div class="muted">${esc(dr.rationale)}</div>
   ${dr.flags.map(f=>`<div class="flag">⚠ ${esc(f)}</div>`).join('')}
   <button onclick="reject(${dr.id})">Bỏ</button></div>`).join('')}
 </div>
 <div class="card"><b>Đánh giá tương hợp</b> <button id="ba" onclick="assess()">${a?'Đánh giá lại':'Đánh giá'}</button>
  ${a?`<h2>${a.overall_score}/100 <span class="muted">độ tin cậy ${esc(a.confidence)}</span></h2>
  <p>${esc(a.summary)}</p>
  <ul>${a.criteria.map(c=>`<li><b>${esc(c.name)}</b>: ${c.score}/10${c.known?'':' (chưa đủ thông tin)'}. <span class="muted">${esc(c.evidence)}</span></li>`).join('')}</ul>
  ${a.green_flags.length?`<p>👍 ${esc(a.green_flags.join('; '))}</p>`:''}
  ${(a.red_flags.length||a.dealbreaker_hits.length)?`<p class="flag">⚠ ${esc(a.red_flags.concat(a.dealbreaker_hits).join('; '))}</p>`:''}
  ${a.open_questions.length?`<p class="muted">Nên tìm hiểu: ${esc(a.open_questions.join('; '))}</p>`:''}
  <p><b>Bước tiếp theo:</b> ${esc(a.next_step)}</p>
  ${a.suggested_level&&a.suggested_level!==d.level?`<p>Gợi ý chuyển mức quan hệ: <b>${esc((d.levels.find(l=>l.id===a.suggested_level)||{name:a.suggested_level}).name)}</b> <button data-l="${esc(a.suggested_level)}" onclick="setLevel(this.dataset.l)">Đồng ý</button></p>`:''}`:''}
 </div>`;
}
async function addMsg(sender){const t=paste.value.trim();if(!t)return;await post(`/api/matches/${encodeURIComponent(cur)}/messages`,{text:t,sender});loadList();loadDetail()}
async function mkDraft(){bd.disabled=true;bd.textContent='Đang soạn...';try{await post(`/api/matches/${encodeURIComponent(cur)}/draft`,{hint:hint.value})}catch(e){alertBox(e)}loadList();loadDetail()}
async function approve(id,v,txt){try{const r=await post(`/api/drafts/${id}/approve`,{variant:v,edited_text:txt??null});await navigator.clipboard?.writeText(r.final).catch(()=>{});loadList();await loadDetail();alertBox('Đã duyệt và copy vào clipboard. Dán sang app để gửi.')}catch(e){alertBox(e)}}
function edit(id,v,btn){const box=btn.parentElement;const orig=box.firstChild.textContent;box.innerHTML=`<textarea rows="3">${esc(orig)}</textarea><button class="primary">Duyệt bản đã sửa</button>`;box.querySelector('button').onclick=()=>approve(id,v,box.querySelector('textarea').value)}
let LV=[];
async function pickLevel(sel,prev){const lv=LV.find(l=>l.id===sel.value);if(lv&&lv.confirm&&!confirm(`Bạn xác nhận đích danh ${cur} là "${lv.name}"?`)){sel.value=prev;return}setLevel(sel.value)}
async function saveNotes(){await post(`/api/matches/${encodeURIComponent(cur)}/notes`,{notes:document.getElementById('notes').value});alertBox('Đã lưu ghi chú.')}
async function setLevel(l){try{await post(`/api/matches/${encodeURIComponent(cur)}/level`,{level:l})}catch(e){alertBox(e)}loadList();loadDetail()}
async function reject(id){await post(`/api/drafts/${id}/reject`);loadList();loadDetail()}
async function assess(){ba.disabled=true;ba.textContent='Đang đánh giá...';try{await post(`/api/matches/${encodeURIComponent(cur)}/assess`)}catch(e){alertBox(e)}loadList();loadDetail()}
loadList();loadSims();
</script></body></html>"""
