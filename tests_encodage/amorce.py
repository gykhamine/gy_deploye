"""Amorce de test : charge engine.ia_integration SANS Django (modules Django minimaux factices).
Lancer : python tests_encodage/test_encodage.py  (depuis la racine du projet ; numpy et pandas suffisent)."""
import os, sys, types
RACINE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, RACINE)
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

def stub(nom, **attrs):
    m = types.ModuleType(nom)
    m.__dict__.update(attrs)
    sys.modules[nom] = m
    return m

stub("requests")
django = stub("django")
stub("django.conf", settings=types.SimpleNamespace(MEDIA_ROOT="/tmp", BASE_DIR="/tmp", DEBUG=False))
fonctionnel = stub("django.utils.functional", lazy=lambda f, *t: (lambda *a, **k: f(*a, **k)), Promise=())
stub("django.utils", timezone=stub("django.utils.timezone", now=lambda: None), functional=fonctionnel)
django.conf = sys.modules["django.conf"]; django.utils = sys.modules["django.utils"]

class _ChampDyn:
    TYPES_DOCUMENT = ("json",)
stub("engine.models", ChampDynamique=_ChampDyn)

import engine.ia_integration as ia   # noqa: E402
import engine.encodage_champs as enc  # noqa: E402
import engine.ia_integration._part_001 as p1  # noqa: E402
import engine.ia_integration._part_002 as p2  # noqa: E402
from engine import i18n  # noqa: E402
