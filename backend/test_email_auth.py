from email_auth import _hash, _verify

def test_correct_password_accepted():
    assert _verify("correct horse 9", _hash("correct horse 9"))

def test_wrong_password_rejected():
    assert not _verify("wrong", _hash("correct horse 9"))

def test_password_never_stored_plain():
    assert "correct horse 9" not in _hash("correct horse 9")

from microsoft_auth import return_allowed
ALLOWED = "https://site.lovable.app/auth/callback,devicepulse://"

def test_listed_website_return_allowed():
    assert return_allowed("https://site.lovable.app/auth/callback", ALLOWED)

def test_phone_app_return_allowed():
    assert return_allowed("devicepulse://", ALLOWED)

def test_unknown_site_refused():
    assert not return_allowed("https://evil.example/auth/callback", ALLOWED)

def test_lookalike_site_refused():
    assert not return_allowed("https://site.lovable.app/auth/callback.evil.example", ALLOWED)
