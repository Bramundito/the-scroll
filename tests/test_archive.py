import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from archive_editions import build_archive


def edition(day):
    return {
        'date': day,
        'seen_urls': ['https://example.org/from-history'],
        'stories': [{
            'title': 'Design of a small museum',
            'category_id': 'features',
            'tags': ['architecture'],
            'lede': 'Archived preview.',
            'source_url': 'https://example.org/original',
            'images': [{'url': 'https://example.org/photo.jpg'}],
        }],
    }


class ArchiveTest(unittest.TestCase):
    def test_backfill_retrieval_and_reruns(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            current = root / 'news.json'
            current.write_text(json.dumps(edition('2026-12-05')))
            history = [edition('2026-12-04'), edition('2026-12-03'), edition('2026-12-04')]
            with patch('archive_editions.historical_editions', return_value=iter(history)):
                first = build_archive(root)
            older = first['2026-12-04']
            self.assertEqual(older['categories'], ['features'])
            self.assertEqual(older['tags'], ['architecture'])
            self.assertEqual(first['2026-12-05']['path'], '../news.json')
            folder = root / 'archive'
            snapshot = (folder / older['path']).read_bytes()
            story = json.loads(snapshot)['stories'][0]
            self.assertEqual(story['lede'], 'Archived preview.')
            self.assertEqual(story['source_url'], 'https://example.org/original')
            self.assertEqual(story['images'][0]['url'], 'https://example.org/photo.jpg')
            self.assertNotIn('seen_urls', json.loads(snapshot))
            with patch('archive_editions.historical_editions', return_value=iter(history)):
                self.assertEqual(build_archive(root), first)
            self.assertEqual(len(list(folder.glob('2026-*.json'))), 2)
            self.assertEqual((folder / older['path']).read_bytes(), snapshot)
            current.write_text(json.dumps(edition('2026-12-06')))
            with patch('archive_editions.historical_editions', return_value=iter([edition('2026-12-05')])):
                updated = build_archive(root)
            self.assertEqual(updated['2026-12-05']['path'], '2026-12-05.json')
            self.assertEqual(updated['2026-12-06']['path'], '../news.json')
