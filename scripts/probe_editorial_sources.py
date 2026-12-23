"""Read public publisher discovery metadata and sample open-image catalog APIs."""
from concurrent.futures import ThreadPoolExecutor
from html.parser import HTMLParser
import json
import re
from urllib.parse import urlencode, urljoin, urlsplit
from urllib.error import HTTPError
from urllib.request import HTTPRedirectHandler, Request, build_opener
from urllib.robotparser import RobotFileParser
import xml.etree.ElementTree as ET

AGENT = 'TheScrollReader/5.0 (read-only editorial validation)'
PUBLISHERS = {
    'Detik': ('https://news.detik.com/', 'https://news.detik.com/rss'),
    'Kompas': ('https://www.kompas.com/',),
    "Harper's Bazaar": ('https://www.harpersbazaar.com/',),
    "Harper's Bazaar Indonesia": ('https://harpersbazaar.co.id/',),
    'Casa Indonesia': ('https://casaindonesia.com/',),
    'Ikatan Arsitek Indonesia': ('https://iai.or.id/',),
    'Tempo': ('https://www.tempo.co/',),
    'Tirto': ('https://tirto.id/',),
    'Katadata': ('https://katadata.co.id/',),
    'AP': ('https://apnews.com/',),
    'Reuters': ('https://www.reuters.com/',),
    'CNA': ('https://www.channelnewsasia.com/',),
    'ArchDaily': ('https://www.archdaily.com/',),
    'Core77': ('https://www.core77.com/',),
    'Creative Review': ('https://www.creativereview.co.uk/',),
    'Vogue': ('https://www.vogue.com/',),
    'Dazed': ('https://www.dazeddigital.com/',),
    'Hypebeast': ('https://hypebeast.com/',),
    'Atlas Obscura': ('https://www.atlasobscura.com/',),
    'The Conversation': ('https://theconversation.com/',),
    'Resident Advisor': ('https://ra.co/',),
    'Bandcamp Daily': ('https://daily.bandcamp.com/',),
    'Campaign': ('https://www.campaignlive.com/',),
    'Marketing Interactive': ('https://www.marketing-interactive.com/',),
    'Ads of the World': ('https://www.adsoftheworld.com/',),
}


class SameHostRedirect(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        old, new = urlsplit(req.full_url), urlsplit(newurl)
        if (new.scheme == 'https' and not new.username and not new.password
                and new.port in (None, 443)
                and old.hostname.removeprefix('www.') == (new.hostname or '').removeprefix('www.')):
            return super().redirect_request(req, fp, code, msg, headers, newurl)
        return None


def fetch(url):
    opener = build_opener(SameHostRedirect())
    request = Request(url, headers={'User-Agent': AGENT})
    with opener.open(request, timeout=8) as response:
        data = response.read(1_000_001)
        if len(data) > 1_000_000:
            raise ValueError('Response exceeds the 1 MB validation limit')
        return response.geturl(), response.headers.get_content_type(), data


class FeedLinks(HTMLParser):
    def __init__(self):
        super().__init__()
        self.links = []
        self.article_links = []

    def handle_starttag(self, tag, attrs):
        values = dict(attrs)
        if tag == 'a' and values.get('href'):
            self.article_links.append(values['href'])
        if tag != 'link':
            return
        if ('alternate' in (values.get('rel') or '').lower().split()
                and values.get('type') in ('application/rss+xml', 'application/atom+xml')
                and values.get('href')):
            self.links.append(values['href'])


def permitted(url):
    origin = urlsplit(url)
    robots_url = f'{origin.scheme}://{origin.netloc}/robots.txt'
    try:
        _, _, data = fetch(robots_url)
    except HTTPError as error:
        if error.code in (404, 410):
            return True
        raise
    robots = RobotFileParser()
    robots.parse(data.decode('utf-8', 'replace').splitlines())
    return robots.can_fetch('TheScrollReader', url)


ERRORS = (OSError, ValueError, ET.ParseError)


def check_feed(url):
    if not permitted(url):
        return {'url': url, 'status': 'robots disallowed'}
    final, content_type, body = fetch(url)
    root = ET.fromstring(body)
    entries = root.findall('./channel/item') or root.findall('{http://www.w3.org/2005/Atom}entry')
    return {'url': url, 'final_url': final, 'content_type': content_type,
            'status': 'working feed' if entries else 'no RSS/Atom entries found', 'entries': len(entries)}


def article_discovery(home, links):
    candidates = []
    for link in links:
        url = urljoin(home, link)
        parsed = urlsplit(url)
        if (parsed.scheme == 'https' and parsed.hostname == urlsplit(home).hostname
                and parsed.port in (None, 443) and not parsed.username and not parsed.password
                and re.search(r'/(?:read|detail|artikel|article|fashion|design|arsitektur|berita|news)/', parsed.path, re.I)
                and len(parsed.path.strip('/').split('/')[-1]) >= 18 and url not in candidates):
            candidates.append(url)
    attempts = []
    for url in candidates[:2]:
        try:
            if not permitted(url):
                status = 'robots disallowed'
            else:
                _, kind, body = fetch(url)
                status = ('article metadata reachable' if kind == 'text/html' and re.search(
                    rb'NewsArticle|BlogPosting|"@type"\s*:\s*"Article"|property=["\']og:type["\']\s+content=["\']article', body, re.I
                ) else f'{kind} reachable; article metadata not confirmed')
        except ERRORS as error:
            status = str(error)
        attempts.append({'url': url, 'status': status})
    return {'links_found': len(candidates), 'attempts': attempts,
            'status': 'bounded homepage link sampling' if attempts else 'no article-like link matched'}


def probe_publisher(item):
    name, (home, *known_feeds) = item
    result = {'publisher': name, 'homepage': home, 'feeds': []}
    urls = list(known_feeds)
    try:
        if not permitted(home):
            result['homepage_status'] = 'robots disallowed'
        else:
            final, content_type, body = fetch(home)
            result.update(homepage_status='reachable', homepage_final_url=final, homepage_content_type=content_type)
            if content_type == 'text/html':
                parser = FeedLinks()
                parser.feed(body.decode('utf-8', 'replace'))
                if name in tuple(PUBLISHERS)[:6]:
                    result['public_article_discovery'] = article_discovery(final, parser.article_links)
                for link in parser.links:
                    candidate = urljoin(final, link)
                    address = urlsplit(candidate)
                    if (address.scheme == 'https' and address.hostname == urlsplit(final).hostname
                            and address.port in (None, 443) and not address.username and not address.password):
                        urls.append(candidate)
    except ERRORS as error:
        result['homepage_status'] = str(error)
    for url in list(dict.fromkeys(urls))[:2]:
        try:
            result['feeds'].append(check_feed(url))
        except ERRORS as error:
            result['feeds'].append({'url': url, 'status': str(error)})
    if not result['feeds']:
        result['feed_status'] = 'untested: no same-host feed declaration found or homepage unavailable'
    return result


def catalog_result(name, url):
    try:
        final, _, payload = fetch(url)
        data = json.loads(payload)
        if name == 'Openverse':
            records = [{key: record.get(key) for key in
                        ('title', 'creator', 'license', 'license_version', 'foreign_landing_url', 'url')}
                       for record in data.get('results', [])]
        elif name == 'NASA Image and Video Library':
            records = [{'title': item['data'][0].get('title'), 'id': item['data'][0].get('nasa_id'),
                        'asset_record': item.get('href')}
                       for item in data.get('collection', {}).get('items', [])[:3] if item.get('data')]
        else:
            records = [{key: data.get(key) for key in ('title', 'isPublicDomain', 'primaryImageSmall', 'objectURL')}]
        return {'catalog': name, 'url': final, 'status': 'reachable', 'sample_records': records}
    except (OSError, ValueError, TypeError) as error:
        return {'catalog': name, 'url': url, 'status': str(error)}


def main():
    endpoints = {
        'Openverse': 'https://api.openverse.org/v1/images/?' + urlencode({'q': 'Jakarta architecture', 'page_size': 3}),
        'NASA Image and Video Library': 'https://images-api.nasa.gov/search?' + urlencode({
            'q': 'James Webb Space Telescope', 'media_type': 'image', 'page_size': 3}),
        'Met Open Access': 'https://collectionapi.metmuseum.org/public/collection/v1/objects/436535',
    }
    with ThreadPoolExecutor(max_workers=10) as pool:
        publishers = list(pool.map(probe_publisher, PUBLISHERS.items()))
        catalogs = list(pool.map(lambda item: catalog_result(*item), endpoints.items()))
    print(json.dumps({
        'publishers': publishers, 'image_catalogs': catalogs,
        'scope': 'One bounded public probe per route. Reachability is not republication permission or evidence of image relevance.',
    }, indent=2, ensure_ascii=False))


if __name__ == '__main__':
    main()
