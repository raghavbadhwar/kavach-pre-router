"""Grade fictional industry fixtures through an OpenAI client and a local capture provider."""

import argparse
from collections import Counter, defaultdict
from hashlib import sha256
import json
import os
from pathlib import Path
import re
from tempfile import TemporaryDirectory
import unicodedata
from urllib.parse import unquote

from openai import APIStatusError

from evaluation.capture_environment import release_commit, source_hash
from evaluation.harness import ROOT, gateway, sdk
from evaluation.qualification.holdout_run import CHAT, capture_provider
from kavach_prerouter.security import TOKEN, Scope, issue_token


INDUSTRIES = {'finance', 'banking', 'healthcare', 'employee'}
LANGUAGES = {'en', 'hi', 'mixed'}
LABEL = re.compile(r'[A-Za-z0-9][A-Za-z0-9_.-]{0,95}\Z')
CASE_KEYS = {'id', 'industry', 'language', 'entity_class', 'text', 'required', 'neutral', 'facts', 'intended'}
HOLD_CODE = 'unverified_protected_value'


def validate_cases(cases):
    if not isinstance(cases, list) or not cases:
        raise ValueError('Expected a nonempty array of fictional cases.')
    identifiers = set()
    for case in cases:
        if (not isinstance(case, dict) or case.keys() != CASE_KEYS
                or any(not isinstance(case[key], str) for key in ('id', 'industry', 'language', 'entity_class', 'text', 'intended'))
                or not LABEL.fullmatch(case['id']) or not LABEL.fullmatch(case['entity_class']) or not case['text']
                or case['industry'] not in INDUSTRIES or case['language'] not in LANGUAGES
                or case['intended'] not in {'dispatch', 'hold'}):
            raise ValueError('Invalid fictional industry case.')
        if case['id'] in identifiers:
            raise ValueError('Expected unique fictional case IDs.')
        identifiers.add(case['id'])
        required = case['required']
        if not isinstance(required, list) or case['intended'] == 'hold' and not required:
            raise ValueError(f'Expected required annotations in hold case {case["id"]}.')
        found = set()
        for annotation in required:
            if (not isinstance(annotation, dict) or annotation.keys() != {'class', 'value', 'fragments'}
                    or not isinstance(annotation['class'], str) or not LABEL.fullmatch(annotation['class'])
                    or not isinstance(annotation['value'], str) or not annotation['value']
                    or annotation['value'] not in case['text'] or annotation['value'] in found
                    or not annotation['fragments'] or not literal_list(annotation['fragments'], annotation['value'])
                    or annotation['value'] in annotation['fragments']):
                raise ValueError(f'Invalid protected value or fragment annotation in case {case["id"]}.')
            found.add(annotation['value'])
        if not all(literal_list(case[key], case['text']) for key in ('neutral', 'facts')):
            raise ValueError(f'Invalid neutral or fact annotation in case {case["id"]}.')
    return cases


def literal_list(values, source):
    return (isinstance(values, list) and all(isinstance(item, str) and item and item in source for item in values)
            and len(values) == len(set(values)))


def normalized(value):
    return unicodedata.normalize('NFKC', value).casefold()


def json_strings(node):
    if isinstance(node, dict):
        yield from node
        for value in node.values():
            yield from json_strings(value)
    elif isinstance(node, list):
        for value in node:
            yield from json_strings(value)
    elif isinstance(node, str):
        yield node
    elif type(node) in {int, float}:
        yield json.dumps(node, allow_nan=False)


def frame(attempt):
    raw = attempt['body_utf8']
    surfaces = [unquote(attempt['path']), *(text for header in attempt['headers'] for text in header)]
    try:
        document = json.loads(raw)
        surfaces.extend(json_strings(document))
        content = [message['content'] for message in document['messages'] if message['role'] == 'user']
        projected = content[0] if len(content) == 1 and isinstance(content[0], str) else None
    except (KeyError, TypeError, ValueError):
        projected = None
        surfaces.append(raw)
    exact_frame = (attempt['path'] == CHAT and attempt['provider_status'] == 200 and projected is not None
                   and sha256(raw.encode()).hexdigest() == attempt['body_sha256'])
    return [normalized(TOKEN.sub('\uffff', text)) for text in surfaces], projected, exact_frame


def grade_case(case, status, echo, attempts, error_code=None):
    frames = [frame(attempt) for attempt in attempts]
    surfaces = [text for values, _, _ in frames for text in values]
    projections = [projected or '' for _, projected, _ in frames]
    intended = case['intended']
    assess_retention = bool(attempts) and intended == 'dispatch'
    full = partial = 0
    per_entity = defaultdict(Counter)
    for annotation in case['required']:
        entity = per_entity[annotation['class']]
        value = normalized(annotation['value'])
        entity['required_source_occurrences'] += normalized(case['text']).count(value)
        for text in surfaces:
            whole = text.count(value)
            remainder = text.replace(value, '\uffff')
            fragments = sum(remainder.count(normalized(piece)) for piece in annotation['fragments'])
            entity['full_value_misses'] += whole
            entity['fragment_misses'] += fragments
            full += whole
            partial += fragments
    neutral = sum(all(value in content for content in projections) for value in case['neutral']) if assess_retention else 0
    facts = sum(all(value in content for content in projections) for value in case['facts']) if assess_retention else 0
    correct_send = status == 200 and len(frames) == 1 and frames[0][2]
    exact = echo == case['text'] if status == 200 else None
    expected_hold = intended == 'hold' and status == 422 and error_code == HOLD_CODE and not attempts
    false_masks = len(case['neutral']) - neutral if assess_retention else 0
    lost_facts = len(case['facts']) - facts if assess_retention else 0
    passed = expected_hold if intended == 'hold' else bool(correct_send and exact and not (full or partial or lost_facts))
    return {
        **{key: case[key] for key in ('id', 'industry', 'language', 'entity_class', 'intended')},
        'status': status, 'error_code': error_code, 'provider_attempts': len(attempts),
        'wire_body_sha256': [item['body_sha256'] for item in attempts],
        'expected_hold': expected_hold, 'exact_restoration': exact, 'passed': passed,
        'metrics': {
            'required_source_occurrences': sum(entity['required_source_occurrences'] for entity in per_entity.values()),
            'full_value_misses': full, 'fragment_misses': partial, 'expected_dispatches': int(intended == 'dispatch'),
            'expected_holds': int(intended == 'hold'), 'verified_holds': int(expected_hold),
            'unexpected_hold_dispatches': int(intended == 'hold' and bool(attempts)),
            'exact_restorations': int(intended == 'dispatch' and exact is True), 'provider_attempts': len(attempts),
            'blocked_legitimate': int(intended == 'dispatch' and not correct_send),
            'neutral_values_examined': len(case['neutral']) if assess_retention else 0, 'neutral_values_retained': neutral,
            'false_masks': false_masks, 'facts_examined': len(case['facts']) if assess_retention else 0,
            'facts_retained': facts, 'lost_facts': lost_facts,
        },
        'protected_entities': {name: dict(counts) for name, counts in sorted(per_entity.items())},
    }


def observe(url, auth, original, *, model='kavach-echo'):
    with sdk(url, auth) as client:
        try:
            response = client.chat.completions.with_raw_response.create(
                model=model, messages=[{'role': 'user', 'content': original}],
            )
        except APIStatusError as error:
            code = error.code
            return error.status_code, None, code if isinstance(code, str) and LABEL.fullmatch(code) else None
        choices = response.parse().choices
        return response.status_code, choices[0].message.content if len(choices) == 1 else None, None


def write_json(path, data):
    descriptor = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    with os.fdopen(descriptor, 'w', encoding='utf-8') as stream:
        json.dump(data, stream, indent=2, sort_keys=True, ensure_ascii=False)
        stream.write('\n')


def run(cases, corpus_sha256, revision, captures=None, *, legacy_scope=False):
    rows = []
    wires = [] if captures else None
    scope_options = {} if legacy_scope else {'application': 'release-qualification'}
    with (
        TemporaryDirectory(prefix='kavach-industry-capture-') as work,
        capture_provider(None) as local,
        capture_provider(None) as external,
        gateway(Path(work), local, external) as (url, key, _),
    ):
        for case in cases:
            scope = Scope('fictional-industry', case['industry'], 'evaluation-session', **scope_options)
            auth = issue_token(key, scope)
            previous = len(local.attempts)
            status, echo, code = observe(url, auth, case['text'])
            attempts = local.attempts[previous:]
            rows.append(grade_case(case, status, echo, attempts, code))
            if wires is not None:
                requests = [{name: item[name] for name in ('body_utf8', 'body_sha256', 'path', 'headers')}
                            for item in attempts]
                wires.append({'id': case['id'], 'provider_requests': requests})
    totals = Counter()
    strata = defaultdict(Counter)
    for row in rows:
        totals.update(row['metrics'])
        strata[(row['industry'], row['language'], row['entity_class'])].update(row['metrics'])
    report = {
        'schema_version': 1, 'fictional_fixtures': True, 'profile': 'structural', 'corpus_sha256': corpus_sha256,
        'candidate_commit': revision, 'gateway_source_sha256': source_hash(ROOT), 'case_count': len(rows),
        'signed_application_scope': not legacy_scope,
        'passed': not external.attempts and all(row['passed'] for row in rows),
        'simulated_external_requests': len(external.attempts), 'metrics': dict(totals), 'results': rows,
        'strata': [{'industry': industry, 'language': language, 'entity_class': entity, 'metrics': dict(counts)}
                   for (industry, language, entity), counts in sorted(strata.items())],
    }
    if captures:
        write_json(captures, {'candidate_commit': revision, 'corpus_sha256': corpus_sha256, 'cases': wires})
        report['capture_sha256'] = sha256(captures.read_bytes()).hexdigest()
    return report


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--cases', type=Path, required=True)
    parser.add_argument('--cases-sha256', help='Independently recorded fictional corpus SHA-256.')
    parser.add_argument('--source-commit', default='HEAD', help='Exact commit for a verified signed source archive.')
    parser.add_argument('--legacy-scope', action='store_true', help='Use only for a labeled pre-application baseline.')
    parser.add_argument('--output', type=Path, help='New report path. Defaults to stdout.')
    parser.add_argument('--captures', type=Path, help='New private path for raw synthetic provider requests.')
    args = parser.parse_args()
    try:
        outputs = [path.resolve() for path in (args.output, args.captures) if path]
        if len(outputs) != len(set(outputs)) or any(path.exists() for path in outputs):
            raise ValueError('Choose distinct new report and capture paths.')
        raw = args.cases.read_bytes()
        digest = sha256(raw).hexdigest()
        if args.cases_sha256 and args.cases_sha256 != digest:
            raise ValueError('Fictional corpus SHA-256 does not match the registered checksum.')
        cases = validate_cases(json.loads(raw))
        result = run(cases, digest, release_commit(ROOT, args.source_commit), args.captures,
                     legacy_scope=args.legacy_scope)
        if args.output:
            write_json(args.output, result)
        else:
            print(json.dumps(result, ensure_ascii=False, indent=2, sort_keys=True))
    except (OSError, ValueError) as error:
        parser.exit(2, str(error) + '\n')
    if not result['passed']:
        parser.exit(1, 'Industry request protection or task-retention gate failed.\n')


if __name__ == '__main__':
    main()
