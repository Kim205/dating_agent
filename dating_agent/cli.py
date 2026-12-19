"""Giao diện dòng lệnh.

Ví dụ:
  dating-agent init
  dating-agent add Linh --app tinder --bio "28t, thích leo núi"
  dating-agent msg Linh "Chào bạn, bạn thích leo núi ở đâu?"
  dating-agent paste Linh < hoithoai.txt
  dating-agent draft Linh
  dating-agent approve 3 --variant 2
  dating-agent assess Linh
  dating-agent report
  dating-agent serve
"""

from __future__ import annotations

import argparse
import shutil
import sys
from pathlib import Path

from . import assessor, drafter, simulator
from .app import DATA_DIR, load_app, parse_pasted

EXAMPLE = Path(__file__).resolve().parent.parent / "config" / "profile.example.yaml"


def _print_draft(res: drafter.DraftResult) -> None:
    print(f"\n=== Bản nháp #{res.draft_id} ===")
    for i, v in enumerate(res.output.variants, 1):
        print(f"\n[{i}] {v}")
    print(f"\nLý do: {res.output.rationale}")
    if res.flags:
        print("\n⚠ Cần chú ý:")
        for f in res.flags:
            print(f"  - {f}")
    print(f"\nDuyệt: dating-agent approve {res.draft_id} --variant N   (hoặc --edit \"nội dung đã sửa\")")


def _print_assessment(name: str, a: dict) -> None:
    print(f"\n=== {name}: {a['overall_score']}/100 (độ tin cậy {a['confidence']}) ===")
    print(f"Giai đoạn: {assessor.STAGE_VI.get(a['stage'], a['stage'])}")
    print(f"\n{a['summary']}")
    if a["facts"]:
        print("\nĐiều đã biết:")
        for f in a["facts"]:
            print(f"  - {f['topic']}: {f['detail']}")
    print("\nTheo tiêu chí:")
    for c in a["criteria"]:
        mark = "" if c["known"] else " (chưa đủ thông tin)"
        print(f"  - {c['name']}: {c['score']}/10{mark}. {c['evidence']}")
    for title, key in [("Điểm cộng", "green_flags"), ("Điểm đáng lo", "red_flags"),
                       ("Chạm dealbreaker", "dealbreaker_hits"), ("Nên tìm hiểu thêm", "open_questions")]:
        if a[key]:
            print(f"\n{title}:")
            for x in a[key]:
                print(f"  - {x}")
    print(f"\nBước tiếp theo: {a['next_step']}")
    if a.get("suggested_level"):
        print(f"Mức quan hệ gợi ý: {a['suggested_level']}  (đổi bằng: dating-agent level {name} <id>)")


SIM_HELP = """Gõ tin nhắn của nhân vật rồi Enter.
  Enter trống   : để agent tự mở lời / nhắn tiếp
  /sua <nội dung>: sửa câu trả lời vừa rồi (agent học từ bản sửa)
  /goiy <ý>     : agent nhắn tiếp theo gợi ý của bạn
  /thoat        : kết thúc"""


def _simulate(app, a) -> None:
    simulator.start(app.store, app.profile, a.name, a.level, a.bio)
    lv = app.profile.level(app.store.get_match(a.name).level)
    print(f"Giả lập với {a.name}{' · ' + lv.name if lv else ''}.\n{SIM_HELP}\n")
    last = None
    while True:
        try:
            line = input(f"{a.name}: ").strip()
        except (EOFError, KeyboardInterrupt):
            print(); break
        if line == "/thoat":
            break
        if line.startswith("/sua "):
            if last is None:
                print("  (chưa có câu nào để sửa)"); continue
            simulator.correct(app.store, last, line[5:]); print("  ✓ Đã sửa, agent sẽ học từ đây."); continue
        hint = line[6:] if line.startswith("/goiy ") else ""
        text = None if (hint or not line) else line
        t = simulator.turn(app.store, app.llm, app.profile, a.name, text, hint)
        last = t.draft_id
        for part in t.reply.splitlines():
            print(f"{app.profile.me.name} (agent): {part}")
        if t.would_pause:
            print("  ⏸ Ngoài đời, agent sẽ dừng ở đây để bạn tự quyết.")
        for f in t.flags:
            print(f"  ⚠ {f}")
        for alt in t.alternatives:
            print(f"  · Phương án khác: {alt}")


def main(argv: list[str] | None = None) -> None:
    p = argparse.ArgumentParser(prog="dating-agent", description="Trợ lý hẹn hò: nháp, duyệt, đánh giá")
    sub = p.add_subparsers(dest="cmd", required=True)

    sub.add_parser("init", help="Tạo data/profile.yaml từ file mẫu")
    s = sub.add_parser("add", help="Thêm đối tượng mới")
    s.add_argument("name"); s.add_argument("--app", default=""); s.add_argument("--bio", default="")
    sub.add_parser("list", help="Danh sách đối tượng")
    s = sub.add_parser("close", help="Ngừng theo dõi một đối tượng")
    s.add_argument("name")
    sub.add_parser("levels", help="Các mức quan hệ trong hồ sơ")
    s = sub.add_parser("level", help="Đặt mức quan hệ cho một đối tượng")
    s.add_argument("name"); s.add_argument("level_id")
    s = sub.add_parser("note", help="Ghi chú bạn xác nhận cho một người: ký ức chung, inside joke, điều được phép chia sẻ")
    s.add_argument("name"); s.add_argument("text", help="Toàn bộ ghi chú (ghi đè ghi chú cũ)")
    s = sub.add_parser("msg", help="Ghi lại một tin nhắn của đối phương (hoặc của bạn với --me)")
    s.add_argument("name"); s.add_argument("text"); s.add_argument("--me", action="store_true")
    s = sub.add_parser("paste", help="Dán cả đoạn hội thoại từ stdin (dòng 'Tên: nội dung')")
    s.add_argument("name")
    s = sub.add_parser("show", help="Xem hội thoại")
    s.add_argument("name")
    s = sub.add_parser("draft", help="Soạn nháp trả lời")
    s.add_argument("name"); s.add_argument("--hint", default="", help="Chỉ dẫn thêm, vd 'hỏi về công việc'")
    sub.add_parser("pending", help="Các bản nháp đang chờ duyệt")
    s = sub.add_parser("approve", help="Duyệt bản nháp")
    s.add_argument("draft_id", type=int); s.add_argument("--variant", type=int, default=1)
    s.add_argument("--edit", default=None, help="Nội dung đã sửa (agent sẽ học từ chỗ bạn sửa)")
    s = sub.add_parser("reject", help="Bỏ bản nháp")
    s.add_argument("draft_id", type=int)
    s = sub.add_parser("assess", help="Tóm tắt và đánh giá tương hợp")
    s.add_argument("name")
    sub.add_parser("report", help="Bảng tổng hợp tất cả đối tượng")
    s = sub.add_parser("simulate", help="Giả lập: bạn đóng vai người kia, agent trả lời như bạn")
    s.add_argument("name", help="Tên nhân vật bạn đóng vai")
    s.add_argument("--level", default=None, help="Mức quan hệ, vd strangers / friends / special")
    s.add_argument("--bio", default="", help="Mô tả nhân vật")
    s = sub.add_parser("serve", help="Mở giao diện web duyệt nháp")
    s.add_argument("--port", type=int, default=8000)

    a = p.parse_args(argv)

    if a.cmd == "init":
        target = DATA_DIR / "profile.yaml"
        if target.exists():
            print(f"{target} đã tồn tại, không ghi đè."); return
        DATA_DIR.mkdir(parents=True, exist_ok=True)
        shutil.copy(EXAMPLE, target)
        print(f"Đã tạo {target}. Hãy sửa lại theo thông tin, giọng văn và giới hạn của bạn."); return

    if a.cmd == "serve":
        import uvicorn
        from .web import create_app
        uvicorn.run(create_app(), host="127.0.0.1", port=a.port); return

    app = load_app()
    store, profile = app.store, app.profile

    if a.cmd == "add":
        store.add_match(a.name, a.app, a.bio); print(f"Đã thêm {a.name}.")
    elif a.cmd == "list":
        for m in store.list_matches():
            lv = profile.level(m.level)
            print(f"- {m.name} ({m.app or '?'}): {len(store.messages(m.id))} tin{' · ' + lv.name if lv else ''}")
    elif a.cmd == "levels":
        for lv in profile.relationship_levels:
            print(f"- {lv.id}: {lv.name}. {lv.goal}")
    elif a.cmd == "level":
        ids = [lv.id for lv in profile.relationship_levels]
        if a.level_id not in ids:
            raise SystemExit(f"Không có mức '{a.level_id}'. Các mức: {', '.join(ids) or '(chưa khai báo)'}")
        store.set_match_level(a.name, a.level_id); print(f"Đã đặt {a.name} ở mức {a.level_id}.")
        if profile.level(a.level_id).requires_owner_confirmation:
            print("Mức này cần bạn xác nhận đích danh: bạn vừa xác nhận cho người này.")
    elif a.cmd == "note":
        store.set_match_notes(a.name, a.text); print(f"Đã lưu ghi chú cho {a.name}.")
    elif a.cmd == "close":
        store.set_match_status(a.name, "closed"); print(f"Đã ngừng theo dõi {a.name}.")
    elif a.cmd == "msg":
        m = store.get_match(a.name)
        store.add_message(m.id, "me" if a.me else "them", a.text); print("Đã ghi.")
    elif a.cmd == "paste":
        m = store.get_match(a.name)
        rows = parse_pasted(sys.stdin.read(), profile.me.name)
        for sender, text in rows:
            store.add_message(m.id, sender, text)
        print(f"Đã ghi {len(rows)} tin nhắn.")
    elif a.cmd == "show":
        m = store.get_match(a.name)
        for msg in store.messages(m.id):
            print(f"{'Bạn' if msg.sender == 'me' else m.name}: {msg.text}")
    elif a.cmd == "draft":
        _print_draft(drafter.draft_reply(store, app.llm, profile, a.name, a.hint))
    elif a.cmd == "pending":
        for d in store.pending_drafts():
            print(f"#{d.id} {'⚠ ' if d.needs_human else ''}{d.variants[0]}")
    elif a.cmd == "approve":
        final = drafter.approve(store, a.draft_id, a.variant, a.edit)
        print(f"Đã duyệt. Copy tin này sang app:\n\n{final}")
    elif a.cmd == "reject":
        drafter.reject(store, a.draft_id); print("Đã bỏ.")
    elif a.cmd == "assess":
        _print_assessment(a.name, assessor.assess(store, app.llm, profile, a.name))
    elif a.cmd == "simulate":
        _simulate(app, a)
    elif a.cmd == "report":
        rows = assessor.pipeline_report(store, profile)
        if not rows:
            print("Chưa có đối tượng nào."); return
        for r in rows:
            score = f"{r['score']}/100" if r["score"] is not None else "--"
            stale = " (cần đánh giá lại)" if r["stale"] else ""
            lvl = f" · {r['level']}" if r["level"] else ""
            print(f"\n{r['name']} [{r['app'] or '?'}] {score} · {r['stage']}{lvl}{stale}")
            print(f"  {r['messages']} tin · đang chờ: {r['waiting_on'] or '-'} · nháp chờ duyệt: {r['pending_drafts']}")
            if r["red_flags"]:
                print(f"  ⚠ {'; '.join(r['red_flags'])}")
            if r["next_step"]:
                print(f"  → {r['next_step']}")


if __name__ == "__main__":
    main()
