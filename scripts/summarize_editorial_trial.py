"""Expose a short machine-readable report without requiring artifact downloads."""
import json
from pathlib import Path
import re
import sys


def notice(title, report):
    data = json.dumps(report, ensure_ascii=True, separators=(',', ':'))
    print(f'::notice title={title}::{data.replace("%", "%25")}')


def main():
    root = Path(sys.argv[1]) / 'reports'
    report = root / 'validation.json'
    if report.is_file():
        data = json.loads(report.read_text(encoding='utf-8'))
        for key in ('image_counts_by_story',):
            data.pop(key, None)
        notice('Trial outcome', data)

    access = root / 'source-access.log'
    if access.is_file():
        lines = access.read_text(encoding='utf-8').splitlines()
        match = next((re.match(r'Published (\d+) stories from (\d+) candidates', line)
                      for line in reversed(lines) if line.startswith('Published ')), None)
        working = {line.split(' [')[0].removeprefix('FEED OK ')
                   for line in lines if line.startswith('FEED OK ')}
        qualified = next((line.removeprefix('QUALIFIED CATEGORIES ') for line in lines
                          if line.startswith('QUALIFIED CATEGORIES ')), '{}')
        exclusions = next((line.removeprefix('HOT TOPICS EXCLUSIONS ') for line in lines
                           if line.startswith('HOT TOPICS EXCLUSIONS ')), '{}')
        notice('Collector source access', {
            'hot_topics_exclusions': json.loads(exclusions),
            'qualified_before_deduplication': json.loads(qualified),
            'direct_page_results': [line for line in lines if line.startswith(('PAGE OK ', 'PAGE FAIL '))],
            'candidates': int(match[2]) if match else None, 'working_feed_publishers': sorted(working),
        })

    browser = root / 'browser-validation.json'
    if browser.is_file():
        data = json.loads(browser.read_text(encoding='utf-8'))
        for viewport in data['viewports']:
            viewport.pop('decoded_images_by_story', None)
        notice('Visible browser coverage', data)

    investigation = root / 'source-investigation.json'
    if investigation.is_file():
        data = json.loads(investigation.read_text(encoding='utf-8'))
        notice('Publisher investigation', [
            {'name': item['publisher'], 'homepage': item['homepage_status'],
             'feeds': [feed['status'] for feed in item['feeds']], 'feed_status': item.get('feed_status'),
             'article_discovery': {'links': item.get('public_article_discovery', {}).get('links_found', 0),
                                   'attempts': [probe['status'] for probe in
                                                item.get('public_article_discovery', {}).get('attempts', [])]}}
            for item in data['publishers'][:6]
        ])
        notice('Alternative image catalogs', [
            {'name': item['catalog'], 'status': item['status'], 'samples': len(item.get('sample_records', []))}
            for item in data['image_catalogs']
        ])


if __name__ == '__main__':
    main()
