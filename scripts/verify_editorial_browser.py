"""Decode trial images in real Chromium and verify visible galleries on both layouts."""
import argparse
from collections import Counter
import json
from pathlib import Path
from statistics import mean

from playwright.sync_api import sync_playwright


def check(site, trial, chrome):
    stories = json.loads((trial / 'edition/news.json').read_text())['stories']
    galleries = [[image['url'] for image in story['images']] for story in stories]
    failures = []
    stats = []
    with sync_playwright() as playwright:
        browser = playwright.chromium.launch(executable_path=chrome)
        for label, width, height in (('desktop', 1280, 900), ('mobile', 390, 844)):
            page = browser.new_page(viewport={'width': width, 'height': height}, reduced_motion='reduce')
            errors = []
            network = Counter()
            page.on('response', lambda response: network.update([str(response.status)])
                    if response.request.resource_type == 'image' else None)
            page.on('requestfailed', lambda request: network.update([request.failure or 'failed'])
                    if request.resource_type == 'image' else None)
            page.on('pageerror', lambda error: errors.append(str(error)))
            page.goto(site, wait_until='domcontentloaded')
            page.locator(f'#story-{len(stories) - 1} h1').wait_for(state='attached')
            if len(stories) > 1:
                page.locator('#next').click()
                page.wait_for_function("document.querySelector('#dots button:nth-child(2)').getAttribute('aria-current') === 'step'")
            counts = page.evaluate("""async galleries => {
              const results = [];
              const decode = url => new Promise(resolve => {
                const photo = new Image();
                photo.referrerPolicy = 'no-referrer';
                const timer = setTimeout(() => { photo.src = ''; resolve(false); }, 5500);
                const check = result => { clearTimeout(timer); resolve(result); };
                photo.onload = () => check(photo.naturalWidth > 0 && photo.naturalHeight > 0);
                photo.onerror = () => check(false);
                photo.src = url;
              });
              for (let start = 0; start < galleries.length; start += 8) {
                results.push(...await Promise.all(galleries.slice(start, start + 8).map(
                  async images => (await Promise.all(images.map(decode))).filter(Boolean).length)));
              }
              return results;
            }""", galleries)

            visible = []
            for index, count in enumerate(counts):
                if not count:
                    continue
                page.evaluate("i => { const deck = document.querySelector('#deck'); deck.scrollTop = i * deck.clientHeight; }", index)
                card = page.locator(f'#story-{index}')
                image = card.locator('.hero img')
                try:
                    image.wait_for(state='visible', timeout=7000)
                    if image.evaluate('img => img.complete && img.naturalWidth > 0') and card.locator('.caption a').count():
                        visible.append(index)
                    else:
                        failures.append({'viewport': label, 'story_id': stories[index]['id'], 'reason': 'image or attribution not visible'})
                except Exception as error:
                    failures.append({'viewport': label, 'story_id': stories[index]['id'], 'reason': str(error).splitlines()[0]})

            first = visible[0] if visible else 0
            page.evaluate("i => { const deck = document.querySelector('#deck'); deck.scrollTop = i * deck.clientHeight; }", first)
            page.locator(f'#story-{first} h1').wait_for()
            page.screenshot(path=trial / 'preview' / f'{label}.png')
            if errors:
                raise ValueError(f'Uncaught reader errors: {errors}')
            stats.append({
                'viewport': label, 'stories_with_visible_attributed_image': len(visible),
                'image_requests': dict(network),
                'coverage_percent': round(100 * len(visible) / len(stories), 1),
                'average_decoded_images': round(mean(counts), 2), 'maximum_decoded_images': max(counts),
                'decoded_images_by_story': {story['id']: count for story, count in zip(stories, counts)},
            })
            page.close()
    return {'viewports': stats, 'gallery_errors': failures}


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('trial', type=Path)
    parser.add_argument('chrome')
    parser.add_argument('site')
    args = parser.parse_args()
    result = check(args.site, args.trial, args.chrome)
    (args.trial / 'reports/browser-validation.json').write_text(json.dumps(result, indent=2) + '\n')
    if result['gallery_errors']:
        raise SystemExit('Some browser-decoded images were missing visible attribution or did not display in the reader')
