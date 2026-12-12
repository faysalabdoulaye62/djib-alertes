import pytest

from bot.filters import CategoryFilter, KeywordMatcher, normalize
from bot.models import Offer


def offer(title, summary="", category="emploi"):
    return Offer(title=title, summary=summary, url="https://x.dj/1", source="t", category=category)


@pytest.mark.parametrize(
    "raw, expected",
    [
        ("Données", "donnees"),
        ("DONNÉES", "donnees"),
        ("Système d’information", "systeme d information"),
        ("système d'information", "systeme d information"),
        ("Maître de conférences", "maitre de conferences"),
        ("Enseignant-Chercheur", "enseignant chercheur"),
        ("Main-d'œuvre", "main d oeuvre"),
    ],
)
def test_normalize(raw, expected):
    assert normalize(raw) == expected


@pytest.mark.parametrize(
    "keyword, text",
    [
        ("données", "Responsable base de donnees"),
        ("donnees", "Gestionnaire de DONNÉES"),
        ("système d'information", "Chef de projet Système d’Information"),
        ("maître de conférences", "Recrutement de MAITRE DE CONFERENCES"),
        ("enseignant-chercheur", "Poste d'enseignant chercheur en économie"),
        ("développeur", "Recrutement de 2 Développeurs web"),
        ("réseau", "Technicien réseaux et télécoms"),
        ("analyste", "Analyste crédit"),
        ("port", "Agent au Port de Djibouti"),
        ("IT", "Responsable IT"),
        ("BI", "Consultant BI / reporting"),
        ("CCNA", "Ingénieur réseau certifié CCNA"),
    ],
)
def test_keyword_matches(keyword, text):
    assert KeywordMatcher([keyword]).find(text) == keyword


@pytest.mark.parametrize(
    "keyword, text",
    [
        ("port", "Rapport annuel"),
        ("port", "Chauffeur transport"),
        ("port", "Agent de support"),
        ("data", "Base de dataset"),  # mot entier uniquement
        ("IT", "Is it possible to apply?"),  # sigle : casse respectée
        ("IT", "Institut national"),
        ("BI", "Agent de bibliothèque"),
        ("banque", "Banquet de fin d'année"),
    ],
)
def test_keyword_no_false_positive(keyword, text):
    assert KeywordMatcher([keyword]).find(text) is None


def test_category_filter_keyword_and_exclude():
    f = CategoryFilter.from_config("emploi", {"keywords": ["data"], "exclude": ["stage", "stagiaire"]})
    assert f.check(offer("Data analyst junior"))[0] is True
    assert f.check(offer("Stage data analyst"))[0] is False
    assert f.check(offer("Stagiaire data"))[1] == "exclu par « stagiaire »"
    assert f.check(offer("Comptable"))[0] is False


def test_category_filter_uses_summary():
    f = CategoryFilter.from_config("emploi", {"keywords": ["statistique"]})
    assert f.check(offer("Chargé d'études", summary="Profil : master en statistiques"))[0] is True


def test_match_all_and_exclude():
    f = CategoryFilter.from_config("emploi", {"match_all": True, "exclude": ["chauffeur"]})
    assert f.check(offer("Comptable"))[0] is True
    assert f.check(offer("Chauffeur"))[0] is False


def test_disabled_category():
    f = CategoryFilter.from_config("emploi", {"enabled": False, "match_all": True})
    assert f.check(offer("N'importe quoi"))[0] is False


def test_default_config_keywords():
    from pathlib import Path

    from bot.config import load_config
    from bot.filters import build_filters

    filters = build_filters(load_config(Path(__file__).parents[1] / "config.yaml"))
    assert filters["emploi"].check(offer("Analyste Data Marketing"))[0]
    assert filters["emploi"].check(offer("Enseignant vacataire"))[0]
    assert not filters["emploi"].check(offer("Chauffeur poids lourd"))[0]
    ao = offer("Acquisition d'équipements informatiques", category="appel_offres")
    assert filters["appel_offres"].check(ao)[0]


@pytest.mark.parametrize(
    "keyword, text",
    [
        ("enseign*", "Enseignant de mathématiques"),
        ("enseign*", "Enseignante en anglais"),
        ("enseign*", "Direction de l'Enseignement supérieur"),
        ("enseign*", "Recrutement de 10 ENSEIGNANTS"),
        ("développ*", "Chargé de developpement commercial"),
        ("développ*", "Développeuse Python"),
        ("statisti*", "Statisticien principal"),
        ("analys*", "Analyse financière"),
        ("logisti*", "Logisticien"),
        ("informati*", "Informaticien"),
        ("base de donn*", "Administrateur base de données"),
    ],
)
def test_wildcard_matches(keyword, text):
    assert KeywordMatcher([keyword]).find(text) == keyword


@pytest.mark.parametrize(
    "keyword, text",
    [
        ("enseign*", "Agent de renseignement"),  # pas au milieu d'un mot
        ("analys*", "Psychanalyste"),
        ("logisti*", "Chef de projet"),
        ("informati*", "Désinformation"),
    ],
)
def test_wildcard_requires_word_start(keyword, text):
    assert KeywordMatcher([keyword]).find(text) is None


def test_tic_acronym_case_sensitive():
    m = KeywordMatcher(["TIC"])
    assert m.find("Responsable TIC") == "TIC"
    assert m.find("Tic-tac et tics nerveux") is None


def test_new_emploi_keywords_in_config():
    from pathlib import Path

    from bot.config import load_config
    from bot.filters import build_filters

    f = build_filters(load_config(Path(__file__).parents[1] / "config.yaml"))["emploi"]
    for title in ["Enseignante de français", "Formatrice en bureautique", "Logisticien",
                  "Chargée de l'enseignement", "Statisticienne", "Responsable TIC",
                  "Développeur full-stack", "Agent bancaire"]:
        assert f.check(offer(title))[0], title
    for title in ["Agent de renseignement", "Comptable", "Chauffeur"]:
        assert not f.check(offer(title))[0], title


def test_title_only_keyword():
    m = KeywordMatcher([{"keyword": "banque", "title_only": True}, "data"])
    assert m.find("Agent de banque") == "banque"
    assert m.find("Chef de projet", "Financé par la Banque mondiale") is None
    assert m.find("Chef de projet", "Profil data") == "data"  # mot-clé normal : résumé inclus


def test_title_only_in_exclude_and_bad_entry():
    f = CategoryFilter.from_config("emploi", {"match_all": True,
                                              "exclude": [{"keyword": "stage", "title_only": True}]})
    assert f.check(offer("Stage comptable"))[0] is False
    assert f.check(offer("Comptable", summary="pas de stage"))[0] is True
    with pytest.raises(ValueError):
        KeywordMatcher([{"title_only": True}])


def test_config_decisions_phase2():
    from pathlib import Path

    from bot.config import load_config
    from bot.filters import build_filters

    f = build_filters(load_config(Path(__file__).parents[1] / "config.yaml"))["emploi"]
    assert f.check(offer("Développeuse Python"))[0]
    assert not f.check(offer("Chef de projet gouvernance", summary="Programme pour le développement"))[0]
    assert not f.check(offer("Chef de projet", summary="cofinancé par la Banque mondiale"))[0]
    assert f.check(offer("Responsable logistique"))[0]
    assert not f.check(offer("Travailleur-conseil", summary="poste en logistique"))[0]
    assert not f.check(offer("Analyste data — RECRUTEMENT OIIPC CANADA"))[0]
