"""DevicePulse backend — AI Health Coach endpoint tests (isolated).

Current contract: GET /coach/daily is free (falls back to a hardcoded card
when no LLM key is configured); POST /coach/chat and GET/DELETE
/coach/history are Pro-gated. Chat is rate-limited per user (429 after 10
messages/minute) and caps messages at 1000 chars.
"""

import pytest

COACH_PROTECTED = [
    ("GET", "/api/coach/daily", None),
    ("GET", "/api/coach/history", None),
    ("DELETE", "/api/coach/history", None),
    ("POST", "/api/coach/chat", {"message": "hi"}),
]


class TestCoachRequiresAuth:
    @pytest.mark.parametrize("method,path,body", COACH_PROTECTED)
    def test_no_token_returns_401(self, iso, method, path, body):
        r = iso.client.request(method, path, json=body)
        assert r.status_code == 401, f"{method} {path}: {r.status_code}"


class TestCoachDaily:
    def test_returns_card_and_caches_per_day(self, iso):
        user = iso.seed_user()
        r1 = iso.client.get("/api/coach/daily", headers=user["headers"])
        assert r1.status_code == 200, r1.text
        card1 = r1.json()
        for key in ("date", "greeting", "tip_title", "tip_body", "focus",
                    "action_label", "action_route"):
            assert key in card1
        r2 = iso.client.get("/api/coach/daily", headers=user["headers"])
        assert r2.status_code == 200
        assert r2.json() == card1

    def test_fallback_card_without_llm_key(self, iso):
        user = iso.seed_user()
        card = iso.client.get("/api/coach/daily",
                              headers=user["headers"]).json()
        assert card["focus"] == "general"
        assert card["action_route"] == "/smart-scan"

    def test_falls_back_gracefully_on_llm_error(self, iso):
        user = iso.seed_user()
        iso.set_llm_key()
        iso.install_fake_llm(fail=True)
        r = iso.client.get("/api/coach/daily", headers=user["headers"])
        assert r.status_code == 200, r.text
        assert r.json()["action_route"] == "/smart-scan"  # hardcoded fallback


class TestCoachChat:
    def test_chat_and_history_are_pro_gated(self, iso):
        user = iso.seed_user()
        iso.set_rc_free()
        h = user["headers"]
        assert iso.client.post("/api/coach/chat", headers=h,
                               json={"message": "hi"}).status_code == 403
        assert iso.client.get("/api/coach/history", headers=h).status_code == 403

    def test_chat_without_llm_key_is_503_for_pro(self, iso):
        user = iso.seed_user()
        iso.set_rc_pro()
        r = iso.client.post("/api/coach/chat", headers=user["headers"],
                            json={"message": "Why is my phone slow?"})
        assert r.status_code == 503, r.text

    def test_happy_path_persists_messages(self, iso):
        user = iso.seed_user()
        iso.set_rc_pro()
        iso.set_llm_key()
        iso.install_fake_llm(reply="Run a Smart Scan first, then check the big files.")
        h = user["headers"]
        r = iso.client.post("/api/coach/chat", headers=h,
                            json={"message": "Why is my phone slow?",
                                  "health_score": 80})
        assert r.status_code == 200, r.text
        reply = r.json()
        assert reply["role"] == "assistant"
        assert "Smart Scan" in reply["content"]

        hist = iso.client.get("/api/coach/history", headers=h).json()
        roles = [m["role"] for m in hist]
        assert roles[-2:] == ["user", "assistant"], hist

    def test_empty_message_rejected(self, iso):
        user = iso.seed_user()
        iso.set_rc_pro()
        r = iso.client.post("/api/coach/chat", headers=user["headers"],
                            json={"message": "   "})
        assert r.status_code == 422

    def test_message_is_capped_at_1000_chars(self, iso):
        user = iso.seed_user()
        iso.set_rc_pro()
        iso.set_llm_key()
        iso.install_fake_llm()
        r = iso.client.post("/api/coach/chat", headers=user["headers"],
                            json={"message": "x" * 5000})
        assert r.status_code == 200, r.text
        stored = iso.find_one("coach_messages",
                              {"user_id": user["user_id"], "role": "user"})
        assert len(stored["content"]) <= 1000

    def test_rate_limited_after_ten_per_minute(self, iso):
        user = iso.seed_user()
        iso.set_rc_pro()
        iso.set_llm_key()
        iso.install_fake_llm()
        last = None
        for _ in range(11):
            last = iso.client.post("/api/coach/chat", headers=user["headers"],
                                   json={"message": "ping"})
        assert last.status_code == 429, \
            "11th chat message within a minute should be rate-limited"

    def test_chat_returns_friendly_message_on_llm_error(self, iso):
        user = iso.seed_user()
        iso.set_rc_pro()
        iso.set_llm_key()
        iso.install_fake_llm(fail=True)
        r = iso.client.post("/api/coach/chat", headers=user["headers"],
                            json={"message": "hi"})
        assert r.status_code == 200, r.text
        assert "trouble" in r.json()["content"].lower()


class TestCoachHistoryScoping:
    def _pro_pair(self, iso):
        a = iso.seed_user(prefix="CA_")
        b = iso.seed_user(prefix="CB_")
        iso.set_rc_pro()
        iso.set_llm_key()
        iso.install_fake_llm()
        return a, b

    def test_users_cannot_see_each_others_history(self, iso):
        a, b = self._pro_pair(iso)
        iso.client.post("/api/coach/chat", headers=a["headers"],
                        json={"message": "user A secret question"})
        hist_b = iso.client.get("/api/coach/history", headers=b["headers"]).json()
        assert all("secret" not in m["content"] for m in hist_b)

    def test_clear_only_clears_own_history(self, iso):
        a, b = self._pro_pair(iso)
        iso.client.post("/api/coach/chat", headers=a["headers"],
                        json={"message": "hello from A"})
        iso.client.post("/api/coach/chat", headers=b["headers"],
                        json={"message": "hello from B"})
        iso.client.delete("/api/coach/history", headers=a["headers"])

        hist_a = iso.client.get("/api/coach/history", headers=a["headers"]).json()
        hist_b = iso.client.get("/api/coach/history", headers=b["headers"]).json()
        assert hist_a == []
        assert len(hist_b) == 2  # user + assistant message still intact
