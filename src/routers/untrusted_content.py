"""
Checks for content that asset owners provide and that the API serves to others.

They run on POST and PUT. They are deliberately NOT pydantic validators on the models: those would
also run when existing rows are read from the database, so a single row stored before these checks
existed would make GET requests fail.
"""

import ipaddress
import socket
from http import HTTPStatus
from typing import Any
from urllib.parse import urlsplit

import nh3
from fastapi import HTTPException

from database.model.ai_asset.distribution import DistributionBase
from database.model.ai_resource.text import TextBase

ALLOWED_URL_SCHEMES = frozenset({"http", "https"})
# Fields with one link (same_as on every type, funding_link on projects, registration_link on
# events) and with a list of links (relevant_link on every type). They are checked like content_url.
LINK_FIELDS = frozenset({"same_as", "funding_link", "registration_link"})
LINK_LIST_FIELDS = frozenset({"relevant_link"})

ALLOWED_HTML_TAGS = frozenset(
    {
        "a",
        "abbr",
        "b",
        "blockquote",
        "br",
        "code",
        "dd",
        "del",
        "div",
        "dl",
        "dt",
        "em",
        "figcaption",
        "figure",
        "h1",
        "h2",
        "h3",
        "h4",
        "h5",
        "h6",
        "hr",
        "i",
        "img",
        "li",
        "ol",
        "p",
        "pre",
        "s",
        "span",
        "strong",
        "sub",
        "sup",
        "table",
        "tbody",
        "td",
        "tfoot",
        "th",
        "thead",
        "tr",
        "u",
        "ul",
    }
)
ALLOWED_HTML_ATTRIBUTES = {
    "a": {"href", "title"},
    "abbr": {"title"},
    "img": {"src", "alt", "title", "width", "height"},
    "td": {"colspan", "rowspan"},
    "th": {"colspan", "rowspan"},
}
ALLOWED_HTML_URL_SCHEMES = frozenset({"http", "https", "mailto"})
# The classes that the texts migrated from AI4Europe use, which were approved with that markup.
# Only these classes are kept, and only on these tags; any other class is removed.
# Do not add "class" to ALLOWED_HTML_ATTRIBUTES as well: nh3 (ammonia) cannot combine the two and
# panics.
ALLOWED_HTML_CLASSES = {
    "div": {
        "ai4europe-body",
        "ai4europe-lead",
        "ai4europe-section-header",
        "ai4europe-summary",
        "ai4europe-summary--combined",
    },
    "p": {"ai4europe-news--source"},
    "figcaption": {"ai4europe-media--contrast", "ai4europe-media--copyright"},
}


def is_safe_content_url(url: str | None) -> bool:
    """
    True if `url` is an http(s) URL that points to a public host.

    This blocks other schemes (javascript:, data:, file:, ...), URLs without a host, URLs with
    credentials (https://api.aiodp.eu@evil.example looks like it points to api.aiodp.eu), and
    hosts that are internal: localhost and private, loopback, link-local or reserved IP
    addresses, also when written in an unusual form (e.g. 2852039166 for 169.254.169.254).

    It does not resolve domain names: a public-looking domain can still resolve to an internal
    address. Clients that follow these URLs must protect themselves as well.
    """
    if not url or any(ord(char) <= 0x20 or ord(char) == 0x7F for char in url):
        return False
    try:
        parts = urlsplit(url)
        host = parts.hostname
        parts.port  # noqa: B018 - raises ValueError for an invalid port
    except ValueError:
        return False
    if parts.scheme.lower() not in ALLOWED_URL_SCHEMES or not host:
        return False
    if parts.username is not None or parts.password is not None:
        return False

    host = host.rstrip(".").lower()
    if not host or host == "localhost" or host.endswith(".localhost"):
        return False

    ip = _parse_ip_address(host)
    return ip is None or ip.is_global


def _parse_ip_address(host: str) -> ipaddress.IPv4Address | ipaddress.IPv6Address | None:
    """The IP address `host` refers to, or None if it is a domain name."""
    try:
        return ipaddress.ip_address(host)
    except ValueError:
        pass
    try:
        # Accepts the shorthand forms that clients also accept: "127.1", "0x7f.0.0.1", "2130706433"
        return ipaddress.IPv4Address(socket.inet_aton(host))
    except OSError:
        return None


def sanitize_html(html: str) -> str:
    """Remove everything from `html` that is not explicitly allowed, such as scripts and
    event handlers (onerror=...), keeping the formatting."""
    return nh3.clean(
        html,
        tags=set(ALLOWED_HTML_TAGS),
        attributes={tag: set(attributes) for tag, attributes in ALLOWED_HTML_ATTRIBUTES.items()},
        allowed_classes={tag: set(classes) for tag, classes in ALLOWED_HTML_CLASSES.items()},
        url_schemes=set(ALLOWED_HTML_URL_SCHEMES),
        link_rel="noopener noreferrer nofollow",
        strip_comments=True,
    )


def check_untrusted_content(resource: Any) -> None:
    """
    Check and clean the user-provided content of a resource sent with a POST or PUT request.

    - Every `content_url` of a distribution or media item, and every link in `LINK_FIELDS` and
      `LINK_LIST_FIELDS`, must be a safe http(s) URL (see `is_safe_content_url`), otherwise a 422
      is raised. An empty link ("") counts as no link: connectors and existing assets send it.
    - Every `html` of a text field (e.g. `description`, `content`) is sanitized in place.
    """
    for field_name in resource.__fields__:
        value = getattr(resource, field_name, None)
        if field_name in LINK_FIELDS:
            _raise_if_unsafe_link(value, field_name)
        elif field_name in LINK_LIST_FIELDS:
            for index, link in enumerate(value or []):
                _raise_if_unsafe_link(link, f"{field_name}[{index}]")
        elif isinstance(value, TextBase):
            if value.html:
                value.html = sanitize_html(value.html)
        elif isinstance(value, list):
            for index, item in enumerate(value):
                if (
                    isinstance(item, DistributionBase)
                    and item.content_url is not None
                    and not is_safe_content_url(item.content_url)
                ):
                    raise _invalid_url(f"{field_name}[{index}].content_url")


def _raise_if_unsafe_link(link: str | None, location: str) -> None:
    if link and not is_safe_content_url(link):
        raise _invalid_url(location)


def _invalid_url(location: str) -> HTTPException:
    return HTTPException(
        status_code=HTTPStatus.UNPROCESSABLE_ENTITY,
        detail=(
            f"Invalid `{location}`: it must be an http or https URL with a public host name, "
            "and without credentials."
        ),
    )
