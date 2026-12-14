from dataclasses import dataclass
from urllib.parse import unquote, urlsplit, urlunsplit


@dataclass(frozen=True)
class Feed:
    key: str
    title: str
    path: str
    item_path: str
    articles: bool = True

    @property
    def url(self):
        return 'https://www.arista.com' + self.path


FEEDS = (
    Feed('security', 'Security Advisories', '/en/support/advisories-notices/security-advisory-rss',
         '/en/support/advisories-notices/security-advisory/'),
    Feed('field', 'Field Notices', '/en/support/advisories-notices/field-notice-rss',
         '/en/support/advisories-notices/field-notice/'),
    Feed('sale', 'End of Sale', '/en/support/advisories-notices/end-of-sale-rss',
         '/en/support/advisories-notices/end-of-sale/'),
    Feed('support', 'End of Software Support', '/en/support/advisories-notices/end-of-support-rss',
         '/en/support/advisories-notices/end-of-support/'),
    Feed('releases', 'Software Release', '/en/support/release-notes',
         '/support/releasenotes/', False),
    Feed('webinars', 'Webinars', '/en/company/news/webinars-rss', '/en/', False),
)


class SourceError(ValueError):
    """A bounded diagnostic safe to put in evidence (never raw responses)."""


def official_url(value):
    """Only public, credential-free official HTTPS links are fetched or exported."""
    try:
        u = urlsplit(value.strip())
        decoded = unquote(value)
        if (u.scheme != 'https' or u.hostname not in ('www.arista.com', 'arista.com')
                or u.username or u.password or u.port not in (None, 443)
                or any(ord(c) < 33 for c in decoded) or '\\' in decoded
                or '%' in u.netloc or '..' in unquote(u.path).split('/')):
            raise ValueError
        return urlunsplit(('https', 'www.arista.com', u.path, u.query, ''))
    except (ValueError, AttributeError):
        raise SourceError('invalid official HTTPS URL') from None


def item_url(value, feed):
    url = official_url(value)
    path = urlsplit(url).path
    if not path.startswith(feed.item_path) or path == feed.item_path:
        raise SourceError('item URL outside expected category')
    if feed.key == 'releases' and not path.lower().endswith('.pdf'):
        raise SourceError('release link is not an official release PDF')
    return url
