"""DevicePulse backend — Family Dashboard tests (isolated).

Family groups link real accounts via invite code. Group read/create/join
are Pro-gated. POST /family/remote-clean/{id} is retired (410): remote
deletion was never a real device action, and the Pro promise is shared
readings only — "No remote deletion."
"""

import uuid
from datetime import datetime, timedelta, timezone


def _pro_user(iso, prefix):
    user = iso.seed_user(prefix=prefix)
    iso.set_rc_pro()
    return user


def _insert_cleanup(iso, user_id, hours_ago, reclaimed_mb=100.0):
    completed_at = (datetime.now(timezone.utc) - timedelta(hours=hours_ago)).isoformat()
    iso.insert("cleanups", {
        "id": str(uuid.uuid4()), "device_id": user_id,
        "categories": ["Junk files"], "reclaimed_mb": reclaimed_mb,
        "completed_at": completed_at})


def test_family_requires_auth(iso):
    assert iso.client.get("/api/family/group").status_code == 401
    assert iso.client.post("/api/family/create").status_code == 401
    assert iso.client.post("/api/family/join",
                           json={"invite_code": "X"}).status_code == 401
    assert iso.client.post("/api/family/leave").status_code == 401
    assert iso.client.post("/api/family/remote-clean/someone").status_code == 401


def test_family_is_pro_gated(iso):
    user = iso.seed_user()
    iso.set_rc_free()
    h = user["headers"]
    assert iso.client.get("/api/family/group", headers=h).status_code == 403
    assert iso.client.post("/api/family/create", headers=h).status_code == 403
    assert iso.client.post("/api/family/join", headers=h,
                           json={"invite_code": "FAM-X"}).status_code == 403


def test_no_group_until_explicitly_created(iso):
    user = _pro_user(iso, "FD_")
    r = iso.client.get("/api/family/group", headers=user["headers"])
    assert r.status_code == 200
    assert r.json() is None


def test_create_group_with_unique_code(iso):
    user = _pro_user(iso, "FD_")
    h = user["headers"]
    r = iso.client.post("/api/family/create", headers=h)
    body = r.json()
    assert body["is_owner"] is True
    assert body["invite_code"].startswith("FAM-")
    assert len(body["members"]) == 1
    r2 = iso.client.get("/api/family/group", headers=h)
    assert r2.json()["id"] == body["id"]
    assert r2.json()["invite_code"] == body["invite_code"]


def test_cannot_create_twice(iso):
    user = _pro_user(iso, "FD_")
    h = user["headers"]
    iso.client.post("/api/family/create", headers=h)
    assert iso.client.post("/api/family/create", headers=h).status_code == 400


def test_join_caps_at_max_members(iso):
    owner = _pro_user(iso, "CAP_OWN_")
    joiners = [_pro_user(iso, f"CAP_{i}_") for i in range(4)]
    overflow = _pro_user(iso, "CAP_OVER_")
    code = iso.client.post("/api/family/create",
                           headers=owner["headers"]).json()["invite_code"]
    for j in joiners:
        r = iso.client.post("/api/family/join", headers=j["headers"],
                            json={"invite_code": code})
        assert r.status_code == 200, r.text
    # owner + 4 joiners = 5 = FAMILY_MAX_MEMBERS -> the 6th is rejected
    r = iso.client.post("/api/family/join", headers=overflow["headers"],
                        json={"invite_code": code})
    assert r.status_code == 400


def test_cannot_join_while_already_in_a_group(iso):
    user = _pro_user(iso, "FD_")
    other = _pro_user(iso, "FD_OTHER_")
    iso.client.post("/api/family/create", headers=user["headers"])
    other_code = iso.client.post("/api/family/create",
                                 headers=other["headers"]).json()["invite_code"]
    r = iso.client.post("/api/family/join", headers=user["headers"],
                        json={"invite_code": other_code})
    assert r.status_code == 400


def test_join_unknown_code_is_404(iso):
    user = _pro_user(iso, "FD_")
    r = iso.client.post("/api/family/join", headers=user["headers"],
                        json={"invite_code": "FAM-ZZZZZZ"})
    assert r.status_code == 404


def test_members_reflect_their_own_real_data(iso):
    owner = _pro_user(iso, "SNAP_OWN_")
    member = _pro_user(iso, "SNAP_MEM_")
    code = iso.client.post("/api/family/create",
                           headers=owner["headers"]).json()["invite_code"]
    iso.client.post("/api/family/join", headers=member["headers"],
                    json={"invite_code": code})
    for _ in range(5):
        _insert_cleanup(iso, member["user_id"], hours_ago=1, reclaimed_mb=50.0)
    group = iso.client.get("/api/family/group",
                           headers=owner["headers"]).json()
    by_id = {m["user_id"]: m for m in group["members"]}
    # Member cleaned 5x this week (streak 1); owner has no history (streak 0).
    assert by_id[member["user_id"]]["streak_weeks"] == 1
    assert by_id[owner["user_id"]]["streak_weeks"] == 0


def test_remote_clean_is_retired_for_everyone(iso):
    owner = _pro_user(iso, "RC_OWN_")
    member = _pro_user(iso, "RC_MEM_")
    code = iso.client.post("/api/family/create",
                           headers=owner["headers"]).json()["invite_code"]
    iso.client.post("/api/family/join", headers=member["headers"],
                    json={"invite_code": code})
    # Owner on a member, member on the owner, owner on themself: all 410.
    assert iso.client.post(
        f"/api/family/remote-clean/{member['user_id']}",
        headers=owner["headers"]).status_code == 410
    assert iso.client.post(
        f"/api/family/remote-clean/{owner['user_id']}",
        headers=member["headers"]).status_code == 410
    assert iso.client.post(
        f"/api/family/remote-clean/{owner['user_id']}",
        headers=owner["headers"]).status_code == 410


def test_leave_when_not_in_a_group(iso):
    user = _pro_user(iso, "FD_")
    r = iso.client.post("/api/family/leave", headers=user["headers"])
    assert r.status_code == 400


def test_solo_owner_leaving_tears_down_group(iso):
    user = _pro_user(iso, "FD_")
    h = user["headers"]
    group_id = iso.client.post("/api/family/create", headers=h).json()["id"]
    r = iso.client.post("/api/family/leave", headers=h)
    assert r.status_code == 200 and r.json() == {"left": True}
    assert iso.find_one("family_groups", {"id": group_id}) is None


def test_member_leaving_keeps_group_alive_for_owner(iso):
    owner = _pro_user(iso, "LEAVE_OWN_")
    member = _pro_user(iso, "LEAVE_MEM_")
    code = iso.client.post("/api/family/create",
                           headers=owner["headers"]).json()["invite_code"]
    iso.client.post("/api/family/join", headers=member["headers"],
                    json={"invite_code": code})
    r = iso.client.post("/api/family/leave", headers=member["headers"])
    assert r.status_code == 200
    group = iso.client.get("/api/family/group", headers=owner["headers"]).json()
    assert group["is_owner"] is True
    assert len(group["members"]) == 1
    assert group["members"][0]["user_id"] == owner["user_id"]
