"""Classe de base des sources + client HTTP « poli » partagé."""

from __future__ import annotations

import logging
import random
import time
from abc import ABC, abstractmethod
from typing import Any, Callable, ClassVar
from urllib.parse import urlsplit

import requests
from bs4 import BeautifulSoup

from ..models import Offer
from ..robots import AllowAll, DisallowAll, RobotsRules

log = logging.getLogger(__name__)

USER_AGENT = (
    "djib-alertes/1.0 (bot non commercial de veille des offres d'emploi "
    "et appels d'offres a Djibouti; python-requests)"
)
ROBOTS_AGENT = "djib-alertes"
RETRY_STATUS = {429, 500, 502, 503, 504}


class SourceParseError(Exception):
    """La page ne ressemble plus à ce que le parser attend (site modifié).

    Un parser doit lever cette erreur plutôt que renvoyer une liste vide quand
    il ne reconnaît pas la structure : une liste vide signifie « aucune offre
    actuellement » et la source est alors considérée comme fonctionnelle.
    """


class RobotsDisallowed(Exception):
    """L'URL est interdite aux robots par le robots.txt du site."""


class HttpClient:
    """Client HTTP partagé par toutes les sources.

    - User-Agent explicite
    - timeout 20 s, 2 tentatives max (erreurs réseau, 429, 5xx)
    - pause aléatoire de 1 à 2 s entre deux requêtes vers un même site
    - respect de robots.txt (mis en cache par site)
    """

    def __init__(
        self,
        *,
        timeout: float = 20,
        attempts: int = 2,
        delay_range: tuple[float, float] = (1.0, 2.0),
        respect_robots: bool = True,
        session: requests.Session | None = None,
        sleep: Callable[[float], None] = time.sleep,
        clock: Callable[[], float] = time.monotonic,
    ):
        self.session = session or requests.Session()
        self.session.headers.update(
            {"User-Agent": USER_AGENT, "Accept-Language": "fr,en;q=0.8"}
        )
        self.timeout = timeout
        self.attempts = max(1, attempts)
        self.delay_range = delay_range
        self.respect_robots = respect_robots
        self.sleep = sleep
        self.clock = clock
        self._last_hit: dict[str, float] = {}
        self._robots: dict[str, RobotsRules | AllowAll | DisallowAll] = {}

    @staticmethod
    def _origin(url: str) -> str:
        p = urlsplit(url)
        return f"{p.scheme}://{p.netloc}".lower()

    def _throttle(self, origin: str) -> None:
        last = self._last_hit.get(origin)
        if last is not None:
            wait = random.uniform(*self.delay_range) - (self.clock() - last)
            if wait > 0:
                self.sleep(wait)

    # -- robots.txt ---------------------------------------------------------
    def _robots_for(self, origin: str) -> RobotsRules | AllowAll | DisallowAll:
        if origin in self._robots:
            return self._robots[origin]
        self._throttle(origin)
        try:
            resp = self.session.get(f"{origin}/robots.txt", timeout=self.timeout)
        except requests.RequestException as e:
            log.info("robots.txt de %s illisible (%s) : accès considéré comme autorisé", origin, e)
            rules = AllowAll()
        else:
            if resp.status_code in (401, 403):
                rules = DisallowAll()
            elif resp.status_code >= 400:
                rules = AllowAll()
            else:
                rules = RobotsRules(resp.text, ROBOTS_AGENT)
        finally:
            self._last_hit[origin] = self.clock()
        self._robots[origin] = rules
        return rules

    def allowed(self, url: str) -> bool:
        if not self.respect_robots:
            return True
        return self._robots_for(self._origin(url)).allowed(url)

    # -- requêtes -----------------------------------------------------------
    def request(self, method: str, url: str, *, check_robots: bool = True, **kwargs: Any) -> requests.Response:
        if check_robots and not self.allowed(url):
            raise RobotsDisallowed(f"robots.txt interdit l'accès à {url}")
        origin = self._origin(url)
        last_exc: Exception | None = None
        for attempt in range(1, self.attempts + 1):
            self._throttle(origin)
            try:
                resp = self.session.request(method, url, timeout=self.timeout, **kwargs)
            except (requests.ConnectionError, requests.Timeout) as e:
                last_exc = e
                log.warning("%s %s : %s (tentative %d/%d)", method, url, e, attempt, self.attempts)
                self._last_hit[origin] = self.clock()
                continue
            self._last_hit[origin] = self.clock()
            if resp.status_code in RETRY_STATUS and attempt < self.attempts:
                log.warning("%s %s : HTTP %s (tentative %d/%d)", method, url, resp.status_code, attempt, self.attempts)
                self.sleep(3)
                continue
            resp.raise_for_status()
            return resp
        assert last_exc is not None
        raise last_exc

    def get(self, url: str, **kwargs: Any) -> requests.Response:
        return self.request("GET", url, **kwargs)

    def post(self, url: str, **kwargs: Any) -> requests.Response:
        return self.request("POST", url, **kwargs)

    def get_json(self, url: str, **kwargs: Any) -> Any:
        return self.get(url, **kwargs).json()

    def get_soup(self, url: str, **kwargs: Any) -> BeautifulSoup:
        return BeautifulSoup(self.get(url, **kwargs).content, "lxml")


class Source(ABC):
    """Une source d'offres. Chaque sous-classe = un site, dans son propre fichier.

    Attributs de classe à définir :
      name     : clé technique, utilisée dans config.yaml et dans l'uid
      label    : nom affiché dans les messages Telegram
      category : "emploi" ou "appel_offres"
      method   : "API", "RSS", "HTML" ou "Playwright" (documentation)
    """

    name: ClassVar[str]
    label: ClassVar[str]
    category: ClassVar[str]
    method: ClassVar[str] = "HTML"

    def __init__(self, http: HttpClient, options: dict | None = None):
        self.http = http
        self.options = options or {}

    def missing_config(self) -> str | None:
        """Raison pour laquelle la source ne peut pas tourner (identifiants
        absents...), ou None. Une source non configurée est ignorée sans erreur."""
        return None

    @abstractmethod
    def fetch(self) -> list[Offer]:
        """Récupère les offres actuellement publiées. Peut lever une exception."""

    def make_offer(self, **kwargs: Any) -> Offer:
        kwargs.setdefault("source", self.name)
        kwargs.setdefault("category", self.category)
        return Offer(**kwargs)
