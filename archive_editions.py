"""Write static edition snapshots and a compact searchable date index."""
import argparse
import json
import subprocess
from datetime import date
from pathlib import Path
from tempfile import NamedTemporaryFile


def edition_date(edition):
    if not isinstance(edition, dict) or not isinstance(edition.get('stories'), list):
        raise ValueError('Invalid edition structure')
    day = edition.get('date')
    if not isinstance(day, str) or date.fromisoformat(day).isoformat() != day:
        raise ValueError('Invalid edition date')
    return day


def write_json(path, data):
    with NamedTemporaryFile(mode='w', encoding='utf-8', dir=path.parent, delete=False) as file:
        temporary = Path(file.name)
        try:
            json.dump(data, file, ensure_ascii=False, separators=(',', ':'), allow_nan=False)
            file.write('\n')
            file.close()
            temporary.replace(path)
        finally:
            temporary.unlink(missing_ok=True)


def historical_editions(root):
    def git(*args):
        return subprocess.check_output(['git', '-C', str(root), *args], encoding='utf-8')

    commits = git('log', '--format=%H', '--', 'news.json').splitlines()
    for commit in commits:
        files = git('ls-tree', '--name-only', commit, 'news.json')
        if not files:
            continue
        try:
            edition = json.loads(git('show', f'{commit}:news.json'))
            edition_date(edition)
        except ValueError as error:
            print(f'Archive skipped {commit[:12]}: {error}')
            continue
        if edition['stories']:
            yield edition


def index_entry(edition, file):
    stories = edition['stories']
    categories = sorted({
        str(story.get('category_id') or story.get('category'))
        for story in stories if story.get('category_id') or story.get('category')
    })
    tags = sorted({
        tag for story in stories for tag in (story.get('tags') or [])
        if isinstance(tag, str)
    })
    return {'path': file, 'stories': len(stories), 'categories': categories,
            'tags': tags, 'demo': edition.get('demo') is True}


def build_archive(root, backfill=False):
    current = json.loads((root / 'news.json').read_text(encoding='utf-8'))
    today = edition_date(current)
    folder = root / 'archive'
    folder.mkdir(exist_ok=True)
    index = folder / 'index.json'

    # Before the current edition is committed, HEAD still contains yesterday's
    # edition. On the first run include earlier recoverable dates as well.
    history = historical_editions(root)
    if index.exists() and not backfill:
        history = (edition for edition in [next(history, None)] if edition)
    for edition in history:
        day = edition_date(edition)
        path = folder / f'{day}.json'
        if day == today or path.exists():
            continue
        snapshot = {key: value for key, value in edition.items() if key != 'seen_urls'}
        write_json(path, snapshot)

    entries = {}
    for path in sorted(folder.glob('????-??-??.json')):
        edition = json.loads(path.read_text(encoding='utf-8'))
        day = edition_date(edition)
        if path.stem != day:
            raise ValueError(f'Archive date mismatch in {path.name}')
        entries[day] = index_entry(edition, path.name)
    entries[today] = index_entry(current, '../news.json')
    write_json(index, {'version': 1, 'editions': entries})
    print(f'Archive index: {len(entries)} dates, current edition {today}')
    return entries


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--root', type=Path, default=Path(__file__).resolve().parent)
    parser.add_argument('--backfill', action='store_true', help='Populate missing dates from Git history')
    args = parser.parse_args()
    build_archive(args.root, args.backfill)
