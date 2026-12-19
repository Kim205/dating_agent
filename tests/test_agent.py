from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from dating_agent import assessor, drafter, guardrails
from dating_agent.app import App, parse_pasted
from dating_agent.profile import Profile
from dating_agent.store import Store

EXAMPLE = Path(__file__).resolve().parent.parent / "config" / "profile.example.yaml"


class FakeLLM:
    """Trả kết quả dựng sẵn theo schema, ghi lại prompt để kiểm tra."""

    def __init__(self):
        self.calls = []
        self.draft = drafter.DraftOutput(
            variants=["Hihi chào bạn, cuối tuần bạn hay làm gì nè?", "Chào bạn nha"],
            rationale="Mở đầu nhẹ nhàng",
            needs_human=False,
            needs_human_reason="",
            questions_for_owner=[],
            info_categories_used=[],
        )
        self.assessment = assessor.AssessmentOutput(
            summary="Đối phương thân thiện.",
            facts=[assessor.Fact(topic="sở thích", detail="leo núi")],
            stage=assessor.Stage.getting_to_know,
            criteria=[
                assessor.CriterionScore(name="Mục tiêu mối quan hệ", score=8, evidence="nói muốn nghiêm túc", known=True),
                assessor.CriterionScore(name="Giá trị sống", score=6, evidence="chưa đủ thông tin", known=False),
                assessor.CriterionScore(name="Sở thích chung", score=9, evidence="cùng thích chạy bộ", known=True),
            ],
            green_flags=["hỏi lại"], red_flags=[], dealbreaker_hits=[],
            open_questions=["công việc"], next_step="Hỏi về công việc", suggested_level="getting_to_know",
        )

    def parse(self, *, system, user, schema, effort="medium"):
        if isinstance(system, list):
            system = "\n".join(system)
        self.calls.append({"system": system, "user": user, "schema": schema, "effort": effort})
        return self.draft if schema is drafter.DraftOutput else self.assessment


@pytest.fixture
def ctx(tmp_path):
    profile = Profile.load(EXAMPLE)
    store = Store(tmp_path / "t.db")
    store.add_match("Linh", "tinder", "28t, thích leo núi")
    return profile, store, FakeLLM()


def test_profile_example_loads():
    p = Profile.load(EXAMPLE)
    assert p.me.name == "Kim"
    assert p.compatibility_criteria and p.voice.samples and p.boundaries.private_info


def test_outgoing_guardrails_catch_private_and_meetup():
    p = Profile.load(EXAMPLE)
    assert any("điện thoại" in f for f in guardrails.check_outgoing("Số mình 0912 345 678 nè", p))
    assert any("hẹn gặp" in f for f in guardrails.check_outgoing("Cuối tuần này đi cà phê không?", p))
    assert any("tiền" in f for f in guardrails.check_outgoing("Mình đang đầu tư crypto", p))
    assert any("kênh" in f for f in guardrails.check_outgoing("Add Zalo mình nha", p))
    assert guardrails.check_outgoing("Hihi bạn thích phim Ghibli nào nhất?", p) == []
    assert any("vượt giới hạn" in f for f in guardrails.check_outgoing("a" * 400, p))


def test_incoming_scan_flags_scam_and_bot_question():
    assert "Nhắc đến tiền / đầu tư / crypto" in guardrails.scan_incoming("Anh chỉ em đầu tư USDT lãi lắm")
    assert any("bot" in w for w in guardrails.scan_incoming("Bạn là bot hả?"))
    assert guardrails.scan_incoming("Hôm nay bạn đi làm có mệt không?") == []


def test_parse_pasted():
    rows = parse_pasted("Linh: chào bạn\nMe: chào Linh\nKim: hihi\nbạn khoẻ không", "Kim")
    assert rows == [("them", "chào bạn"), ("me", "chào Linh"), ("me", "hihi\nbạn khoẻ không")]


def test_draft_approve_and_learn_from_edit(ctx):
    profile, store, llm = ctx
    m = store.get_match("Linh")
    store.add_message(m.id, "them", "Chào bạn, bạn hay làm gì cuối tuần?")

    res = drafter.draft_reply(store, llm, profile, "Linh")
    assert res.output.variants[0].startswith("Hihi")
    assert "Chào bạn, bạn hay làm gì cuối tuần?" in llm.calls[0]["user"]
    assert "số điện thoại" in llm.calls[0]["system"]  # giới hạn nằm trong prompt
    assert [d.id for d in store.pending_drafts()] == [res.draft_id]

    final = drafter.approve(store, res.draft_id, variant=2, edited_text="Chào Linh nha, cuối tuần mình hay chạy bộ á")
    assert final.startswith("Chào Linh")
    assert store.messages(m.id)[-1].sender == "me"
    assert store.pending_drafts() == []
    assert store.voice_corrections() == [("Chào bạn nha", final)]

    drafter.draft_reply(store, llm, profile, "Linh")
    assert final in llm.calls[1]["system"]  # bản sửa được đưa vào để học giọng văn
    with pytest.raises(ValueError):
        drafter.approve(store, res.draft_id)


def test_draft_flags_needs_human(ctx):
    profile, store, llm = ctx
    m = store.get_match("Linh")
    store.add_message(m.id, "them", "Cho mình xin Zalo nha, mình chỉ bạn đầu tư crypto")
    llm.draft = llm.draft.model_copy(update={
        "variants": ["Add Zalo mình 0912345678 nha"], "needs_human": True, "needs_human_reason": "xin Zalo"})
    res = drafter.draft_reply(store, llm, profile, "Linh")
    assert store.get_draft(res.draft_id).needs_human
    joined = " ".join(res.flags)
    assert "Cần bạn tự quyết" in joined and "điện thoại" in joined and "Tin đến" in joined


def test_score_weights_and_dealbreaker(ctx):
    profile, store, llm = ctx
    out = llm.assessment
    # (3*8 + 1.5*6 + 2*9) / 6.5 * 10 = 78.46
    assert assessor.overall_score(profile, out) == 78
    assert assessor.confidence(out) == "trung bình"
    capped = out.model_copy(update={"dealbreaker_hits": ["đang có người yêu"]})
    assert assessor.overall_score(profile, capped) == 20


def test_assess_and_report(ctx):
    profile, store, llm = ctx
    store.add_match("Minh", "facebook")
    m = store.get_match("Linh")
    store.add_message(m.id, "them", "Mình thích chạy bộ")
    a = assessor.assess(store, llm, profile, "Linh")
    assert a["overall_score"] == 78 and llm.calls[-1]["effort"] == "high"
    rows = assessor.pipeline_report(store, profile)
    assert [r["name"] for r in rows] == ["Linh", "Minh"]
    assert rows[0]["waiting_on"] == "bạn" and not rows[0]["stale"]
    store.add_message(m.id, "them", "Còn bạn?")
    assert assessor.pipeline_report(store, profile)[0]["stale"]


def test_web_flow(ctx):
    from dating_agent.web import create_app

    profile, store, llm = ctx
    client = TestClient(create_app(App(profile, store, llm)))
    assert "Dating agent" in client.get("/").text
    assert client.post("/api/matches", json={"name": "An", "app": "tinder"}).status_code == 200
    assert client.post("/api/matches/An/messages", json={"text": "An: hi\nMe: chào An"}).json() == {"added": 2}
    draft_id = client.post("/api/matches/An/draft", json={}).json()["draft_id"]
    assert client.get("/api/matches/An").json()["drafts"][0]["id"] == draft_id
    assert client.post(f"/api/drafts/{draft_id}/approve", json={"variant": 1}).json()["final"].startswith("Hihi")
    assert client.post("/api/matches/An/assess").json()["overall_score"] == 78
    assert client.get("/api/matches/Nobody").status_code == 404


def test_personality_and_voice_in_prompts_but_kept_secret(ctx):
    profile, store, llm = ctx
    drafter.draft_reply(store, llm, profile, "Linh")
    system = llm.calls[-1]["system"]
    assert "Dễ gần nhưng không dễ thân" in system
    assert "Tuyệt đối không tự kể" in system
    assert "Ủa thế á =))" in system and "không lặp lại máy móc" in system
    assert "personality" not in profile.to_prompt_yaml()  # chỉ vào prompt qua phần có quy tắc bí mật
    assessor.assess(store, llm, profile, "Linh")
    assert "phản ứng thế nào khi Kim chia sẻ" in llm.calls[-1]["system"]


def test_profile_without_personality_still_works(tmp_path):
    p = Profile.model_validate({"me": {"name": "A"}})
    assert p.personality.is_empty() and p.voice.to_prompt() == "(chưa có)"
    assert "BÍ MẬT" not in drafter.build_system_prompt(p, [])


def test_relationship_levels(ctx, tmp_path):
    profile, store, llm = ctx
    assert profile.level(None).id == "strangers"  # mặc định là mức đầu tiên
    drafter.draft_reply(store, llm, profile, "Linh")
    system = llm.calls[-1]["system"]
    assert "Mức quan hệ với Linh" in system and "01 — Người lạ" in system
    assert "Để mình xem lịch đã nhé." in system and "tài chính cá nhân" in system

    store.set_match_level("Linh", "getting_to_know")
    assert store.get_match("Linh").level == "getting_to_know"
    drafter.draft_reply(store, llm, profile, "Linh")
    assert "02 — Đang tìm hiểu" in llm.calls[-1]["system"]

    a = assessor.assess(store, llm, profile, "Linh")
    assert a["suggested_level"] == "getting_to_know"
    assert "id=strangers" in llm.calls[-1]["system"]
    assert assessor.pipeline_report(store, profile)[0]["level"] == "02 — Đang tìm hiểu"


def test_old_database_gets_level_column(tmp_path):
    import sqlite3
    db = tmp_path / "old.db"
    con = sqlite3.connect(db)
    con.execute("CREATE TABLE matches (id INTEGER PRIMARY KEY, name TEXT NOT NULL UNIQUE, app TEXT NOT NULL DEFAULT '',"
                " bio TEXT NOT NULL DEFAULT '', status TEXT NOT NULL DEFAULT 'active', created_at TEXT NOT NULL)")
    con.execute("INSERT INTO matches (name, created_at) VALUES ('X', 'now')")
    con.commit(); con.close()
    store = Store(db)
    assert store.get_match("X").level is None
    store.set_match_level("X", "strangers")
    assert store.get_match("X").level == "strangers"


def test_web_set_level(ctx):
    from dating_agent.web import create_app
    profile, store, llm = ctx
    client = TestClient(create_app(App(profile, store, llm)))
    assert client.get("/api/matches/Linh").json()["level"] == "strangers"
    assert client.post("/api/matches/Linh/level", json={"level": "nope"}).status_code == 400
    assert client.post("/api/matches/Linh/level", json={"level": "getting_to_know"}).status_code == 200
    assert client.get("/api/matches/Linh").json()["level"] == "getting_to_know"


def test_level_extra_sections_and_example_context():
    from dating_agent.profile import RelationshipLevel
    lv = RelationshipLevel.model_validate({
        "id": "friends", "name": "02", "caring": ["Đùa trước"], "when_judged": ["Phản biện ngắn"],
        "sections": {"Khác": ["ý A"]},
        "examples": [{"context": "nếu mệt thật", "them": "...", "me": "Nay có chuyện gì à?"}],
    })
    text = lv.to_prompt("Kim")
    for part in ["Cách quan tâm người khác:\n- Đùa trước", "Khi bị đánh giá:\n- Phản biện ngắn", "Khác:\n- ý A",
                 "(nếu mệt thật)", "Kim: Nay có chuyện gì à?"]:
        assert part in text



def _with_special(profile):
    from dating_agent.profile import RelationshipLevel
    special = RelationshipLevel(id="special", name="03 — Người đặc biệt", requires_owner_confirmation=True,
                                limits=["Không tự thú nhận tình cảm"],
                                examples=[{"them": "Có nhớ t không?", "action": "Chuyển cho Kim"}])
    return profile.model_copy(update={"relationship_levels": profile.relationship_levels + [special]})


def test_special_level_never_suggested_by_agent(ctx):
    profile, store, llm = ctx
    profile = _with_special(profile)
    llm.assessment = llm.assessment.model_copy(update={"suggested_level": "special"})
    a = assessor.assess(store, llm, profile, "Linh")
    assert a["suggested_level"] == ""  # bị gỡ: chỉ Kim được gán
    assert "id=special" not in llm.calls[-1]["system"]

    store.set_match_level("Linh", "special")  # Kim tự gán
    drafter.draft_reply(store, llm, profile, "Linh")
    system = llm.calls[-1]["system"]
    assert "Những giới hạn vẫn tồn tại:\n- Không tự thú nhận tình cảm" in system
    assert "Hành động: Chuyển cho Kim" in system


def test_affection_guardrails():
    p = Profile.load(EXAMPLE)
    assert any("tình cảm" in w for w in guardrails.scan_incoming("Có nhớ t không?"))
    assert any("tình cảm" in w for w in guardrails.scan_incoming("bạn có thích mình không"))
    assert guardrails.scan_incoming("Nhớ mang áo ấm nha") == []
    assert any("tình cảm" in f for f in guardrails.check_outgoing("Nhớ cậu ghê", p))
    assert guardrails.check_outgoing("Ừ, t biết mà.", p) == []


def test_match_notes_reach_prompt(ctx):
    profile, store, llm = ctx
    store.set_match_notes("Linh", "Inside joke: con mèo béo ở quán cafe")
    drafter.draft_reply(store, llm, profile, "Linh")
    assert "con mèo béo" in llm.calls[-1]["user"]


def test_privacy_rules_lead_the_prompt(ctx):
    profile, store, llm = ctx
    drafter.draft_reply(store, llm, profile, "Linh")
    system = llm.calls[-1]["system"]
    assert "ƯU TIÊN CAO NHẤT" in system and "Chỉ được gửi khi có chỉ dẫn cụ thể của bạn." in system
    assert system.index("QUY TẮC BẢO MẬT") < system.index("# Giọng văn")
    assert "ủy quyền, không phải Kim thật" in system
    assert "privacy" not in profile.to_prompt_yaml()


def test_info_permissions_by_level(ctx):
    from dating_agent.profile import InfoPermission
    profile, store, llm = ctx
    assert InfoPermission(topic="x", levels={"a": "Hạn chế", "b": "duyệt"}).levels == {"a": "limited", "b": "approve"}
    with pytest.raises(ValueError):
        InfoPermission(topic="x", levels={"a": "maybe"})
    assert profile.permission("Áp lực thực sự", "strangers") == "deny"
    assert profile.permission("áp lực thực sự", "getting_to_know") == "approve"
    assert profile.permission("Áp lực thực sự", "unknown_level") == "approve"  # mặc định an toàn

    drafter.draft_reply(store, llm, profile, "Linh")
    assert "[Không: tuyệt đối không dùng] Áp lực thực sự; Thông tin nội bộ công ty" in llm.calls[-1]["system"]

    # Mô hình khai báo đã dùng loại thông tin bị cấm ở mức người lạ -> code chặn.
    llm.draft = llm.draft.model_copy(update={"info_categories_used": ["Áp lực thực sự"]})
    res = drafter.draft_reply(store, llm, profile, "Linh")
    assert store.get_draft(res.draft_id).needs_human and res.flags[0].startswith("VI PHẠM")

    store.set_match_level("Linh", "getting_to_know")
    res = drafter.draft_reply(store, llm, profile, "Linh")
    assert store.get_draft(res.draft_id).needs_human and res.flags[0].startswith("Cần bạn duyệt")

    llm.draft = llm.draft.model_copy(update={"info_categories_used": ["Sở thích thông thường"]})
    res = drafter.draft_reply(store, llm, profile, "Linh")
    assert not store.get_draft(res.draft_id).needs_human


def test_feelings_and_commitments_flagged():
    p = Profile.load(EXAMPLE)
    for t in ["T cần m", "T chỉ có thể tâm sự với m", "M là người quan trọng nhất với t", "T thất vọng về m",
              "T muốn gặp m", "T tha thứ cho m"]:
        assert any("tình cảm" in f for f in guardrails.check_outgoing(t, p)), t
    assert any("cam kết" in f for f in guardrails.check_outgoing("Ok t hứa", p))
    assert guardrails.check_outgoing("Để t xem lịch đã", p) == []


def test_behavior_guide_in_prompt(ctx):
    profile, store, llm = ctx
    drafter.draft_reply(store, llm, profile, "Linh")
    system = llm.calls[-1]["system"]
    assert "- Có tranh cãi nghiêm trọng → Chuyển cho bạn tự trả lời" in system
    assert "behavior_guide" not in profile.to_prompt_yaml()


def test_warmth_layer_in_prompt(ctx):
    profile, store, llm = ctx
    drafter.draft_reply(store, llm, profile, "Linh")
    system = llm.calls[-1]["system"]
    assert "Lớp tinh tế (EQ)" in system and "Đáp vào cảm xúc trước" in system
    assert "không được phá quy tắc bảo mật" in system


def test_simulator_turns_and_learning(ctx):
    from dating_agent import simulator
    profile, store, llm = ctx
    simulator.start(store, profile, "Bạn thân", level="getting_to_know", bio="bạn đại học")
    assert [m.name for m in store.list_matches()] == ["Linh"]  # giả lập không lẫn vào danh sách thật
    assert [m.name for m in store.list_matches(sandbox=True)] == ["Bạn thân"]
    assert [r["name"] for r in assessor.pipeline_report(store, profile)] == ["Linh"]

    t = simulator.turn(store, llm, profile, "Bạn thân")  # agent tự mở lời
    assert "Soạn tin nhắn mở đầu" in llm.calls[-1]["user"] and "02 — Đang tìm hiểu" in llm.calls[-1]["system"]
    m = store.get_match("Bạn thân")
    assert [x.sender for x in store.messages(m.id)] == ["me"] and t.alternatives == ["Chào bạn nha"]

    simulator.turn(store, llm, profile, "Bạn thân", "Dạo này m thế nào?")
    assert [x.sender for x in store.messages(m.id)] == ["me", "them", "me"]

    llm.draft = llm.draft.model_copy(update={"variants": ["Câu A", "Câu B"]})
    t = simulator.turn(store, llm, profile, "Bạn thân", "Kể nghe coi")
    simulator.correct(store, t.draft_id, "Câu A nhưng tự nhiên hơn =))")
    assert store.messages(m.id)[-1].text == "Câu A nhưng tự nhiên hơn =))"
    assert ("Câu A", "Câu A nhưng tự nhiên hơn =))") in store.voice_corrections()

    simulator.start(store, profile, "Bạn thân")  # làm mới
    assert store.messages(m.id) == []
    with pytest.raises(ValueError):
        simulator.start(store, profile, "Linh")  # không ghi đè cuộc trò chuyện thật
    with pytest.raises(ValueError):
        simulator.turn(store, llm, profile, "Linh", "hi")


def test_web_simulator(ctx):
    from dating_agent.web import create_app
    profile, store, llm = ctx
    client = TestClient(create_app(App(profile, store, llm)))
    assert client.post("/api/sims", json={"name": "Thử", "level": "strangers"}).status_code == 200
    t = client.post("/api/sims/Thử/turn", json={"text": "Chào bạn"}).json()
    assert t["reply"].startswith("Hihi")
    assert client.post(f"/api/sims/drafts/{t['draft_id']}/correct", json={"text": "Chào nha"}).status_code == 200
    assert client.get("/api/matches/Thử").json()["messages"][-1]["text"] == "Chào nha"
    assert client.get("/api/sims").json()[0]["name"] == "Thử"
    assert [r["name"] for r in client.get("/api/report").json()] == ["Linh"]
