from bot.robots import RobotsRules

RELIEFWEB = """
User-agent: *
Allow: /core/*.css$
Disallow: /core/
Disallow: /search?
# River crawling control.
Disallow: /*&page=*
Disallow: /*/rss.xml
"""


def test_wildcards_reliefweb():
    r = RobotsRules(RELIEFWEB, "djib-alertes")
    assert r.allowed("https://reliefweb.int/jobs?advanced-search=%28C77%29")
    assert not r.allowed("https://reliefweb.int/jobs/rss.xml?advanced-search=%28C77%29")
    assert not r.allowed("https://reliefweb.int/jobs?advanced-search=%28C77%29&page=2")
    assert not r.allowed("https://reliefweb.int/search?q=x")
    assert r.allowed("https://reliefweb.int/core/a.css")
    assert not r.allowed("https://reliefweb.int/core/a.css?v=1")  # $ = fin exacte
    assert not r.allowed("https://reliefweb.int/core/a.js")


def test_longest_match_and_allow_on_tie():
    r = RobotsRules("User-agent: *\nDisallow: /a\nAllow: /a/b\nAllow: /x\nDisallow: /x\n", "bot")
    assert not r.allowed("https://s/a/c")
    assert r.allowed("https://s/a/b/c")
    assert r.allowed("https://s/x")


def test_specific_group_wins_over_star():
    txt = "User-agent: *\nDisallow: /\n\nUser-agent: Googlebot\nUser-agent: djib-alertes\nDisallow: /prive\n"
    r = RobotsRules(txt, "djib-alertes")
    assert r.allowed("https://s/public")
    assert not r.allowed("https://s/prive/x")
    assert not RobotsRules(txt, "autre-bot").allowed("https://s/public")


def test_empty_disallow_and_no_rules():
    assert RobotsRules("User-agent: *\nDisallow:\n", "bot").allowed("https://s/x")
    assert RobotsRules("", "bot").allowed("https://s/x")
    assert not RobotsRules("User-agent: *\nDisallow: /\n", "bot").allowed("https://s/")
