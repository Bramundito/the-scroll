"""Bounded catalog searches for named subjects with source-specific rights metadata."""
import json
import re
from urllib.parse import quote, unquote, urlencode, urlsplit
from urllib.request import Request

USER_AGENT = 'TheScrollReader/6.0 (https://github.com/Bramundito/the-scroll)'
NASA_RIGHTS = 'https://www.nasa.gov/nasa-brand-center/images-and-media/'
MET_RIGHTS = 'https://www.metmuseum.org/about-the-met/policies-and-documents/open-access'
CC0 = 'https://creativecommons.org/publicdomain/zero/1.0/'
COMMONS_API = 'https://commons.wikimedia.org/w/api.php'
MET_API = 'https://collectionapi.metmuseum.org/public/collection/v1'
CAPITALS = re.compile(r"(?<!\w)[A-ZÀ-ÖØ-Þ][\w’'-]+(?:\s+(?:of\s+|de\s+|dan\s+|the\s+)?[A-ZÀ-ÖØ-Þ][\w’'-]+){1,4}")
NON_SUBJECT_START = {'the', 'how', 'why', 'what', 'inside', 'watch', 'photos', 'breaking', 'new'}


def normalized(text):
    return ' '.join(re.findall(r'[^\W_]+', text.casefold()))


def subjects(item):
    title = item['title']
    names = [
        name for name in re.findall(r'[“"]([^”"]{5,70})[”"]', title)
        if CAPITALS.fullmatch(name)
    ]
    for value in CAPITALS.findall(title):
        parts = value.split()
        if parts[0].casefold() in NON_SUBJECT_START:
            parts = parts[1:]
        if len(parts) >= 2:
            names.append(' '.join(parts))
    names.extend(name for name in item.get('subjects', []) if normalized(name) in normalized(title + ' ' + item['lede']))
    distinct = {}
    for name in names:
        key = normalized(name)
        if 2 <= len(key.split()) <= 6 and 7 <= len(key) <= 72:
            distinct.setdefault(key, name)
    return list(distinct.values())[:2]


def exact_subject(subject, *metadata):
    key = f' {normalized(subject)} '
    return any(key in f' {normalized(value)} ' for value in metadata if isinstance(value, str))


CONTEXT_STOP = {
    'about', 'across', 'after', 'another', 'around', 'before', 'could', 'during',
    'first', 'image', 'images', 'photo', 'photos', 'project', 'shown', 'their',
    'these', 'today', 'under', 'where', 'which', 'while', 'world', 'would',
    'adalah', 'dalam', 'dengan', 'karena', 'ketika', 'lebih', 'untuk',
}


def same_subject_context(story, subject, catalog_text):
    # Names can be homonyms. Require independent terms besides the matched
    # phrase in the catalog record and in the actual reporting.
    excluded = set(normalized(subject).split()) | CONTEXT_STOP
    def terms(text):
        return {word for word in normalized(text).split() if len(word) >= 5 and word not in excluded}
    return len(terms(story['title'] + ' ' + story['lede']) & terms(catalog_text)) >= 2


def read_catalog(opener, base, params=None):
    url = base + ('?' + urlencode(params) if params else '')
    request = Request(url, headers={'User-Agent': USER_AGENT, 'Accept': 'application/json'})
    with opener(request, timeout=6) as response:
        payload = response.read(900_001)
    if len(payload) > 900_000:
        raise ValueError('catalog response exceeded limit')
    return json.loads(payload)


def commons_records(opener, params, clean, subject=None):
    data = read_catalog(opener, COMMONS_API, {
        **params, 'action': 'query', 'format': 'json', 'prop': 'imageinfo',
        'iiprop': 'url|mime|size|extmetadata', 'iiurlwidth': 960,
        'iiextmetadatafilter': 'Artist|ImageDescription|LicenseUrl|Restrictions',
    })
    for page in data.get('query', {}).get('pages', {}).values():
        for image in page.get('imageinfo', []):
            metadata = image.get('extmetadata', {})
            title = page.get('title', '').removeprefix('File:')
            description = clean(metadata.get('ImageDescription', {}).get('value'))
            if metadata.get('Restrictions', {}).get('value', '').strip():
                continue
            if subject and not exact_subject(subject, title, description):
                continue
            source = image.get('descriptionurl', '')
            if urlsplit(source).hostname != 'commons.wikimedia.org':
                continue
            # Try a standard thumbnail; a modest original is a useful fallback.
            urls = [image.get('thumburl')]
            if image.get('size', 0) and image['size'] <= 4_000_000:
                urls.append(image.get('url'))
            for url in dict.fromkeys(urls):
                if not url or urlsplit(url).hostname != 'upload.wikimedia.org':
                    continue
                yield {'url': url, 'source_page_url': source, 'credit_url': source,
                       'creator': clean(metadata.get('Artist', {}).get('value'))[:160],
                       'caption': (description or title)[:230], 'publisher': 'Wikimedia Commons',
                       'license_url': metadata.get('LicenseUrl', {}).get('value', ''),
                       'asset_id': source, '_subject_evidence': f'{title} {description}'}


def commons_search(opener, subject, clean):
    return commons_records(opener, {
        'generator': 'search', 'gsrnamespace': 6, 'gsrlimit': 7,
        'gsrsearch': f'"{subject}" filetype:bitmap',
    }, clean, subject)


def openverse_search(opener, subject, clean):
    data = read_catalog(opener, 'https://api.openverse.org/v1/images/', {
        'q': subject, 'page_size': 5, 'license': 'by,by-sa,cc0,pdm',
    })
    files = []
    for record in data.get('results', []):
        landing = urlsplit(record.get('foreign_landing_url') or '')
        if landing.scheme == 'https' and landing.hostname == 'commons.wikimedia.org' and landing.path.startswith('/wiki/File:'):
            files.append(unquote(landing.path.removeprefix('/wiki/')))
    if files:
        yield from commons_records(opener, {'titles': '|'.join(dict.fromkeys(files))}, clean, subject)


def nasa_search(opener, subject, clean):
    data = read_catalog(opener, 'https://images-api.nasa.gov/search', {
        'q': subject, 'media_type': 'image', 'page_size': 5,
    })
    for item in data.get('collection', {}).get('items', [])[:5]:
        records = item.get('data', [])
        if not records:
            continue
        record = records[0]
        title, description = record.get('title', ''), clean(record.get('description'))
        creator = record.get('photographer') or record.get('secondary_creator') or ''
        # NASA catalog inclusion alone does not establish NASA ownership.
        if not re.fullmatch(r'NASA(?:[/ ](?:GSFC|JSC|KSC|HQ|LaRC|MSFC|Glenn|Ames|Goddard))?', creator, re.I):
            continue
        if not exact_subject(subject, title, description) or re.search(
            r'copyright|third.party|all rights reserved|used with permission|illustrat|artist.s concept|\blogo\b',
            title + ' ' + description, re.I,
        ):
            continue
        nasa_id = record.get('nasa_id', '')
        if not nasa_id:
            continue
        for media in item.get('links', []):
            url = media.get('href', '')
            if media.get('rel') == 'preview' and urlsplit(url).hostname == 'images-assets.nasa.gov':
                source = 'https://images.nasa.gov/details/' + quote(nasa_id, safe='')
                yield {'url': url, 'source_page_url': source, 'credit_url': source,
                       'creator': creator, 'caption': title[:230], 'publisher': 'NASA',
                       'license_url': NASA_RIGHTS, 'permission': 'nasa_media_guidelines',
                       'asset_id': source, '_subject_evidence': f'{title} {description}'}
                break


def met_search(opener, subject, clean):
    data = read_catalog(opener, MET_API + '/search', {'q': subject, 'hasImages': 'true'})
    for object_id in (data.get('objectIDs') or [])[:3]:
        record = read_catalog(opener, f'{MET_API}/objects/{int(object_id)}')
        title = record.get('title', '')
        creator = record.get('artistDisplayName', '')
        if record.get('isPublicDomain') is not True or not exact_subject(subject, title, creator):
            continue
        url = record.get('primaryImageSmall', '')
        source = record.get('objectURL', '')
        if urlsplit(url).hostname != 'images.metmuseum.org' or urlsplit(source).hostname != 'www.metmuseum.org':
            continue
        yield {'url': url, 'source_page_url': source, 'credit_url': source,
               'creator': creator or 'The Metropolitan Museum of Art',
               'caption': f"{title} ({record.get('objectDate') or 'date unlisted'})"[:230],
               'publisher': 'Met Open Access', 'license_url': CC0, 'permission_url': MET_RIGHTS,
               'image_context': 'archival', 'asset_id': source,
               '_subject_evidence': f"{title} {creator} {record.get('medium', '')} {record.get('culture', '')} {record.get('objectName', '')}"}


def catalog_images(item, opener, clean):
    confirmed = {normalized(name) for name in item.get('subjects', [])}
    for subject in subjects(item):
        if normalized(subject) not in confirmed:
            continue
        sources = [('Commons search', commons_search)]
        text = item['title'] + ' ' + item['lede']
        if re.search(r'\b(NASA|telescope|spacecraft|astronaut|space station|Mars)\b', text, re.I):
            sources.append(('NASA', nasa_search))
        if re.search(r'\b(artwork|painting|sculpture|museum|exhibition|artist|archive)\b', text, re.I):
            sources.append(('Met Open Access', met_search))
        sources.append(('Openverse', openverse_search))
        for label, search in sources:
            try:
                for image in search(opener, subject, clean):
                    evidence = image.pop('_subject_evidence', image['caption'])
                    if not same_subject_context(item, subject, evidence):
                        continue
                    context = image.get('image_context', 'contextual')
                    yield dict(image, image_context=context, matched_subject=subject)
            except (OSError, ValueError, TypeError, AttributeError) as error:
                print(f'IMAGE CATALOG SKIP {label}: {error}', flush=True)
