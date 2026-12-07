"""`sessionkit.launchd` after the move: the kit's names for sessionplatform's launchd.

The parsers' own tests (list, print, error 125, the seam) moved with the code
to sessionplatform's tests/test_launchd.py. What stays here is the promise the
kit makes to its own callers: the same names, the same objects, and
SESSIONKIT_LAUNCHCTL still the seam.
"""

from __future__ import annotations

from _fakelaunchd import FakeLaunchd
from sessionplatform.services import launchd as platform_launchd

from sessionkit import launchd, svcmgr


def test_the_kits_names_are_the_platforms_objects():
    for name in launchd.__all__:
        assert getattr(launchd, name) is getattr(platform_launchd, name), name


def test_one_unreachable_class_for_both_backends_and_no_manager():
    assert svcmgr.Unreachable is launchd.Unreachable
    assert svcmgr.Failed is launchd.Failed
    assert issubclass(svcmgr.NoManager, launchd.Unreachable)


def test_sessionkit_launchctl_is_still_the_seam(tmp_path, monkeypatch):
    fake = FakeLaunchd(tmp_path).job("dev.sessionkit.voice.talk", 9, 0)
    monkeypatch.setenv("SESSIONKIT_LAUNCHCTL", str(fake.program))
    assert launchd.listed() == {"dev.sessionkit.voice.talk": launchd.Listed(9, 0)}
    assert fake.calls() == [["list"]]
