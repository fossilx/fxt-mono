import os

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")


@pytest.fixture(autouse=True)
def config_home(tmp_path, monkeypatch):
    """Never touch the real config folder."""
    from fxtshell import AppInfo
    monkeypatch.setattr(AppInfo, "config_dir", property(lambda self: tmp_path / "config" / self.id))
    monkeypatch.setattr(AppInfo, "data_dir", property(lambda self: tmp_path / "data" / self.id))
    return tmp_path
