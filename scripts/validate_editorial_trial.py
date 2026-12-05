"""Validate a live collector output against the active editorial policy."""
import argparse
from collections import Counter
from datetime import datetime
from itertools import combinations
import json
from pathlib import Path
from runpy import run_path
from statistics import mean, median
import subprocess
from tempfile import TemporaryDirectory

from archive_editions import build_archive
from editorial_policy import CATEGORIES, allocation, load_policy

ROOT = Path(__file__).resolve().parents[1]


def validate_archive(edition_path):
    with TemporaryDirectory() as temporary:
        clone = Path(temporary) / 'checkout'
        subprocess.run(['git', 'clone', '--quiet', '--shared', str(ROOT), str(clone)], check=True)
        (clone / 'news.json').write_bytes(edition_path.read_bytes())
        entries = build_archive(clone, backfill=True)
        for day, record in entries.items():
            file = clone / 'archive' / record['path']
            edition = json.loads(file.read_text(encoding='utf-8'))
            if edition['date'] != day or len(edition['stories']) != record['stories']:
                raise ValueError(f'Archive index mismatch for {day}')
        first = {file.name: file.read_bytes() for file in (clone / 'archive').glob('*.json')}
        if build_archive(clone) != entries:
            raise ValueError('Archive index changed on same-day rerun')
        second = {file.name: file.read_bytes() for file in (clone / 'archive').glob('*.json')}
        if first != second:
            raise ValueError('Archive files changed on same-day rerun')
        return len(entries)


def validate_edition(path):
    policy = load_policy()[1]
    engine = run_path(str(ROOT / 'collect-news.py'))
    canonical = engine['canonical']
    https = engine['https']
    edition = json.loads(path.read_text(encoding='utf-8'))
    generated = datetime.fromisoformat(edition['updated_at'])
    if edition['date'] != generated.astimezone(engine['LOCAL']).date().isoformat():
        raise ValueError('Edition date does not match its Jakarta generation timestamp')
    if edition['policy_version'] != policy['version'] or edition['demo'] or not edition['feed_based']:
        raise ValueError('Expected a live edition generated with the active policy')
    stories = edition['stories']
    if not stories or len(stories) > policy['daily_target']:
        raise ValueError('Edition is empty or above its policy target')
    categories = Counter(story['category_id'] for story in stories)
    for category, count in categories.items():
        if count > allocation(policy).get(category, 0):
            raise ValueError(f'Unexpected category or over allocation: {category}')
    publishers = Counter(story['source_name'] for story in stories)
    if max(publishers.values()) > policy['publisher_cap']:
        raise ValueError('Publisher cap exceeded')
    ids = {story['id'] for story in stories}
    links = {canonical(story['source_url']) for story in stories}
    if len(ids) != len(stories) or len(links) != len(stories) or '' in ids:
        raise ValueError('Duplicate story IDs or canonical URLs, or a missing ID')
    for first, second in combinations(stories, 2):
        if engine['duplicate_title'](first['title'], second['title'], policy['duplicate_similarity']):
            raise ValueError('Near-duplicate titles selected for the same edition')

    ages, words = [], []
    for story in stories:
        if not story['title'] or not story['lede'] or not story['source_name'] or not story['feed_preview']:
            raise ValueError('Missing publisher preview or attribution')
        sources = story['sources']
        if not sources or canonical(sources[0]['url']) != canonical(story['source_url']):
            raise ValueError('Missing primary publisher source')
        references = [story['source_url'], *(source['url'] for source in sources)]
        references.extend(source['url'] for card in story['cards'] for source in card.get('sources', []))
        if not all(https(link) for link in references):
            raise ValueError('Invalid HTTPS publisher or reference link')

        stamp = story.get('published_iso') or story.get('updated_at')
        age = (generated - datetime.fromisoformat(stamp)).total_seconds() / 3600
        ages.append(age)
        category = story['category_id']
        maximum = policy['current_hours'] if category in ('hard_news', 'hot_topics') else policy['maximum_years'] * 366 * 24
        if age < -2 or age > maximum:
            raise ValueError(f'Story outside the recency policy: {story["id"]}')
        if engine['hits'](story['title'], policy['terms']['low_value']):
            raise ValueError('Story matched a policy exclusion')

        images = story['images']
        if len(images) > policy['image_target']:
            raise ValueError('Gallery exceeds the policy image target')
        if not all(https(image['url']) and image.get('display_allowed') is True
                   and engine['display_license'](image) for image in images):
            raise ValueError('Gallery contains an image without HTTPS, display approval, or supported license metadata')
        if len({engine['image_key'](image['url']) for image in images}) != len(images):
            raise ValueError('Gallery contains duplicate images')

        words.append(sum(len(body.split()) for body in [story['lede'], *(section['body'] for section in story['sections'])]))

    return {
        'stories': len(stories),
        'categories': {category: categories[category] for category in CATEGORIES},
        'publisher_story_counts': dict(publishers),
        'context_cards': dict(Counter(card['type'] for story in stories for card in story['cards'])),
        'catalog_images': dict(Counter(image.get('publisher', 'unknown') for story in stories for image in story['images'])),
        'average_images': round(mean(len(story['images']) for story in stories), 2),
        'image_audit_sample': [
            {'story': story['title'], 'subject': image.get('matched_subject'), 'caption': image['caption'],
             'credit': image.get('creator') or image.get('credit'), 'license': image['license_url']}
            for story in stories for image in story['images']
        ][:5],
        'maximum_images': max(len(story['images']) for story in stories),
        'coverage': dict(Counter(len(story['images']) for story in stories)),
        'image_counts_by_story': {story['id']: len(story['images']) for story in stories},
        'age_hours': {'min': round(min(ages), 1), 'median': round(median(ages), 1), 'max': round(max(ages), 1)},
        'preview_words': {'min': min(words), 'median': median(words), 'max': max(words)},
        'original_pages_accessed': sum(story['verification']['status'] == 'article_page_checked_preview' for story in stories),
        'extra_publisher_description': sum(bool(story['sections']) for story in stories),
        'stories_with_publisher_citations': sum(any(ref['type'] == 'publisher reference' for ref in story['sources']) for story in stories),
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('trial_directory', type=Path)
    root = parser.parse_args().trial_directory
    reports = root / 'reports'
    path = root / 'edition' / 'news.json'
    access_path = reports / 'source-access.log'
    access = access_path.read_text(encoding='utf-8') if access_path.exists() else ''
    source_counts = {key: sum(line.startswith(key) for line in access.splitlines())
                     for key in ('FEED OK', 'FEED FAIL', 'PAGE OK', 'PAGE FAIL', 'ARCHIVE FAIL', 'ARTICLE OK', 'ARTICLE SKIP')}
    summary = ['## Editorial live validation', '', f'Source log outcomes: `{source_counts}`.', '']
    result = {'source_outcomes': source_counts}
    error = None
    try:
        if not path.is_file():
            raise ValueError('The collector did not produce a fresh edition. See source-access.log.')
        result.update(validate_edition(path))
        result['archive_dates'] = validate_archive(path)
        for key in ('stories', 'categories', 'coverage', 'age_hours', 'preview_words',
                    'original_pages_accessed', 'extra_publisher_description', 'stories_with_publisher_citations', 'archive_dates'):
            summary.append(f'- {key.replace("_", " ").capitalize()}: `{result[key]}`')
        summary += ['', 'Image counts use the collector’s HTTP and license checks. Screenshots show reader behavior for the first story.',
                    'Publisher previews and linked references still require editorial review for factual accuracy, relevance, and licensing.']
    except (OSError, ValueError, KeyError, TypeError, subprocess.SubprocessError) as exc:
        error = str(exc)
        result['validation_failure'] = error
        summary.append('Live validation failed. See trial-validation.log and validation.json.')
    finally:
        (reports / 'validation.json').write_text(json.dumps(result, indent=2) + '\n', encoding='utf-8')
        (reports / 'summary.md').write_text('\n'.join(summary) + '\n', encoding='utf-8')
    if error:
        raise SystemExit(error)


if __name__ == '__main__':
    main()
