"""Archery owns OAuth tokens. This client owns only its cookie jar and CSRF token."""
from html.parser import HTMLParser
from urllib.parse import parse_qs, urljoin, urlsplit

import requests

from profile_store import ArcheryError


def origin(url):
    parsed = urlsplit(url)
    if parsed.scheme != "https" or not parsed.hostname or parsed.username is not None:
        raise ArcheryError("Expected an HTTPS URL without embedded credentials.")
    return parsed.scheme + "://" + parsed.netloc


class LoginForm(HTMLParser):
    def __init__(self):
        super().__init__()
        self.action = None
        self.csrf = None

    def handle_starttag(self, tag, attrs):
        attrs = dict(attrs)
        if tag == "form" and attrs.get("id") == "kc-form-login":
            self.action = attrs.get("action")
        if tag == "input" and attrs.get("name") == "csrfmiddlewaretoken":
            self.csrf = attrs.get("value")


def form_from(response):
    form = LoginForm()
    form.feed(response.text)
    return form


class Archery:
    def __init__(self, site, issuer):
        self.site = origin(site)
        self.issuer = issuer.rstrip("/")
        self.provider = origin(issuer)
        self.session = requests.Session()
        self.csrf = None

    def follow(self, response):
        for _ in range(12):
            if not response.is_redirect:
                return response
            url = urljoin(response.url, response.headers["Location"])
            if origin(url) not in (self.site, self.provider):
                raise ArcheryError("Login requires an external identity provider.")
            response = self.session.get(url, allow_redirects=False, timeout=25)
        raise ArcheryError("Too many login redirects.")

    def login(self, profile):
        self.session.cookies.clear()
        self.csrf = None
        entry = self.session.get(self.site + "/oidc/authenticate/", allow_redirects=False, timeout=25)
        target = urljoin(entry.url, entry.headers.get("Location", ""))
        expected = profile.get("client_id") or "archery"
        if (not entry.is_redirect or origin(target) != self.provider
                or urlsplit(target).path != urlsplit(self.issuer).path + "/protocol/openid-connect/auth"
                or parse_qs(urlsplit(target).query, keep_blank_values=True).get("client_id") != [expected]):
            raise ArcheryError("Unexpected Keycloak authorization endpoint or client ID. Check the environment configuration.")
        page = self.follow(entry)
        form = form_from(page)
        if origin(page.url) != self.provider or not form.action:
            raise ArcheryError("Keycloak did not provide its username/password form.")
        action = urljoin(page.url, form.action)
        if (origin(action) != self.provider or
                urlsplit(action).path != urlsplit(self.issuer).path + "/login-actions/authenticate"):
            raise ArcheryError("Unexpected Keycloak form destination; check the configured realm.")
        landing = self.follow(self.session.post(
            action, data={"username": profile["username"], "password": profile["password"]},
            allow_redirects=False, timeout=25,
        ))
        if origin(landing.url) != self.site or landing.status_code != 200:
            raise ArcheryError("Login incomplete. Check account, password, MFA or required Keycloak actions.")
        page = self.session.get(self.site + "/sqlquery/", allow_redirects=False, timeout=25)
        if page.status_code != 200:
            raise ArcheryError("The Archery query page is unavailable after login.")
        host = urlsplit(self.site).hostname
        cookie = next((c.value for c in self.session.cookies if c.name == "csrftoken"
                       and (host == c.domain.lstrip(".") or host.endswith("." + c.domain.lstrip(".")))), None)
        self.csrf = form_from(page).csrf or cookie
        if not self.csrf:
            raise ArcheryError("The Archery query page did not provide a CSRF token.")

    def api(self, endpoint, payload, profile_loader):
        for attempt in range(2):
            if not self.csrf:
                self.login(profile_loader())
            headers = {"Accept": "application/json"}
            if payload is not None:
                headers.update({"Origin": self.site, "Referer": self.site + "/sqlquery/",
                                "X-CSRFToken": self.csrf})
            response = self.session.request(
                "GET" if payload is None else "POST", self.site + "/api/v1/query/" + endpoint,
                json=payload, headers=headers, allow_redirects=False, timeout=45,
            )
            location = urljoin(response.url, response.headers.get("Location", ""))
            expired = response.status_code == 401 or (
                response.is_redirect and origin(location) == self.site
                and urlsplit(location).path in ("/login/", "/oidc/authenticate/")
            )
            if expired:
                self.csrf = None
                if attempt == 0:
                    continue
            if response.status_code != 200:
                raise ArcheryError(f"Archery HTTP {response.status_code} at /api/v1/query/{endpoint}")
            if "application/json" not in response.headers.get("Content-Type", ""):
                raise ArcheryError("Archery returned a non-JSON response.")
            result = response.json()
            if result.get("code") != "OK" or result.get("status") != 0:
                raise ArcheryError("Archery query refused: " + str(result.get("code", "unknown")))
            return result
