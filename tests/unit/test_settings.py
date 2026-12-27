import pytest

from strata_diem import settings


def test_the_time_zone_defaults_can_be_set_and_refuses_nonsense(monkeypatch: pytest.MonkeyPatch):
    assert settings.timezone().key == "Europe/London"
    settings.SETTINGS.save({"timezone": " Europe/Paris "})
    assert settings.timezone().key == "Europe/Paris"
    monkeypatch.setenv("DIEM_TIMEZONE", "Asia/Tokyo")
    assert settings.timezone().key == "Asia/Tokyo"
    for bad in ("Mars/Olympus", "../etc"):
        with pytest.raises(ValueError, match="not a time zone"):
            settings.SETTINGS.save({"timezone": bad})
