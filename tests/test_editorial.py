import importlib.util
import json
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest.mock import patch

from editorial_policy import allocation, load_policy

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location('collector', ROOT / 'collect-news.py')
engine = importlib.util.module_from_spec(spec)
spec.loader.exec_module(engine)
NOW = datetime(2026, 12, 5, tzinfo=timezone.utc)


def candidate(title, slug, *, lane='personal', hours=1, publisher=None, lede=None, **metadata):
    return {
        'title': title, 'lede': lede or title + '. The publisher describes the development and its context.',
        'link': 'https://publisher.test/' + slug, 'publisher': publisher or slug,
        'category': 'JAKARTA' if lane == 'essential' else 'ART & CULTURE',
        'lane': lane, 'affinity': 0.9, 'date': NOW - timedelta(hours=hours),
        'images': [], **metadata,
    }


class EditorialTest(unittest.TestCase):
    def setUp(self):
        self.markdown, self.policy = load_policy()
        clock = patch.object(engine, 'NOW', NOW)
        clock.start()
        self.addCleanup(clock.stop)

    def test_policy_and_working_setting_change(self):
        self.assertEqual(list(allocation(self.policy).values()), [10] * 5)
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / 'policy.md'
            path.write_text(self.markdown.replace('"daily_target": 50', '"daily_target": 1'))
            modified = load_policy(path)[1]
        items = [candidate('Flood evacuation order', 'flood', lane='essential'),
                 candidate('Architecture experiments in immersive design', 'studio')]
        self.assertEqual(len(engine.select(items, self.policy)), 2)
        self.assertEqual(len(engine.select(items, modified)), 1)

    def test_missing_invalid_and_duplicate_settings(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / 'policy.md'
            with self.assertRaisesRegex(ValueError, 'Editorial policy'):
                load_policy(path)
            for text in ('no settings', self.markdown.replace('"image_target": 7', '"image_target": 0'),
                         self.markdown.replace('"daily_target": 50', '"daily_target": 50, "daily_target": 10')):
                path.write_text(text)
                with self.assertRaisesRegex(ValueError, 'Editorial policy'):
                    load_policy(path)

    def test_five_categories_and_interleaving(self):
        fixtures = [
            candidate('Flood evacuation order', 'flood', lane='essential'),
            candidate('Public debate over immersive design', 'topic'),
            candidate('Architecture transforms experimental design', 'creative'),
            candidate('Unusual invention for new species research', 'discovery', lane='discovery'),
            candidate('Oral history of electronic music sampling', 'feature'),
            candidate('Court ruling changes inflation policy', 'policy', lane='essential'),
        ]
        selected = engine.select(fixtures, self.policy)
        self.assertEqual([item['category_id'] for item in selected], [
            'hard_news', 'hot_topics', 'personal_interests', 'discoveries', 'features', 'hard_news',
        ])

    def test_substantive_indonesian_and_international_discussions(self):
        indonesia = candidate('Polemik kebijakan transportasi Jakarta', 'jakarta', lane='essential')
        worldwide = candidate('Public backlash over museum design', 'museum')
        self.assertEqual(engine.classify(indonesia, self.policy)[0], 'hot_topics')
        self.assertEqual(engine.classify(worldwide, self.policy)[0], 'hot_topics')
        popularity = candidate('Viral celebrity gossip', 'viral')
        self.assertIsNone(engine.classify(popularity, self.policy))

    def test_category_selection_reserves_opportunity_under_publisher_cap(self):
        self.policy['publisher_cap'] = 1
        urgent = candidate('Flood evacuation order', 'flood', lane='essential', publisher='Shared')
        discussion = candidate('Polemik kebijakan transportasi Jakarta', 'jakarta',
                               lane='essential', publisher='Shared')
        alternative = candidate('Court ruling changes inflation policy', 'court', lane='essential')
        selected = engine.select([urgent, discussion, alternative], self.policy)
        self.assertEqual({item['category_id'] for item in selected}, {'hard_news', 'hot_topics'})
        self.assertIn(discussion['link'], {item['link'] for item in selected})

    def test_urgent_developments_remain_hard_news(self):
        urgent = candidate('Flood evacuation order', 'flood', lane='essential',
                           breaking_confirmed=True, urgency_evidence='Fixture warning')
        selected = engine.select([urgent], self.policy)
        self.assertEqual([item['category_id'] for item in selected], ['hard_news'])
        self.assertNotIn('breaking', engine.to_story(selected[0], self.policy, '2026-12-05'))

    def test_age_preference_and_exception(self):
        recent = candidate('Oral history of experimental music sampling', 'recent', hours=365 * 24)
        older = dict(recent, date=NOW - timedelta(days=365 * 4))
        exceptional = dict(recent, date=NOW - timedelta(days=365 * 6))
        self.assertGreater(engine.classify(recent, self.policy)[1], engine.classify(older, self.policy)[1])
        self.assertIsNone(engine.classify(exceptional, self.policy))
        exceptional['historical_exception_reason'] = 'Documents the origin of this technique.'
        self.assertEqual(engine.classify(exceptional, self.policy)[0], 'features')
        self.assertIsNone(engine.classify(candidate('Museum announces upcoming exhibition', 'old', hours=720), self.policy))
        self.assertIsNone(engine.classify(candidate('Flood emergency', 'old-news', lane='essential', hours=100), self.policy))

    def test_deduplication_and_related_source_metadata(self):
        first = candidate('Court ruling changes inflation policy', 'first', lane='essential', author='Reporter')
        copy = dict(first, link=first['link'] + '?utm_source=test')
        related = candidate(first['title'], 'second', hours=2, lane='essential', author='Other reporter')
        selected = engine.select([first, copy, related], self.policy)
        self.assertEqual(len(selected), 1)
        story = engine.to_story(selected[0], self.policy, '2026-12-05')
        self.assertEqual(story['sources'][0]['author'], 'Reporter')
        self.assertEqual(story['sources'][1]['url'], related['link'])
        self.assertFalse(engine.select([copy], self.policy, seen={first['link']}))

    def test_image_targets_deduplication_and_permissions(self):
        images = [{'url': f'https://media.test/photo{i}.jpg'} for i in range(8)]
        crops = [{'url': images[0]['url'] + '?width=640', 'creator': 'Photographer'},
                 {'url': 'http://media.test/insecure.jpg'}, {'url': 'https://media.test/logo.svg'}]
        gallery = engine.merge_images(images, crops, limit=self.policy['image_target'])
        self.assertEqual(len(gallery), 7)
        self.assertEqual(gallery[0]['creator'], 'Photographer')
        first = candidate('Flood evacuation order', 'flood', lane='essential', images=gallery)
        selected = engine.select([first], self.policy)
        story = engine.to_story(selected[0], self.policy, '2026-12-05')
        self.assertFalse(story['images'][0]['display_allowed'])
        self.assertEqual(story['images'][0]['article_url'], first['link'])
        self.assertEqual(engine.merge_images([], limit=7), [])

    def test_article_metadata_and_displayable_alternative(self):
        base = 'https://www.nasa.gov/report'
        parser = engine.ArticleImages(base, 'NASA')
        parser.feed('''<meta name="description" content="Publisher page description">
          <article><a href="https://doi.org/10.1234/paper">Study</a>
          <a href="https://commons.wikimedia.org/wiki/File:Probe.jpg">Probe</a></article>
          <script type="application/ld+json">
          {"@type":"NewsArticle","image":{"url":"https://www.nasa.gov/blocked.jpg",
          "license":"https://creativecommons.org/licenses/by/4.0/","creator":{"name":"NASA"}}}
          </script>''')
        self.assertEqual(parser.description, 'Publisher page description')
        self.assertIn('https://doi.org/10.1234/paper', parser.references)
        self.assertIn('File:Probe.jpg', parser.commons_files)
        first = parser.candidates()[0]
        self.assertTrue(engine.display_license(first))
        self.assertFalse(engine.display_license(dict(first, creator='', credit='')))
        self.assertFalse(engine.display_license(dict(first, license_url='https://other.test/licenses/by/4.0/')))
        alternative = dict(first, url='https://upload.wikimedia.org/probe.jpg', publisher='Wikimedia Commons')
        item = candidate('Flood evacuation order', 'flood', lane='essential',
                         images=[dict(first, url='https://www.nasa.gov/unknown.jpg', license_url='')])
        item['link'] = base
        with (
            patch.object(engine, 'article_page', return_value=(
                parser.description, parser.references, parser.candidates(), parser.commons_files, [], [])),
            patch.object(engine, 'commons_images', return_value=[alternative, alternative]),
            patch.object(engine, 'image_available', side_effect=lambda image: image['url'] == alternative['url']),
        ):
            engine.enrich_articles([item], self.policy['image_target'])
        story = engine.to_story(dict(item, category_id='hard_news'), self.policy, '2026-12-05')
        self.assertEqual([image['url'] for image in story['images']], [alternative['url']])
        self.assertTrue(story['images'][0]['display_allowed'])
        self.assertEqual(story['images'][0]['publisher'], 'Wikimedia Commons')
        self.assertEqual(story['verification']['status'], 'article_page_checked_preview')
        self.assertEqual(story['sections'][0]['body'], 'Publisher page description')
        self.assertIn('https://doi.org/10.1234/paper', [source['url'] for source in story['sources']])

    def test_rerun_and_failed_generation_preserve_edition(self):
        original = (ROOT / 'news.json').read_bytes()
        with tempfile.TemporaryDirectory() as directory:
            output = Path(directory) / 'news.json'
            previous = json.loads(original)
            previous['date'] = '2026-12-04'
            output.write_text(json.dumps(previous))
            historic = output.read_bytes()
            with patch.object(engine, 'collect', return_value=[]):
                with self.assertRaisesRegex(ValueError, 'Existing edition preserved'):
                    engine.generate(self.policy, output)
            self.assertEqual(output.read_bytes(), historic)
            fresh = candidate('Flood evacuation order', 'fresh', lane='essential')
            with patch.object(engine, 'collect', return_value=[fresh]), patch.object(engine, 'article_page', return_value=('', {}, [], {}, [], [])):
                engine.generate(self.policy, output)
            new_edition = output.read_bytes()
            with patch.object(engine, 'collect', side_effect=AssertionError('rerun attempted collection')):
                engine.generate(self.policy, output)
            self.assertEqual(output.read_bytes(), new_edition)
            self.assertIn(previous['stories'][0]['source_url'].split('?')[0].rstrip('/'),
                          new_edition.decode())
        self.assertEqual((ROOT / 'news.json').read_bytes(), original)


if __name__ == '__main__':
    unittest.main()
