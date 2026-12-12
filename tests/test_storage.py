from bot.models import Offer
from bot.storage import Storage


def mk(n, source="s"):
    return Offer(title=f"Offre {n}", url=f"https://x.dj/{n}", source=source, category="emploi")


def test_seen(tmp_path):
    db = tmp_path / "seen.db"
    with Storage(db) as st:
        o = mk(1)
        assert not st.is_seen(o.uid)
        st.mark_seen(o)
        st.mark_seen(o)  # idempotent
        assert st.is_seen(o.uid)
        assert st.count_seen() == 1
    with Storage(db) as st:  # persistance sur disque
        assert st.is_seen(mk(1).uid)


def test_seeded_flag(tmp_path):
    with Storage(tmp_path / "seen.db") as st:
        assert not st.is_seeded("a")
        st.mark_seeded("a")
        assert st.is_seeded("a")
        assert not st.is_seeded("b")


def test_failures_and_single_alert(tmp_path):
    with Storage(tmp_path / "seen.db") as st:
        assert st.record_failure("a", "boom") == 1
        assert not st.needs_down_alert("a", 3)
        st.record_failure("a", "boom")
        assert st.record_failure("a", "boom") == 3
        assert st.needs_down_alert("a", 3)
        st.mark_alert_sent("a")
        st.record_failure("a", "boom")
        assert not st.needs_down_alert("a", 3)  # une seule alerte
        assert st.record_success("a", 10) is True  # rétablie après alerte
        assert st.record_success("a", 10) is False
        assert st.record_failure("a", "boom") == 1


def test_readonly_does_not_touch_disk(tmp_path):
    db = tmp_path / "seen.db"
    with Storage(db) as st:
        st.mark_seen(mk(1))
    before = db.read_bytes()
    with Storage(db, readonly=True) as st:
        assert st.is_seen(mk(1).uid)  # voit les données existantes
        st.mark_seen(mk(2))
        st.mark_seeded("x")
        assert st.is_seen(mk(2).uid)
    assert db.read_bytes() == before
    with Storage(db) as st:
        assert not st.is_seen(mk(2).uid)


def test_readonly_without_db_creates_nothing(tmp_path):
    db = tmp_path / "absent" / "seen.db"
    with Storage(db, readonly=True) as st:
        st.mark_seen(mk(1))
    assert not db.exists()
