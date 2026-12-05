#!/usr/bin/env python3
"""THE SCROLL V5: hot news + evergreen features + publisher article images.
No AI API, social login, or paid services. Source-linked publisher previews and images.
Candidate feeds are best-effort: unavailable/invalid feeds are skipped.
"""
from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime, timedelta, timezone
from email.utils import parsedate_to_datetime
from html import unescape
from html.parser import HTMLParser
from pathlib import Path
from urllib.parse import urlparse, urlsplit, urlunsplit, parse_qsl, urlencode, urljoin, unquote, quote
from urllib.error import HTTPError
from urllib.robotparser import RobotFileParser
from threading import Lock
from urllib.request import HTTPRedirectHandler, Request, build_opener, urlopen
from zoneinfo import ZoneInfo
from time import sleep
from collections import Counter
from itertools import chain
import argparse
import hashlib
import json
import re
import sys
import os
from tempfile import NamedTemporaryFile

from editorial_policy import allocation, load_policy
from source_registry import ARCHIVES, ARTICLE_PAGES, FEEDS
from image_discovery import NASA_RIGHTS, catalog_images
import xml.etree.ElementTree as ET

OUT = Path(__file__).resolve().with_name('news.json')
NOW = datetime.now(timezone.utc)
LOCAL = ZoneInfo('Asia/Jakarta')
ARCHIVE_PER_PAGE = 18
ATOM = '{http://www.w3.org/2005/Atom}'
MEDIA = '{http://search.yahoo.com/mrss/}'
DC = '{http://purl.org/dc/elements/1.1/}'
CONTENT = '{http://purl.org/rss/1.0/modules/content/}'

class FeedHTML(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.parts=[]; self.links=[]; self.images=[]; self.skip=0
    def handle_starttag(self,tag,attrs):
        a=dict(attrs)
        if tag in ('script','style'): self.skip+=1
        if tag=='a' and a.get('href'): self.links.append(a['href'])
        if tag=='img' and a.get('src'): self.images.append((a['src'],a.get('alt','')))
    def handle_endtag(self,tag):
        if tag in ('script','style') and self.skip: self.skip-=1
    def handle_data(self,data):
        if not self.skip: self.parts.append(data)

def parse_html(value):
    p=FeedHTML()
    try: p.feed(unescape(value or ''))
    except Exception: pass
    return p

def plain(value):
    return re.sub(r'\s+',' ',unescape(' '.join(parse_html(value).parts))).strip()

def text_at(node,*paths):
    for path in paths:
        el=node.find(path)
        if el is not None and el.text and el.text.strip(): return el.text.strip()
    return ''

def https(url):
    try:
        p=urlparse(url)
        return p.scheme=='https' and bool(p.hostname) and not p.username and not p.password
    except (ValueError,TypeError): return False

def canonical(url):
    try:
        p=urlsplit(url)
        q=[(k,v) for k,v in parse_qsl(p.query,keep_blank_values=True) if not k.lower().startswith('utm_') and k.lower() not in ('fbclid','gclid','mc_cid','mc_eid')]
        return urlunsplit((p.scheme,p.netloc.lower(),p.path.rstrip('/'),urlencode(sorted(q)),''))
    except ValueError: return url

def date_parse(raw):
    try: dt=parsedate_to_datetime(raw)
    except (ValueError,TypeError,IndexError):
        try: dt=datetime.fromisoformat(raw.replace('Z','+00:00'))
        except (ValueError,TypeError,AttributeError): return None
    if not dt: return None
    if dt.tzinfo is None: dt=dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc)

def hits(text,terms):
    return sum(bool(re.search(r'(?<!\w)'+re.escape(t)+r'(?!\w)',text,re.I)) for t in terms)

def social_links(html):
    # Preserve only links explicitly supplied in publisher material; no scraping.
    out=[]; seen=set()
    for url in parse_html(html).links:
        if not https(url): continue
        p=urlsplit(url); host=(p.hostname or '').lower().removeprefix('www.')
        if ((host in ('instagram.com',) and re.match(r'^/(p|reel|tv)/[^/]+',p.path)) or
            (host in ('x.com','twitter.com') and re.search(r'/status/\d+',p.path)) or
            (host in ('youtube.com','youtu.be') and (host=='youtu.be' or p.path.startswith(('/watch','/shorts/')))) or
            (host=='reddit.com' and '/comments/' in p.path)):
            u=canonical(url)
            if u not in seen: seen.add(u); out.append(u)
    return out[:4]

def image_refs(item,publisher,link):
    candidates=[]
    for el in item.iter():
        if el.tag in (MEDIA+'thumbnail',MEDIA+'content','enclosure'):
            typ=el.get('type','').lower(); medium=el.get('medium','').lower()
            if typ and not typ.startswith('image/'): continue
            if medium and medium!='image': continue
            if el.tag=='enclosure' and not typ.startswith('image/'): continue
            u=el.get('url','')
            if https(u): candidates.append((u,text_at(el,MEDIA+'credit') or publisher))
        elif el.tag==ATOM+'link' and el.get('rel')=='enclosure' and el.get('type','').startswith('image/') and https(el.get('href','')):
            candidates.append((el.get('href'),publisher))
    out=[]; seen=set()
    for u,credit in candidates:
        # Many feeds list the same image in different resolutions.
        key=urlsplit(u).netloc+re.sub(r'/\d{2,4}(?=/)','/{size}',urlsplit(u).path)
        if key in seen: continue
        seen.add(key)
        out.append({'url':u,'caption':'Publisher-supplied feed image; see the source for its original context.','credit':credit,'credit_url':link,'kind':'feed'})
    return out

# V4: article-level image discovery, only from the original publisher's
# public feed / article metadata and editorial image containers.
IMAGE_AGENT = 'TheScrollReader/4.0 (+personal RSS reader)'
IMAGE_BAD = re.compile(r'(?:^|[\W_])(?:logo|favicon|avatar|sprite|placeholder|spacer|pixel|tracking|gravatar|newsletter|advertisement|sponsor-logo|social-icon|icon|badge|default-share|default-social)(?:$|[\W_])', re.I)
BLOCK_SCOPE = re.compile(r'(?:^|[\s_-])(?:related|recommended|recommendations|trending|sidebar|footer|newsletter|advertisement|advertising|advert|ads|comments|author-bio|masthead|navigation|promo|cookie|recirculation|more-stories|read-more)(?:$|[\s_-])',re.I)
BODY_SCOPE = re.compile(r'(?:article|entry|post|story)[\s_-]*(?:body|content|gallery|text|main|image|media|figure)|articlebody|articlecontent|storybody|entrycontent|postcontent|wp-block-gallery|wp-block-image',re.I)
VOID_TAGS = set('area base br col embed hr img input link meta param source track wbr'.split())

def image_url(raw, base):
    if not isinstance(raw,str) or not raw.strip(): return ''
    try: u=urljoin(base,unescape(raw.strip()))
    except (ValueError,TypeError): return ''
    if not https(u): return ''
    p=urlsplit(u)
    if p.path.lower().endswith(('.svg','.gif','.ico','.mp4','.webm','.pdf')): return ''
    if IMAGE_BAD.search(unquote(p.path)): return ''
    return u.split('#',1)[0]

def image_key(url):
    p=urlsplit(url)
    path=unquote(p.path).lower()
    # WordPress generated thumbnails, Guardian/BBC dimensions, common CDN crops.
    path=re.sub(r'-\d{2,5}x\d{2,5}(?=\.[a-z0-9]+$)','',path)
    path=re.sub(r'/(?:\d{2,5}x\d{2,5}|\d{2,4})(?=/)','/{size}',path)
    path=re.sub(r'/(?:w|h|c|q|f|dpr)_[^/]+(?=/)','',path)
    path=re.sub(r'/\d+:\d+/','/',path)
    # Ignore resizing/format/quality parameters, retain identifying parameters.
    resize={'w','h','width','height','size','resize','crop','fit','quality','q','format','fm','auto','dpr','rect','s','ixlib','v','f','aspect','ar','orient','trim'}
    q=[(k,v) for k,v in parse_qsl(p.query,keep_blank_values=True) if k.lower() not in resize and not k.lower().startswith('utm_')]
    return (p.netloc.lower(),path,urlencode(sorted(q)))

def make_image(u,publisher,link,caption='',credit=''):
    caption = plain(caption)[:280]
    return {
        'url': u, 'caption': caption or 'Image from the original publisher’s article.',
        'credit': plain(credit)[:160], 'credit_url': link, 'source_page_url': link,
        'publisher': publisher, 'kind': 'feed',
    }

def best_srcset(raw,base):
    options=[]
    for candidate in (raw or '').split(','):
        bits=candidate.strip().split()
        if not bits: continue
        u=image_url(bits[0],base)
        if not u: continue
        try:
            suffix=bits[1] if len(bits)>1 else '1000w'
            weight=float(suffix[:-1])*(1000 if suffix.endswith('x') else 1)
        except (ValueError,IndexError): weight=1000
        options.append((weight,u))
    if not options: return ''
    # Prefer high-res images but avoid huge 4K originals when a useful size exists.
    options.sort(key=lambda x:(x[0]>=900, -abs(x[0]-1500)),reverse=True)
    return options[0][1]

class ArticleImages(HTMLParser):
    def __init__(self,base,publisher,feed_fragment=False):
        super().__init__(convert_charrefs=True)
        self.base=base; self.publisher=publisher; self.fragment=feed_fragment
        self.stack=[]; self.hero=[]; self.body=[]; self.jsonld=[]; self.capture=None
        self.figures=[]
        self.description = ''
        self.references = {}
        self.commons_files = {}
        self.restricted = False
        self.subjects = []
        self.headings = []
        self.heading = None
        self.headline = ''
        self.published = ''
    def handle_starttag(self,tag,attrs):
        a=dict(attrs); mark=' '.join([a.get('class') or '',a.get('id') or '',a.get('role') or ''])
        parent=self.stack[-1] if self.stack else ('',self.fragment,False,False)
        blocked=parent[2] or tag in ('aside','nav','footer','header','noscript') or bool(BLOCK_SCOPE.search(mark))
        inside=parent[1] or tag=='article' or bool(BODY_SCOPE.search(mark))
        main=parent[3] or tag=='main' or a.get('role')=='main'
        if tag not in VOID_TAGS: self.stack.append((tag,inside,blocked,main))
        if tag=='script' and (a.get('type') or '').lower()=='application/ld+json': self.capture=[]
        if tag in ('h2', 'h3') and inside and not blocked:
            self.heading = []
        if tag == 'a' and inside and not blocked:
            href = urljoin(self.base, a.get('href') or '')
            if https(href):
                host = urlsplit(href).hostname
                if host == 'commons.wikimedia.org' and urlsplit(href).path.startswith('/wiki/File:'):
                    title = unquote(urlsplit(href).path.removeprefix('/wiki/'))
                    self.commons_files.setdefault(title, href)
                if host == 'doi.org' or host.endswith(('.gov', '.go.id', '.edu', '.ac.id')):
                    self.references.setdefault(canonical(href), host)
        if tag=='meta':
            key=(a.get('property') or a.get('name') or a.get('itemprop') or '').lower()
            if key == 'og:title' and not self.headline:
                self.headline = plain(a.get('content'))
            if key in ('article:published_time', 'datepublished') and not self.published:
                self.published = a.get('content') or ''
            if key in ('description', 'og:description') and not self.description:
                self.description = plain(a.get('content'))[:450]
            if key in ('isaccessibleforfree', 'article:content_tier') and (a.get('content') or '').lower() in ('false', 'locked', 'paid'):
                self.restricted = True
            if key in ('og:image','og:image:url','og:image:secure_url','twitter:image','twitter:image:src'):
                u=image_url(a.get('content'),self.base)
                if u: self.hero.append(make_image(u,self.publisher,self.base))
            elif key in ('og:image:alt','twitter:image:alt') and self.hero and a.get('content'):
                self.hero[-1]['caption']=plain(a['content'])[:280]
        if tag=='figure' and not blocked and (inside or main): self.figures.append({'images':[],'caption':[],'capturing':False})
        if tag=='figcaption' and self.figures: self.figures[-1]['capturing']=True
        if tag not in ('img','source') or blocked or not (inside or (main and self.figures)): return
        if tag=='source' and not any(s[0]=='picture' for s in self.stack): return
        alt=a.get('alt') or a.get('title') or ''
        if IMAGE_BAD.search(mark+' '+alt): return
        for k,minimum in [('width',240),('height',130)]:
            dim=re.fullmatch(r'\s*(\d+)(?:px)?\s*',a.get(k) or '')
            if dim and 0<int(dim.group(1))<minimum: return
        u=''
        for attr in ('data-srcset','data-lazy-srcset','srcset'):
            u=best_srcset(a.get(attr),self.base)
            if u: break
        if not u:
            for attr in ('data-full-src','data-original','data-lazy-src','data-src','data-image','src'):
                u=image_url(a.get(attr),self.base)
                if u: break
        if not u: return
        img=make_image(u,self.publisher,self.base,alt)
        if alt: img['alt'] = plain(alt)
        if self.figures: self.figures[-1]['images'].append(img)
        else: self.body.append(img)
    def handle_startendtag(self,tag,attrs):
        self.handle_starttag(tag,attrs)
        if tag not in VOID_TAGS: self.handle_endtag(tag)
    def handle_data(self,data):
        if self.capture is not None: self.capture.append(data)
        if self.heading is not None:
            self.heading.append(data)
        if self.figures and self.figures[-1]['capturing']: self.figures[-1]['caption'].append(data)
    def handle_endtag(self,tag):
        if tag in ('h2', 'h3') and self.heading is not None:
            heading = plain(' '.join(self.heading))
            if 12 <= len(heading) <= 100 and len(self.headings) < 3:
                self.headings.append(heading)
            self.heading = None
        if tag=='script' and self.capture is not None:
            try: self.jsonld.append(json.loads(''.join(self.capture)))
            except (ValueError,TypeError): pass
            self.capture=None
        if tag=='figcaption' and self.figures: self.figures[-1]['capturing']=False
        if tag=='figure' and self.figures:
            f=self.figures.pop(); caption=plain(' '.join(f['caption']))[:280]
            for im in f['images']:
                if caption: im['caption']=caption
                self.body.append(im)
        for i in range(len(self.stack)-1,-1,-1):
            if self.stack[i][0]==tag:
                del self.stack[i:]; break
    def structured(self):
        result=[]
        def walk(value):
            if isinstance(value,list):
                for v in value: walk(v)
            elif isinstance(value,dict):
                types=value.get('@type',[]); types=[types] if isinstance(types,str) else types
                if isinstance(types,list) and any(t in ('Article','NewsArticle','BlogPosting','ReportageNewsArticle','AnalysisNewsArticle','ReviewNewsArticle','TechArticle','CreativeWork') for t in types):
                    if value.get('isAccessibleForFree') in (False, 'false'):
                        self.restricted = True
                    if not self.headline and isinstance(value.get('headline'), str):
                        self.headline = plain(value['headline'])
                    if not self.published and isinstance(value.get('datePublished'), str):
                        self.published = value['datePublished']
                    if not self.description and isinstance(value.get('description'), str):
                        self.description = plain(value['description'])[:450]
                    topics = value.get('about', [])
                    for topic in topics if isinstance(topics, list) else [topics]:
                        if not isinstance(topic, dict):
                            continue
                        kind = topic.get('@type')
                        name = topic.get('name')
                        if (kind in ('Person', 'Organization', 'Place', 'CreativeWork', 'VisualArtwork',
                                     'Museum', 'LandmarksOrHistoricalBuildings', 'Building')
                                and isinstance(name, str) and 5 <= len(name) <= 80):
                            self.subjects.append(name)
                    cited = value.get('citation', [])
                    for citation in cited if isinstance(cited, list) else [cited]:
                        reference = citation.get('url') if isinstance(citation, dict) else citation
                        if isinstance(reference, str) and https(reference):
                            title = citation.get('name') if isinstance(citation, dict) else ''
                            self.references.setdefault(canonical(reference), title or urlsplit(reference).hostname)
                    imgs=value.get('image',[]); imgs=imgs if isinstance(imgs,list) else [imgs]
                    for pic in imgs:
                        raw=pic.get('contentUrl') or pic.get('url') if isinstance(pic,dict) else pic
                        u=image_url(raw,self.base)
                        if u:
                            caption=pic.get('caption','') if isinstance(pic,dict) else ''
                            credit=pic.get('creditText','') if isinstance(pic,dict) else ''
                            image = make_image(u, self.publisher, self.base,
                                               caption if isinstance(caption, str) else '',
                                               credit if isinstance(credit, str) else '')
                            if isinstance(pic, dict):
                                for key, field in (('license', 'license_url'),
                                                   ('acquireLicensePage', 'licensing_page_url')):
                                    if https(pic.get(key, '')):
                                        image[field] = pic[key]
                                creator = pic.get('creator')
                                if isinstance(creator, dict) and isinstance(creator.get('name'), str):
                                    image['creator'] = plain(creator['name'])
                            result.append(image)
                # Restrict traversal to top-level graph/article entries, not unrelated recommendations.
                for k in ('@graph','mainEntity','mainEntityOfPage'):
                    if isinstance(value.get(k),(dict,list)): walk(value[k])
        for v in self.jsonld: walk(v)
        return result
    def candidates(self):
        # Metadata hero then editorial body, then structured variants. No sidebar pictures.
        return self.hero+self.body+self.structured()

def merge_images(*groups, limit):
    seen={}; result=[]
    for group in groups:
        for im in group or []:
            if not isinstance(im,dict): continue
            raw=im.get('url',''); u=image_url(raw,im.get('credit_url',''))
            if not u: continue
            key=image_key(u)
            if key in seen:
                for field, value in im.items():
                    if field != 'url' and value and not seen[key].get(field):
                        seen[key][field] = value
            elif len(result) < limit:
                entry = dict(im, url=u)
                seen[key] = entry
                result.append(entry)
    return result

# Respect robots.txt for article-page collection. No login/paywall bypass,
# JS rendering, image search scraping, or access to arbitrary social accounts.
_robots_cache={}; _robots_lock=Lock()
def page_allowed(url):
    p=urlsplit(url); origin=f'{p.scheme}://{p.netloc}'
    with _robots_lock:
        if origin in _robots_cache: rules=_robots_cache[origin]
        else:
            rules=None
            try:
                request=Request(origin+'/robots.txt',headers={'User-Agent':IMAGE_AGENT,'Accept':'text/plain'})
                with public_request(request, timeout=5) as res:
                    body=res.read(200_001)
                    if len(body)<=200_000:
                        rules=RobotFileParser(); rules.parse(body.decode('utf-8','replace').splitlines())
            except HTTPError as e:
                if e.code in (404,410): rules=True
            except Exception: pass
            _robots_cache[origin]=rules
    return rules is True or (rules is not None and rules.can_fetch('TheScrollReader',url))

class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


public_request = build_opener(NoRedirect()).open


def host_name(url):
    return (urlsplit(url).hostname or '').removeprefix('www.')


ARTICLE_HOSTS = {host_name(spec[3]) for spec in FEEDS + ARCHIVES + ARTICLE_PAGES} | {
    'bbc.com', 'bbc.co.uk', 'itsnicethat.com', 'arstechnica.com',
}
MEDIA_HOSTS = {'upload.wikimedia.org', 'images-assets.nasa.gov', 'science.nasa.gov', 'images.metmuseum.org'}
DISPLAY_TYPES = {'image/jpeg', 'image/png', 'image/webp', 'image/avif'}


def display_license(image):
    license_url = image.get('license_url', '')
    if image.get('permission') == 'nasa_media_guidelines':
        return (license_url == NASA_RIGHTS and host_name(image['url']) == 'images-assets.nasa.gov'
                and host_name(image.get('source_page_url', '')) == 'images.nasa.gov'
                and bool(image.get('creator')))
    if not https(license_url) or urlsplit(license_url).hostname != 'creativecommons.org':
        return False
    path = urlsplit(license_url).path
    if re.fullmatch(r'/publicdomain/(?:zero|mark)/1\.0(?:/|/deed\.[a-z-]+)?', path):
        return True
    return bool(
        re.fullmatch(r'/licenses/by(?:-sa)?/[1-4]\.[05](?:/|/deed\.[a-z-]+)?', path)
        and (image.get('creator') or image.get('credit'))
    )


def image_available(image):
    if not display_license(image):
        return False
    url = image['url']
    if host_name(url) not in ARTICLE_HOSTS | MEDIA_HOSTS:
        return False
    try:
        request = Request(url, method='HEAD', headers={'User-Agent': IMAGE_AGENT})
        with public_request(request, timeout=6) as response:
            if response.status != 200 or response.headers.get_content_type() not in DISPLAY_TYPES:
                return False
    except HTTPError as error:
        if error.code not in (405, 501):
            print(f'IMAGE HTTP FAIL {url}: {error}', flush=True)
            return False
    except OSError as error:
        print(f'IMAGE HTTP FAIL {url}: {error}', flush=True)
        return False

    # A successful HEAD can still mask a GET hotlink denial. Check a small
    # byte range, or read only the prefix if the server ignores Range.
    if not page_allowed(url):
        return False
    try:
        request = Request(url, headers={'User-Agent': IMAGE_AGENT, 'Range': 'bytes=0-31'})
        with public_request(request, timeout=6) as response:
            if response.status not in (200, 206) or response.headers.get_content_type() not in DISPLAY_TYPES:
                return False
            sample = response.read(32)
            return (sample.startswith((b'\xff\xd8\xff', b'\x89PNG\r\n\x1a\n'))
                    or (sample.startswith(b'RIFF') and sample[8:12] == b'WEBP')
                    or (sample[4:8] == b'ftyp' and sample[8:12] in (b'avif', b'avis')))
    except OSError as error:
        print(f'IMAGE GET FAIL {url}: {error}', flush=True)
        return False


def parse_article_page(url, publisher):
    if not https(url) or host_name(url) not in ARTICLE_HOSTS:
        raise ValueError('article host outside the discovery registry')
    if not page_allowed(url):
        raise ValueError('robots policy unavailable or disallowed')
    request = Request(url, headers={'User-Agent': IMAGE_AGENT, 'Accept': 'text/html,application/xhtml+xml'})
    with public_request(request, timeout=10) as response:
        if response.headers.get_content_type() not in ('text/html', 'application/xhtml+xml'):
            raise ValueError('article response was not HTML')
        html = response.read(3_000_001)
        if len(html) > 3_000_000:
            raise ValueError('oversized article response')
        html = html.decode(response.headers.get_content_charset() or 'utf-8', 'replace')
    parser = ArticleImages(url, publisher)
    parser.feed(html)
    parser.close()
    images = parser.candidates()
    if parser.restricted:
        raise ValueError('publisher marks this article as restricted')
    return parser, images


def article_page(url, publisher):
    parser, images = parse_article_page(url, publisher)
    return parser.description, parser.references, images, parser.commons_files, parser.headings, parser.subjects


def homepage_read(spec, policy):
    lane, category, publisher, home, affinity = spec
    try:
        if not page_allowed(home):
            raise ValueError('robots policy unavailable or disallowed')
        with public_request(Request(home, headers={'User-Agent': IMAGE_AGENT}), timeout=8) as response:
            if response.headers.get_content_type() != 'text/html':
                raise ValueError('landing page did not return HTML')
            body = response.read(1_000_001)
            if len(body) > 1_000_000:
                raise ValueError('oversized landing page response')
        links = {}
        for raw in parse_html(body.decode('utf-8', 'replace')).links:
            link = canonical(urljoin(home, raw))
            address = urlsplit(link)
            if (https(link) and address.port in (None, 443) and address.hostname == urlsplit(home).hostname
                    and re.search(r'/(?:read|detail|artikel|article|fashion|design|arsitektur|berita|news)/', address.path, re.I)
                    and len(address.path.strip('/').split('/')[-1]) >= 18):
                links[link] = None
    except (OSError, ValueError) as error:
        print(f'PAGE FAIL {publisher} [{category}] {home}: {error}', flush=True)
        return []
    stories = []
    for link in list(links)[:8]:
        sleep(.3)
        try:
            parser, images = parse_article_page(link, publisher)
            stamp = date_parse(parser.published)
            if not (stamp and parser.headline and parser.description):
                continue
            age = (NOW - stamp).total_seconds() / 3600
            if not -2 <= age <= policy['maximum_years'] * 366 * 24:
                continue
            stories.append(dict(
                lane=lane, category=category, publisher=publisher, affinity=affinity,
                title=parser.headline, lede=parser.description, link=link, date=stamp,
                images=images, social=[], source_type='publisher page',
                research=(parser.description, parser.references, [], parser.commons_files,
                          parser.headings, parser.subjects),
            ))
        except (OSError, ValueError, LookupError, AttributeError, TypeError) as error:
            print(f'PAGE ARTICLE SKIP {publisher} {link}: {error}', flush=True)
    print(f'PAGE OK {publisher} [{category}] {home}: {len(stories)} dated candidates from {min(8, len(links))} links', flush=True)
    return stories


def commons_images(files):
    if not files:
        return []
    query = urlencode({
        'action': 'query', 'format': 'json', 'prop': 'imageinfo',
        'iiprop': 'url|mime|extmetadata', 'iiurlwidth': '1200', 'titles': '|'.join(list(files)[:7]),
    })
    try:
        request = Request('https://commons.wikimedia.org/w/api.php?' + query,
                          headers={'User-Agent': IMAGE_AGENT, 'Accept': 'application/json'})
        with public_request(request, timeout=8) as response:
            payload = response.read(500_001)
        if len(payload) > 500_000:
            raise ValueError('oversized Commons response')
        results = []
        for page in json.loads(payload).get('query', {}).get('pages', {}).values():
            for image in page.get('imageinfo', []):
                url = image.get('thumburl') or image.get('url')
                if not https(url) or urlsplit(url).hostname != 'upload.wikimedia.org':
                    continue
                metadata = image.get('extmetadata', {})
                artist = plain(metadata.get('Artist', {}).get('value'))
                page_url = image.get('descriptionurl')
                if not https(page_url) or urlsplit(page_url).hostname != 'commons.wikimedia.org':
                    continue
                results.append(dict(
                    make_image(url, 'Wikimedia Commons', page_url,
                               plain(metadata.get('ImageDescription', {}).get('value')), artist),
                    license_url=metadata.get('LicenseUrl', {}).get('value', ''),
                ))
        return results
    except (OSError, ValueError, TypeError, AttributeError) as error:
        print(f'COMMONS SKIP: {error}', flush=True)
        return []


def fetch_cited_study(references):
    for link in references:
        if host_name(link) != 'doi.org':
            continue
        doi = unquote(urlsplit(link).path.lstrip('/'))
        if not re.fullmatch(r'10\.\d{4,9}/[^\s]{1,160}', doi):
            continue
        try:
            url = 'https://api.crossref.org/works/' + quote(doi, safe='/')
            with public_request(Request(url, headers={'User-Agent': IMAGE_AGENT}), timeout=6) as response:
                payload = response.read(300_001)
            if len(payload) > 300_000:
                return None
            record = json.loads(payload)['message']
            if record.get('DOI', '').casefold() != doi.casefold():
                return None
            title = plain((record.get('title') or [''])[0])
            venue = plain((record.get('container-title') or [''])[0])
            year = (record.get('published', {}).get('date-parts') or [[None]])[0][0]
            if title:
                return {'title': title[:240], 'venue': venue[:150], 'year': year, 'url': link}
        except (OSError, ValueError, KeyError, IndexError, TypeError):
            continue
    return None


def enrich_articles(items, limit):
    def research(item):
        link = item['link']
        images = item.get('images', [])
        references = {}
        description = ''
        accessed = False
        commons = {}
        headings, subjects = [], []
        try:
            description, references, original_images, commons, headings, subjects = (
                item.get('research') or article_page(link, item['publisher'])
            )
            images = original_images + images
            accessed = True
        except (OSError, ValueError, LookupError, AttributeError, TypeError) as error:
            print(f'ARTICLE SKIP {item["publisher"]} [{item["category"]}] {link}: {error}', flush=True)

        # Check distinct candidates before applying the display target. Unknown or
        # blocked images stay out of the gallery even when no replacement is found.
        gallery = []
        for image in merge_images(images, limit=limit * 3):
            if image_available(image):
                gallery.append(dict(image, display_allowed=True))
                if len(gallery) == limit:
                    break
        seen_assets = {image.get('asset_id') or image_key(image['url']) for image in gallery}
        searched = set()
        if len(gallery) < limit:
            linked = commons_images(commons) if commons else []
            for image in chain(linked, catalog_images(dict(item, subjects=subjects), public_request, plain)):
                key = image.get('asset_id') or image_key(image['url'])
                if key in seen_assets or image['url'] in searched:
                    continue
                searched.add(image['url'])
                if image_available(image):
                    gallery.append(dict(image, display_allowed=True))
                    seen_assets.add(key)
                    if len(gallery) == limit:
                        break
        print(f'ARTICLE {"OK" if accessed else "PREVIEW"} {item["publisher"]} [{item["category"]}] '
              f'{link}: description={bool(description)} citations={len(references)} images={len(gallery)}',
              flush=True)
        return {
            'page_accessed': accessed, 'page_description': description,
            'references': list(references.items())[:6], 'images': gallery,
            'page_headings': headings, 'document': fetch_cited_study(references),
        }

    with ThreadPoolExecutor(max_workers=6) as pool:
        futures = {pool.submit(research, item): item for item in items}
        for future in as_completed(futures):
            futures[future].update(future.result())


def feed_read(spec, policy):
    lane,category,publisher,url,affinity=spec
    try:
        req=Request(url,headers={'User-Agent':'Mozilla/5.0 (compatible; TheScrollReader/2.0; RSS reader)','Accept':'application/rss+xml,application/atom+xml,application/xml,text/xml;q=0.8'})
        with urlopen(req,timeout=14) as res: blob=res.read(2_000_001)
        if len(blob)>2_000_000: raise ValueError('oversized feed')
        root=ET.fromstring(blob)
    except Exception as e:
        print(f'FEED FAIL {publisher} [{category}] {url}: {e}',flush=True); return []
    entries=root.findall('./channel/item') or root.findall(ATOM+'entry')
    output=[]
    for item in entries[:70]:
        title=plain(text_at(item,'title',ATOM+'title'))
        desc=text_at(item,'description',ATOM+'summary',ATOM+'content',CONTENT+'encoded')
        content=text_at(item,CONTENT+'encoded',ATOM+'content') or desc
        preview=plain(desc)
        link=text_at(item,'link')
        if not link:
            for el in item.findall(ATOM+'link'):
                if el.get('rel','alternate')=='alternate': link=el.get('href',''); break
        published = date_parse(text_at(item, 'pubDate', DC+'date', ATOM+'published'))
        updated = date_parse(text_at(item, ATOM+'updated'))
        stamp = published or updated
        if not (title and https(link) and stamp): continue
        age=(NOW-stamp).total_seconds()/3600
        if age < -2 or age > policy['maximum_years'] * 366 * 24: continue
        if hits(title, policy['terms']['low_value']): continue
        # Do not republish full feed bodies. Preserve a source-linked excerpt.
        preview=preview if len(preview)<=450 else preview[:450].rsplit(' ',1)[0]+'…'
        fragment=ArticleImages(link,publisher,feed_fragment=True)
        try: fragment.feed(content); fragment.close()
        except Exception: pass
        images=merge_images(image_refs(item,publisher,link),fragment.candidates(), limit=policy['image_target'])
        output.append(dict(lane=lane,category=category,publisher=publisher,affinity=affinity,title=title,lede=preview,link=link,date=stamp,images=images,social=social_links(content+' '+desc),author=plain(text_at(item,DC+'creator',ATOM+'author/'+ATOM+'name','author')),source_type='publisher feed',
                           publication_known=bool(published), updated_at=updated.isoformat() if updated else None))
    print(f'FEED OK {publisher} [{category}] {url}: {len(output)} eligible items',flush=True)
    return output


def archive_windows(publisher, maximum_years):
    """Sample two rotating historical months within the policy window."""
    today=NOW.astimezone(LOCAL).date()
    salt=int(hashlib.sha256(publisher.encode()).hexdigest()[:8],16)
    months = maximum_years * 12
    offsets = {1 + (today.toordinal() + salt) % 12, 1 + (today.toordinal() + salt) % months}
    for offset in sorted(offsets):
        month_index=today.year*12+today.month-1-offset
        year,month=divmod(month_index,12)
        start=datetime(year,month+1,1,tzinfo=timezone.utc)
        ny,nm=divmod(month_index+1,12)
        end=datetime(ny,nm+1,1,tzinfo=timezone.utc)-timedelta(seconds=1)
        yield start,end

def get_json(url):
    req=Request(url,headers={'User-Agent':'Mozilla/5.0 (compatible; TheScrollReader/3.0; personal reader)','Accept':'application/json'})
    with urlopen(req,timeout=10) as res: blob=res.read(2_000_001)
    if len(blob)>2_000_000: raise ValueError('oversized archive response')
    return json.loads(blob)

def wp_rendered(post,key):
    value=post.get(key,{})
    return value.get('rendered','') if isinstance(value,dict) else ''

def archive_read(spec, policy):
    lane,category,publisher,base,affinity=spec
    results=[]
    for start,end in archive_windows(publisher, policy['maximum_years']):
        query=urlencode({'after':start.strftime('%Y-%m-%dT%H:%M:%S'),'before':end.strftime('%Y-%m-%dT%H:%M:%S'),'per_page':ARCHIVE_PER_PAGE,'orderby':'date','order':'desc','_fields':'date,date_gmt,link,title,excerpt,_links,_embedded','_embed':'wp:featuredmedia'})
        try:
            posts=get_json(base+'/wp-json/wp/v2/posts?'+query)
            if not isinstance(posts,list): raise ValueError('not a public posts list')
        except Exception as e:
            print(f'ARCHIVE FAIL {publisher} [{category}] {base}: {e}',flush=True)
            # WordPress archives sometimes expose dated RSS instead of REST.
            # Only accept entries genuinely published in the requested month.
            fallback=base+'/?'+urlencode({'m':start.strftime('%Y%m'),'feed':'rss2'})
            old=feed_read((lane,category,publisher,fallback,affinity), policy)
            results.extend(dict(x,archive=True) for x in old if start-timedelta(days=1)<=x['date']<=end+timedelta(days=1))
            continue
        for post in posts:
            if not isinstance(post,dict): continue
            title=plain(wp_rendered(post,'title'))
            desc=wp_rendered(post,'excerpt'); preview=plain(desc)
            link=post.get('link','')
            stamp=date_parse(post.get('date_gmt') or post.get('date'))
            if not (title and len(preview)>=45 and https(link) and stamp): continue
            # Verify the API really returned the requested historical interval.
            if not start-timedelta(days=1)<=stamp<=end+timedelta(days=1): continue
            if stamp>NOW: continue
            if hits(title, policy['terms']['low_value']): continue
            preview=preview if len(preview)<=450 else preview[:450].rsplit(' ',1)[0]+'…'
            images=[]
            embedded=post.get('_embedded') or {}
            media=embedded.get('wp:featuredmedia',[]) if isinstance(embedded,dict) else []
            for pic in media if isinstance(media,list) else []:
                if not isinstance(pic,dict) or not https(pic.get('source_url','')): continue
                caption=plain(wp_rendered(pic,'caption')) or 'Featured image from the original publisher; see original article for context and credits.'
                credit_url=pic.get('link','')
                images.append({'url':pic['source_url'],'caption':caption,'credit':publisher+' (publisher source; see original credit)','credit_url':credit_url if https(credit_url) else link,'kind':'feed'})
            results.append(dict(lane=lane,category=category,publisher=publisher,affinity=affinity,title=title,lede=preview,link=link,date=stamp,images=images,social=social_links(desc),archive=True,source_type='publisher archive'))
    print(f'ARCHIVE {publisher}: {len(results)} candidate posts',flush=True)
    return results

STOP=set('the and for from with that this after into about says will have has are was yang dan untuk dari pada dengan akan telah jadi ini itu di ke of to a in on by as at an is new'.split())
def words(text): return {w for w in re.findall(r'[^\W_]+',text.casefold()) if len(w)>2 and w not in STOP}
def similarity(a,b):
    wa,wb=words(a),words(b)
    if not wa or not wb: return 0
    inter=len(wa&wb)
    if inter<3: return 0
    return max(inter/len(wa|wb),.85*inter/min(len(wa),len(wb)))

def classify(item, policy):
    """Classify and rank feed evidence. A score is for selection, not accuracy."""
    terms = policy['terms']
    title = item['title']
    text = f"{title} {item['lede']}"
    age = (NOW - item['date']).total_seconds() / 3600
    if age < -2 or hits(title, terms['low_value']):
        return None

    public = hits(text, terms['essential'])
    depth = hits(text, terms['in_depth'])
    feature = hits(text, terms['feature_signals'])
    original = hits(text, terms['original'])
    interest = hits(text, terms['interests'])
    discovery = hits(text, terms['discovery'])
    conversation = hits(text, terms['hot_topics'])
    hot_title = hits(title, terms['hot_topics'])
    conversation_evidence = hot_title or conversation >= 2 or (conversation and item.get('social'))
    immediate = item['lane'] == 'essential' and hits(title, terms['immediate_developments'])
    routine = min(hits(title, terms['routine']), 2)
    if 0 <= age <= policy['current_hours']:
        freshness = max(0, 1 - age / policy['current_hours'])
        if conversation_evidence and not immediate and (public or interest or discovery or depth):
            return 'hot_topics', 25 + 10 * min(conversation, 3) + 15 * freshness - 10 * routine
        if public and item['lane'] == 'essential':
            return 'hard_news', 45 * min(public / 3, 1) + 20 * freshness - 10 * routine

    if age > 168 and (hits(title, terms['expiring_signals']) or not feature):
        return None
    if age > policy['maximum_years'] * 366 * 24 and not (
        depth and item.get('historical_exception_reason')
    ):
        return None
    age_penalty = 10 if age > policy['preferred_years'] * 366 * 24 else 0
    merit = 10 * min(original, 3) + 10 * min(feature, 3) + 15 * item['affinity']
    merit -= age_penalty + 10 * routine
    if item['lane'] != 'essential' and depth:
        return 'features', merit + 15 * min(depth, 3)
    if discovery and (item['lane'] == 'discovery' or original >= 2):
        return 'discoveries', merit + 10 * min(discovery, 4)
    if interest and (feature or original):
        return 'personal_interests', merit + 10 * min(interest, 4)
    return None


def duplicate_title(first, second, threshold):
    return (
        re.sub(r'\W+', ' ', first.casefold()).strip()
        == re.sub(r'\W+', ' ', second.casefold()).strip()
        or similarity(first, second) >= threshold
    )


def select(items, policy, seen=None):
    caps = allocation(policy)
    queues = {key: [] for key in caps}
    links = set(seen or [])
    counts = Counter()
    selected = []
    ranked = []
    threshold = policy['duplicate_similarity']
    for item in items:
        if not https(item.get('link', '')) or not item.get('title'):
            continue
        decision = classify(item, policy)
        if decision:
            category, score = decision
            ranked.append((score, dict(item, category_id=category)))

    ranked.sort(key=lambda entry: (-entry[0], -entry[1]['date'].timestamp(),
                                  canonical(entry[1]['link']), entry[1]['title'],
                                  entry[1]['publisher']))
    pools = {key: [] for key in queues}
    for score, item in ranked:
        key = item['category_id']
        if score >= policy['categories'][key]['minimum_score']:
            pools[key].append(item)

    print('QUALIFIED CATEGORIES ' + json.dumps({key: len(pool) for key, pool in pools.items()}), flush=True)

    hot_exclusions = Counter()

    def add(item):
        link = canonical(item['link'])
        key = item['category_id']
        publisher = item['publisher']
        if link in links or any(duplicate_title(item['title'], old['title'], threshold) for old in selected):
            if key == 'hot_topics':
                hot_exclusions['duplicate_or_seen'] += 1
            return False
        if counts[publisher] >= policy['publisher_cap']:
            if key == 'hot_topics':
                hot_exclusions['publisher_cap'] += 1
            return False
        queues[key].append(item)
        selected.append(item)
        links.add(link)
        counts[publisher] += 1
        return True

    def fill_one(key):
        for item in remaining[key]:
            if item not in queues[key] and add(item):
                return

    remaining = {key: iter(pool) for key, pool in pools.items()}
    # Give each category an early opportunity to use a publisher slot.
    for key, cap in caps.items():
        if key != 'hard_news' and cap:
            fill_one(key)
    # Preserve regional breadth in Hard News, subject to the same publisher cap.
    news = pools['hard_news']
    for region in ('JAKARTA', 'INDONESIA', 'WORLD'):
        if len(queues['hard_news']) == caps['hard_news']:
            break
        next((item for item in news if item['category'] == region and add(item)), None)
    for _ in range(max(caps.values())):
        for key, cap in caps.items():
            if len(queues[key]) < cap:
                fill_one(key)

    print('HOT TOPICS EXCLUSIONS ' + json.dumps(dict(hot_exclusions)), flush=True)

    for item in selected:
        related = {}
        for _, other in ranked:
            link = canonical(other['link'])
            if (
                other['publisher'] != item['publisher'] and link != canonical(item['link'])
                and duplicate_title(item['title'], other['title'], threshold)
            ):
                related.setdefault(link, other)
        item['related'] = list(related.values())[:3]

    ordered = []
    for index in range(max(caps.values())):
        ordered.extend(queue[index] for queue in queues.values() if index < len(queue))
    return ordered


def source_record(item, context):
    source = {
        'title': item['title'], 'url': item['link'], 'publisher': item['publisher'],
        'type': item.get('source_type', 'publisher feed'), 'context': context,
    }
    if item.get('publication_known', True):
        source['published_at'] = item['date'].isoformat()
    if item.get('updated_at'):
        source['updated_at'] = item['updated_at']
    if item.get('author'):
        source['author'] = item['author']
    return source


def to_story(item, policy, edition_date):
    key = item['category_id']
    label = policy['categories'][key]['label']
    source_date = item['date'].astimezone(LOCAL)
    publication_known = item.get('publication_known', True)
    source_date_label = 'Originally published' if publication_known else 'Source updated'
    related = item.get('related', [])
    social = item.get('social', [])
    cards = []
    references = [
        {'label': str(label)[:160], 'url': link} for link, label in item.get('references', [])
        if canonical(link) != canonical(item['link'])
    ]
    if references:
        cards.append({
            'side': 'right', 'type': 'SOURCE REFERENCES', 'title': 'Cited research and documents',
            'body': 'These references were linked by the original report.',
            'sources': references,
        })
    headings = item.get('page_headings', [])
    if headings:
        cards.append({
            'side': 'left', 'type': 'ARTICLE GUIDE', 'title': 'Inside the original report',
            'body': 'Section headings from the publisher’s article.',
            'bullets': headings, 'sources': [{'label': item['publisher'], 'url': item['link']}],
        })
    study = item.get('document')
    if study:
        publication = ' · '.join(str(value) for value in (study['venue'], study['year']) if value)
        cards.append({
            'side': 'right', 'type': 'CITED STUDY', 'title': study['title'],
            'body': f'Publication record: {publication}.' if publication else 'Publication record for a study cited by the publisher.',
            'sources': [{'label': 'Open DOI', 'url': study['url']}],
        })
    description = item.get('page_description', '')
    sections = []
    if description and not duplicate_title(description, item['lede'], policy['duplicate_similarity']):
        sections.append({'heading': 'From the publisher’s article page', 'body': description})
    if key not in ('hard_news', 'hot_topics') and (NOW - item['date']).days > 7:
        reasons = {
            'features': 'Selected for its documented process or historical perspective.',
            'discoveries': 'Selected for the original idea or overlooked subject in the publisher’s report.',
            'personal_interests': 'Selected for its continuing relevance to the reader’s interests.',
        }
        cards.append({
            'side': 'left', 'type': 'FROM THE ARCHIVE',
            'title': f'{source_date_label} {source_date:%d %b %Y}',
            'body': item.get('historical_exception_reason') or reasons[key],
            'sources': [{'label': 'Read original publication', 'url': item['link']}],
        })
    if related:
        cards.append({
            'side': 'right', 'type': 'OTHER COVERAGE', 'title': 'Related reporting',
            'body': 'These reports have similar headlines. Compare the originals for differences in claims and evidence.',
            'sources': [{'label': other['publisher'] + ': ' + other['title'], 'url': other['link']} for other in related],
            'bullets': [f"{other['publisher']}: {other['lede'][:180].rsplit(' ', 1)[0]}…"
                        for other in related if len(other.get('lede', '')) > 55],
        })
    if social:
        cards.append({
            'side': 'left', 'type': 'SOCIAL LINKS', 'title': 'Links shared by the publisher',
            'body': 'These links are discovery leads supplied by the publisher.',
            'sources': [{'label': urlsplit(link).hostname + ' · open original post', 'url': link} for link in social],
        })
    interests = policy['terms']['interests']
    subjects = [term for term in interests if hits(item['title'], [term])]
    if not subjects:
        subjects = [term for term in interests if hits(item['lede'], [term])]
    story = {
        'id': 'source-' + hashlib.sha256(canonical(item['link']).encode()).hexdigest()[:16],
        'category': f"{label} · {item['category']}", 'category_id': key, 'story_type': key,
        'tags': [item['category'], *subjects[:5]], 'edition_date': edition_date,
        'title': item['title'], 'lede': item['lede'], 'source_name': item['publisher'],
        'source_url': item['link'], 'published_at': source_date.strftime('%d %b %Y · %H:%M WIB'),
        'feed_preview': True, 'sections': sections, 'cards': cards,
        'sources': [source_record(item, 'Original report and publisher preview')]
        + [source_record(other, 'Potential related coverage, matched by headline') for other in related]
        + [{'url': ref['url'], 'title': ref['label'], 'type': 'publisher reference',
            'context': 'Linked by the original report'} for ref in references]
        + [{'url': link, 'type': 'social lead', 'context': 'Link shared by the publisher'} for link in social],
        'verification': {
            'status': 'article_page_checked_preview' if item.get('page_accessed') else 'publisher_preview',
            'checks': ['HTTPS source URL format', 'feed metadata']
            + (['original article HTML accessed'] if item.get('page_accessed') else []),
        },
        'images': [
            dict(image, article_url=item['link'], publisher=image.get('publisher') or item['publisher'],
                 display_allowed=image.get('display_allowed') is True)
            for image in item['images']
        ],
    }
    if publication_known:
        story['published_iso'] = item['date'].isoformat()
    else:
        story['published_at'] = 'Updated ' + story['published_at']
    for field in ('event_date', 'updated_at', 'corrections', 'follow_up_to'):
        if item.get(field):
            story[field] = item[field]
    return story


def read_previous(output):
    if not output.exists():
        return {}
    previous = json.loads(output.read_text(encoding='utf-8'))
    if not isinstance(previous, dict) or not isinstance(previous.get('stories'), list):
        raise ValueError(f'{output}: existing edition has invalid structure')
    return previous


def atomic_write(output, edition):
    temporary = None
    try:
        with NamedTemporaryFile(mode='w', encoding='utf-8', dir=output.parent, delete=False) as stream:
            temporary = Path(stream.name)
            if output.exists():
                os.chmod(temporary, output.stat().st_mode & 0o777)
            json.dump(edition, stream, indent=2, ensure_ascii=False, allow_nan=False)
            stream.write('\n')
        temporary.replace(output)
    finally:
        if temporary is not None:
            temporary.unlink(missing_ok=True)


def collect(policy):
    candidates = []
    with ThreadPoolExecutor(max_workers=12) as pool:
        jobs = [pool.submit(feed_read, spec, policy) for spec in FEEDS]
        jobs += [pool.submit(archive_read, spec, policy) for spec in ARCHIVES]
        jobs += [pool.submit(homepage_read, spec, policy) for spec in ARTICLE_PAGES]
        for future in as_completed(jobs):
            try:
                candidates.extend(future.result())
            except Exception as error:
                print(f'SKIP SOURCE JOB: {error}', flush=True)
    return candidates


def generate(policy, output=OUT):
    previous = read_previous(output)
    today = NOW.astimezone(LOCAL).date().isoformat()
    if previous.get('date') == today and previous.get('stories') and previous.get('demo') is not True:
        print(f'{today}: edition already exists. Kept the current edition.')
        return

    candidates = collect(policy)
    links = [story.get('source_url') for story in previous.get('stories', []) if isinstance(story, dict)]
    links += previous.get('seen_urls', [])
    seen = list(dict.fromkeys(canonical(link) for link in links if isinstance(link, str) and https(link)))
    selected = select(candidates, policy, seen)
    if not selected:
        raise ValueError('No eligible unseen stories from live sources. Existing edition preserved.')
    enrich_articles(selected, policy['image_target'])
    for item in selected:
        if not item['lede']:
            item['lede'] = item.get('page_description', '')
    stories = [to_story(item, policy, today) for item in selected if item['lede']]
    if not stories:
        raise ValueError('No selected stories had a usable source preview. Existing edition preserved.')
    if len({story['id'] for story in stories}) != len(stories):
        raise ValueError('Duplicate story IDs. Existing edition preserved.')
    current = [canonical(story['source_url']) for story in stories]
    edition = {
        'date': today, 'updated_at': NOW.astimezone(LOCAL).isoformat(timespec='seconds'),
        'demo': False, 'feed_based': True, 'policy_version': policy['version'],
        'intro': 'Publisher previews and selected context. Open the original reports for full coverage.',
        'seen_urls': list(dict.fromkeys(current + seen))[:700], 'stories': stories,
    }
    atomic_write(output, edition)
    print(f'Published {len(stories)} stories from {len(candidates)} candidates: '
          f'{dict(Counter(story["category_id"] for story in stories))}', flush=True)


def main():
    try:
        parser = argparse.ArgumentParser(description='Generate a daily edition from public sources.')
        parser.add_argument('--output', type=Path, default=OUT, help='Write an isolated edition using a fresh file.')
        args = parser.parse_args()
        _, policy = load_policy()
        generate(policy, args.output)
    except (OSError, ValueError, TypeError) as error:
        sys.exit(f'ERROR: {error}')


if __name__ == '__main__':
    main()
