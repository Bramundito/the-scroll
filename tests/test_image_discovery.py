import importlib.util
from email.message import Message
from io import BytesIO
from pathlib import Path
import unittest
from unittest.mock import patch
from urllib.error import HTTPError

from image_discovery import NASA_RIGHTS, catalog_images, exact_subject, same_subject_context, subjects

root = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location('trial_collector', root / 'collect-news.py')
engine = importlib.util.module_from_spec(spec)
spec.loader.exec_module(engine)


class ImageDiscoveryTests(unittest.TestCase):
    def test_exact_named_subject_does_not_accept_partial_match(self):
        story = {'title': 'Review examines James Webb Space Telescope images', 'lede': ''}
        self.assertEqual(subjects(story), ['James Webb Space Telescope'])
        self.assertFalse(exact_subject('James Webb Space Telescope', 'Webb telescope photo'))
        self.assertTrue(exact_subject('James Webb Space Telescope', 'NASA James Webb Space Telescope launch'))

    def test_generic_quoted_term_does_not_become_a_subject(self):
        story = {'title': 'A forgotten invention inspires “super ice”', 'lede': ''}
        self.assertEqual(subjects(story), [])

    def test_same_named_building_does_not_illustrate_game_publisher(self):
        game = {'title': 'News Tower publisher Twin Sails acquired',
                'lede': 'The video game publisher and simulation studio announced an acquisition.'}
        self.assertFalse(same_subject_context(game, 'News Tower',
                                             'News Tower in downtown Rockford on the Rock River'))
        self.assertTrue(same_subject_context(game, 'News Tower',
                                            'Screenshot of the News Tower simulation from the studio Twin Sails'))

    def test_title_case_is_not_enough_to_admit_external_images(self):
        story = {'title': 'Jembatan Penghubung Diperbaiki Usai Diterjang Banjir', 'lede': ''}
        with patch('image_discovery.commons_search') as search:
            self.assertEqual(list(catalog_images(story, None, str)), [])
            search.assert_not_called()

    def test_head_unsupported_falls_back_to_bounded_range_get(self):
        image = {'url': 'https://upload.wikimedia.org/photo.jpg',
                 'license_url': 'https://creativecommons.org/publicdomain/zero/1.0'}
        headers = Message()
        headers['Content-Type'] = 'image/jpeg'

        class Response(BytesIO):
            status = 206

        response = Response(b'\xff\xd8\xff' + b'M' * 100)
        response.headers = headers
        calls = []

        def request(req, **_):
            calls.append(req.get_method())
            if req.get_method() == 'HEAD':
                raise HTTPError(req.full_url, 405, 'not supported', {}, None)
            self.assertEqual(req.get_header('Range'), 'bytes=0-31')
            return response

        with patch.object(engine, 'public_request', side_effect=request), patch.object(engine, 'page_allowed', return_value=True):
            self.assertTrue(engine.image_available(image))
        self.assertEqual(calls, ['HEAD', 'GET'])

    def test_head_access_denial_is_not_retried(self):
        image = {'url': 'https://upload.wikimedia.org/photo.jpg',
                 'license_url': 'https://creativecommons.org/publicdomain/zero/1.0/'}
        error = HTTPError(image['url'], 403, 'forbidden', {}, None)
        with patch.object(engine, 'public_request', side_effect=error) as request:
            self.assertFalse(engine.image_available(image))
            request.assert_called_once()

    def test_nasa_permission_needs_exact_catalog_hosts_and_credit(self):
        image = {'url': 'https://images-assets.nasa.gov/probe.jpg', 'license_url': NASA_RIGHTS,
                 'source_page_url': 'https://images.nasa.gov/details/test', 'creator': 'NASA',
                 'permission': 'nasa_media_guidelines'}
        self.assertTrue(engine.display_license(image))
        self.assertFalse(engine.display_license(dict(image, creator='')))
        self.assertFalse(engine.display_license(dict(image, source_page_url='https://example.org/test')))
