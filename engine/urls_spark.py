"""URLs de la page super-admin « Calcul distribué (Spark) » — fusionnées dans engine/urls.py."""
from django.urls import path

from . import views_spark as v

urlpatterns = [
    path("spark/", v.vue_spark, name="vue_spark"),
    path("api/spark/config", v.api_spark_config, name="api_spark_config"),
    path("api/spark/activer", v.api_spark_activer, name="api_spark_activer"),
    path("api/spark/etat", v.api_spark_etat, name="api_spark_etat"),
    path("api/spark/tester", v.api_spark_tester, name="api_spark_tester"),
    path("api/spark/scripts", v.api_spark_scripts, name="api_spark_scripts"),
    path("api/spark/essai", v.api_spark_essai, name="api_spark_essai"),
    path("api/spark/fonctions", v.api_spark_fonctions, name="api_spark_fonctions"),
]
