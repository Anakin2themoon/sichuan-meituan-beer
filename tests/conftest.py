import pytest
from beer_system.store import init_db

@pytest.fixture(autouse=True)
def isolated_db(tmp_path, monkeypatch):
    for key in ("FLASH_PACKAGE","FOOD_PACKAGE","FLASH_ACTIVITY","FOOD_ACTIVITY","ANDROID_UDID"):
        monkeypatch.delenv(key, raising=False)
    monkeypatch.setenv("BEER_DB_PATH",str(tmp_path/"test_beer.db"))
    monkeypatch.setenv("BEER_MODE","demo")
    init_db()
