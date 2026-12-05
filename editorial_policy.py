"""Read the editable editorial settings embedded in EDITORIAL_POLICY.md."""
import json
import re
import sys
from pathlib import Path

POLICY_PATH = Path(__file__).with_name('EDITORIAL_POLICY.md')
CATEGORIES = ('hard_news', 'hot_topics', 'personal_interests', 'discoveries', 'features')
TERM_GROUPS = (
    'feature_signals', 'expiring_signals', 'interests', 'original', 'discovery',
    'essential', 'low_value', 'routine', 'hot_topics', 'urgent', 'in_depth',
)


def load_policy(path=POLICY_PATH):
    try:
        markdown = Path(path).read_text(encoding='utf-8')
        blocks = re.findall(r'^\x60{3}json\s*\n(.*?)^\x60{3}[ \t]*$', markdown, re.M | re.S)
        if len(blocks) != 1:
            raise ValueError('expected exactly one fenced JSON settings block')
        settings = json.loads(blocks[0], object_pairs_hook=unique_fields)
        validate(settings)
    except (OSError, ValueError, TypeError) as error:
        raise ValueError(f'Editorial policy {path}: {error}') from error
    return markdown, settings


def unique_fields(pairs):
    fields = {}
    for key, value in pairs:
        if key in fields:
            raise ValueError(f'duplicate setting {key}')
        fields[key] = value
    return fields


def validate(settings):
    def integer(key, minimum, maximum):
        value = settings.get(key)
        if type(value) is not int or not minimum <= value <= maximum:
            raise ValueError(f'{key} must be an integer between {minimum} and {maximum}')

    if not isinstance(settings, dict):
        raise ValueError('settings must be a JSON object')
    integer('version', 1, 1)
    integer('daily_target', 1, 200)
    integer('image_target', 1, 20)
    integer('publisher_cap', 1, 200)
    integer('current_hours', 1, 168)
    integer('breaking_hours', 1, settings['current_hours'])
    integer('maximum_years', 1, 10)
    integer('preferred_years', 1, settings['maximum_years'])
    overlap = settings.get('duplicate_similarity')
    if type(overlap) not in (int, float) or not 0 < overlap <= 1:
        raise ValueError('duplicate_similarity must be greater than zero and at most one')
    categories = settings.get('categories')
    if not isinstance(categories, dict) or set(categories) != set(CATEGORIES):
        raise ValueError('categories must contain the five documented IDs')
    for key, category in categories.items():
        if (
            not isinstance(category, dict)
            or not isinstance(category.get('label'), str) or not category['label'].strip()
            or type(category.get('weight')) is not int or not 1 <= category['weight'] <= 100
            or type(category.get('minimum_score')) is not int
            or not 1 <= category['minimum_score'] <= 100
        ):
            raise ValueError(f'{key} needs a label, a positive integer weight, and a minimum score of 1–100')
    terms = settings.get('terms')
    if not isinstance(terms, dict) or set(terms) != set(TERM_GROUPS):
        raise ValueError('terms must contain the documented keyword groups')
    for key, values in terms.items():
        if not isinstance(values, list) or not values or any(
            not isinstance(value, str) or not value.strip() for value in values
        ):
            raise ValueError(f'terms.{key} must be a nonempty list of phrases')
        if len({value.strip().casefold() for value in values}) != len(values):
            raise ValueError(f'terms.{key} contains duplicate phrases')


def allocation(policy):
    """Allocate an integer target by weight using the largest remainders."""
    weights = {key: policy['categories'][key]['weight'] for key in CATEGORIES}
    total_weight = sum(weights.values())
    divisions = {
        key: divmod(policy['daily_target'] * weight, total_weight)
        for key, weight in weights.items()
    }
    slots = {key: count for key, (count, _) in divisions.items()}
    remaining = policy['daily_target'] - sum(slots.values())
    for key in sorted(slots, key=lambda key: divisions[key][1], reverse=True)[:remaining]:
        slots[key] += 1
    return slots


if __name__ == '__main__':
    try:
        markdown, policy = load_policy()
    except ValueError as error:
        sys.exit(str(error))
    print(json.dumps({'markdown': markdown, 'settings': policy, 'allocation': allocation(policy)}))
