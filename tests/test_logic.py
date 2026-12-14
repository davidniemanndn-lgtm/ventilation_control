"""Tests der Regel-Logik (ohne Home Assistant): python -m pytest tests"""
import importlib.util
import sys
from datetime import datetime, time, timedelta
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1] / "custom_components" / "ventilation_control"


def _load(name):
    spec = importlib.util.spec_from_file_location(f"vc_{name}", ROOT / f"{name}.py")
    mod = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = mod
    spec.loader.exec_module(mod)
    return mod


L = _load("logic")
C = _load("const")
QS, QE = time(21, 0), time(7, 0)
T0 = datetime(2026, 12, 13, 18, 0)


def settings(**kw):
    s = dict(C.DEFAULTS)
    s.update(kw)
    return s


def run(rules, s, inp, st, now):
    return L.evaluate(rules, s, inp, st, now, C.parse_time(s["quiet_start"]), C.parse_time(s["quiet_end"]))


def test_bad_duschen_ein_und_nach_nachlauf_aus():
    r, s, st = L.Rules(humidity=True), settings(), L.RunState()
    d = run(r, s, L.Inputs(rh=75, fan_on=False), st, T0)
    assert d.on is True and d.reason == L.R_HUM
    on_since = T0
    # Feuchte sinkt unter 62 %, Nachlauf 5 min
    d = run(r, s, L.Inputs(rh=60, fan_on=True, fan_on_since=on_since), st, T0 + timedelta(minutes=20))
    assert d.on is True
    d = run(r, s, L.Inputs(rh=60, fan_on=True, fan_on_since=on_since), st, T0 + timedelta(minutes=26))
    assert d.on is False


def test_zwischen_schwellen_bleibt_aus():
    r, s, st = L.Rules(humidity=True), settings(), L.RunState()
    assert run(r, s, L.Inputs(rh=65), st, T0).on is False


def test_mindestlaufzeit_haelt_an():
    r, s, st = L.Rules(humidity=True), settings(), L.RunState()
    # manuell an, kein Bedarf: erst nach 10 min aus
    d = run(r, s, L.Inputs(rh=50, fan_on=True, fan_on_since=T0), st, T0 + timedelta(minutes=3))
    assert d.on is True and d.reason == L.R_MIN_RUN
    d = run(r, s, L.Inputs(rh=50, fan_on=True, fan_on_since=T0), st, T0 + timedelta(minutes=11))
    assert d.on is False


def test_nach_stromausfall_sofort_aus():
    r, s, st = L.Rules(humidity=True), settings(), L.RunState()
    now = T0 + timedelta(seconds=20)
    d = run(r, s, L.Inputs(rh=55, fan_on=True, fan_on_since=T0, reconnected=True), st, now)
    assert d.on is False and d.reason == L.R_RECONNECT


def test_ruhezeit_aus_und_ausnahme_begrenzt():
    r = L.Rules(humidity=True)
    s = settings(quiet_enabled=True, quiet_exception=True, exception_minutes=30)
    st = L.RunState()
    night = datetime(2026, 12, 13, 23, 0)
    # 72 %: über Einschaltschwelle, aber unter Ausnahme (80 %) → Ruhezeit
    d = run(r, s, L.Inputs(rh=72), st, night)
    assert d.on is False and d.reason == L.R_QUIET
    # 85 %: Ausnahme darf laufen
    d = run(r, s, L.Inputs(rh=85), st, night)
    assert d.on is True and d.reason == L.R_QUIET_EXC
    # nach 30 min ist die Ausnahme aufgebraucht
    d = run(r, s, L.Inputs(rh=85, fan_on=True, fan_on_since=night), st, night + timedelta(minutes=31))
    assert d.on is False
    d = run(r, s, L.Inputs(rh=85), st, night + timedelta(minutes=40))
    assert d.on is False
    # Feuchte war unter der Ausnahme → nächste Ausnahme wieder möglich
    run(r, s, L.Inputs(rh=70), st, night + timedelta(minutes=50))
    d = run(r, s, L.Inputs(rh=86), st, night + timedelta(minutes=55))
    assert d.on is True


def test_ruhezeit_ohne_ausnahme_bleibt_aus():
    r = L.Rules(humidity=True)
    s = settings(quiet_enabled=True, quiet_exception=False)
    d = run(r, s, L.Inputs(rh=95), L.RunState(), datetime(2026, 12, 14, 6, 30))
    assert d.on is False
    d = run(r, s, L.Inputs(rh=95), L.RunState(), datetime(2026, 12, 14, 7, 0))
    assert d.on is True


def test_leistung_selbst_gestoppt_dann_aus_und_sperre():
    r = L.Rules(humidity=True, power=True)
    s = settings(power_stop=True, power_threshold=3, power_stop_minutes=2, min_run=5)
    st = L.RunState()
    run(r, s, L.Inputs(rh=80, fan_on=False), st, T0)
    run(r, s, L.Inputs(rh=80, power=15, fan_on=True, fan_on_since=T0), st, T0 + timedelta(minutes=3))
    run(r, s, L.Inputs(rh=78, power=0.4, fan_on=True, fan_on_since=T0), st, T0 + timedelta(minutes=8))
    d = run(r, s, L.Inputs(rh=78, power=0.4, fan_on=True, fan_on_since=T0), st, T0 + timedelta(minutes=10))
    assert d.on is False and d.reason == L.R_SELF_STOP
    # noch feucht: nicht gleich wieder einschalten
    d = run(r, s, L.Inputs(rh=78, fan_on=False), st, T0 + timedelta(minutes=12))
    assert d.on is False and d.reason == L.R_SELF_STOP
    # erst trocken, dann wieder feucht → wieder an
    run(r, s, L.Inputs(rh=55), st, T0 + timedelta(minutes=30))
    run(r, s, L.Inputs(rh=55), st, T0 + timedelta(minutes=40))
    d = run(r, s, L.Inputs(rh=75), st, T0 + timedelta(minutes=60))
    assert d.on is True


def test_hoechstlaufzeit_und_pause():
    r, s, st = L.Rules(humidity=True), settings(max_run=90, pause=30), L.RunState()
    run(r, s, L.Inputs(rh=80), st, T0)
    d = run(r, s, L.Inputs(rh=80, fan_on=True, fan_on_since=T0), st, T0 + timedelta(minutes=91))
    assert d.on is False and d.reason == L.R_MAX_RUN
    d = run(r, s, L.Inputs(rh=80), st, T0 + timedelta(minutes=100))
    assert d.on is False and d.reason == L.R_PAUSE
    d = run(r, s, L.Inputs(rh=80), st, T0 + timedelta(minutes=122))
    assert d.on is True


def test_garage_entfeuchten_und_tuer():
    r = L.Rules(dehumidify=True, door=True)
    s, st = settings(), L.RunState()
    inp = dict(t_in=10, rh_in=80, t_out=5, rh_out=70)
    d = run(r, s, L.Inputs(**inp), st, T0)
    assert d.on is True and d.reason == L.R_DEHUM
    d = run(r, s, L.Inputs(**inp, door_open=True, door_open_since=T0, fan_on=True, fan_on_since=T0),
            st, T0 + timedelta(minutes=1))
    assert d.on is False and d.reason == L.R_DOOR


def test_fenster_mit_verzoegerung_und_abschaltbar():
    r = L.Rules(humidity=True, door=True)
    s, st = settings(open_delay=2, min_run=0), L.RunState()
    run(r, s, L.Inputs(rh=80), st, T0)
    opened = T0 + timedelta(minutes=5)
    d = run(r, s, L.Inputs(rh=80, door_open=True, door_open_since=opened, fan_on=True, fan_on_since=T0),
            st, opened + timedelta(minutes=1))
    assert d.on is True
    d = run(r, s, L.Inputs(rh=80, door_open=True, door_open_since=opened, fan_on=True, fan_on_since=T0),
            st, opened + timedelta(minutes=3))
    assert d.on is False and d.reason == L.R_DOOR
    # Option aus: Lüfter läuft trotz offenem Fenster weiter
    s2 = settings(open_off=False)
    d = run(r, s2, L.Inputs(rh=80, door_open=True, door_open_since=opened), L.RunState(), opened + timedelta(minutes=10))
    assert d.on is True


def test_garage_frost():
    r = L.Rules(dehumidify=True)
    d = run(r, settings(), L.Inputs(t_in=2, rh_in=90, t_out=-5, rh_out=60), L.RunState(), T0)
    assert d.on is False


def test_stufen_luftguete_und_fest():
    r = L.Rules(air_quality=True, staged=True, stages=4)
    s, st = settings(), L.RunState()
    assert run(r, s, L.Inputs(aq=1000), st, T0).stage == 1
    assert run(r, s, L.Inputs(aq=1400), st, T0).stage == 4
    s2 = settings(stage_mode="fixed", fixed_stage=1)
    assert run(r, s2, L.Inputs(aq=1400), L.RunState(), T0).stage == 1


def test_ruhezeit_hoechstens_stufe1():
    r = L.Rules(air_quality=True, staged=True, stages=4)
    s = settings(quiet_enabled=True, quiet_mode="stage1")
    d = run(r, s, L.Inputs(aq=1300), L.RunState(), datetime(2026, 12, 13, 23, 0))
    assert d.on is True and d.stage == 1


def test_automatik_aus_schaltet_nichts():
    d = run(L.Rules(humidity=True), settings(automatik=False), L.Inputs(rh=90), L.RunState(), T0)
    assert d.on is None
