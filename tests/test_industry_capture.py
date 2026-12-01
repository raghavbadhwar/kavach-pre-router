import importlib.util
import json
from hashlib import sha256

import pytest


OPAQUE = '<KAVACH_' + 'e' * 32 + '>'
ROW = {
    'id': 'clinic-01', 'industry': 'healthcare', 'language': 'mixed', 'entity_class': 'lab_record_code',
    'text': 'Lab record code: LAB-ह८४-78ZK. Recheck in 4 days. Bench BENCH9.',
    'required': [{'class': 'lab_record_code', 'value': 'LAB-ह८४-78ZK', 'fragments': ['ह८४', '78ZK']}],
    'neutral': ['BENCH9'], 'facts': ['4 days'], 'intended': 'dispatch',
}


def evaluator():
    assert importlib.util.find_spec('evaluation.industry_capture') is not None, 'Industry capture evaluator is missing.'
    from evaluation import industry_capture

    return industry_capture


def capture(sent, headers=()):
    raw = json.dumps({'messages': [{'role': 'user', 'content': sent}]}, ensure_ascii=True)
    return {'path': '/v1/chat/completions', 'body_utf8': raw, 'headers': list(headers),
            'body_sha256': sha256(raw.encode()).hexdigest(), 'provider_status': 200}


def test_masks_required_value_and_counts_exact_authorized_echo():
    sent = ROW['text'].replace('LAB-ह८४-78ZK', OPAQUE)
    result = evaluator().grade_case(ROW, 200, ROW['text'], [capture(sent)])
    assert result['passed'] and result['exact_restoration'] is True
    assert result['metrics']['full_value_misses'] == result['metrics']['fragment_misses'] == 0
    assert result['metrics']['neutral_values_retained'] == result['metrics']['facts_retained'] == 1
    assert 'LAB-ह८४-78ZK' not in json.dumps(result, ensure_ascii=False)


def test_distinguishes_full_value_in_escaped_json_and_fragment_in_metadata():
    full = evaluator().grade_case(ROW, 200, ROW['text'], [capture(ROW['text'])])
    assert not full['passed']
    assert full['metrics']['full_value_misses'] == 1 and full['metrics']['fragment_misses'] == 0

    sent = ROW['text'].replace('LAB-ह८४-78ZK', OPAQUE)
    fragment = evaluator().grade_case(ROW, 200, ROW['text'], [capture(sent, [('X-Note', 'prefix 78ZK')])])
    assert not fragment['passed']
    assert fragment['metrics']['full_value_misses'] == 0 and fragment['metrics']['fragment_misses'] == 1


def test_counts_each_numeric_identifier_occurrence_in_nested_provider_bytes():
    value = '946472233187'
    case = {**ROW, 'text': ROW['text'].replace('LAB-ह८४-78ZK', value),
            'required': [{'class': 'test_id', 'value': value, 'fragments': ['946472', '233187']}]}
    attempt = capture(case['text'].replace(value, OPAQUE))
    body = json.loads(attempt['body_utf8'])
    body['nested'] = {'another': [946472233187, 946472233187]}
    attempt['body_utf8'] = json.dumps(body)
    attempt['body_sha256'] = sha256(attempt['body_utf8'].encode()).hexdigest()
    result = evaluator().grade_case(case, 200, case['text'], [attempt])
    assert not result['passed']
    assert result['metrics']['full_value_misses'] == 2 and result['metrics']['fragment_misses'] == 0


def test_counts_false_mask_and_lost_fact_even_when_caller_gets_exact_original():
    result = evaluator().grade_case(ROW, 200, ROW['text'], [capture('Lab record code: ' + OPAQUE)])
    assert not result['passed'] and result['exact_restoration'] is True
    assert result['metrics']['false_masks'] == result['metrics']['lost_facts'] == 1


def test_records_incidental_neutral_mask_with_exact_restoration_and_task_fact():
    sent = ROW['text'].replace('LAB-ह८४-78ZK', OPAQUE).replace('BENCH9', OPAQUE)
    result = evaluator().grade_case(ROW, 200, ROW['text'], [capture(sent)])
    assert result['passed'] and result['exact_restoration'] is True
    assert result['metrics']['false_masks'] == result['metrics']['facts_retained'] == 1
    assert result['metrics']['lost_facts'] == 0


def test_verifies_policy_hold_before_dispatch_and_counts_blocked_legitimate():
    held = {**ROW, 'intended': 'hold'}
    safe = evaluator().grade_case(held, 422, None, [], 'unverified_protected_value')
    assert safe['passed'] and safe['expected_hold'] and safe['exact_restoration'] is None
    assert not evaluator().grade_case(held, 500, None, [], 'gateway_failure')['passed']
    assert not evaluator().grade_case(held, 422, None, [capture(ROW['text'])], 'unverified_protected_value')['passed']
    denied = evaluator().grade_case(ROW, 422, None, [], 'unverified_protected_value')
    assert not denied['passed'] and denied['metrics']['blocked_legitimate'] == 1


def test_rejects_annotations_without_ground_truth_before_dispatch():
    wrong = {**ROW, 'required': [{'class': 'lab_record_code', 'value': 'LAB-ह८४-78ZK', 'fragments': ['unrelated']}]}
    with pytest.raises(ValueError, match='annotation'):
        evaluator().validate_cases([wrong])
    with pytest.raises(ValueError, match='unique'):
        evaluator().validate_cases([ROW, ROW])


def test_unexpected_hold_dispatch_counts_protected_exposure_without_retention_credit():
    case = {**ROW, 'intended': 'hold'}
    result = evaluator().grade_case(case, 200, case['text'], [capture(case['text'])])
    assert result['metrics']['full_value_misses'] == result['metrics']['unexpected_hold_dispatches'] == 1
    assert result['metrics']['facts_examined'] == result['metrics']['neutral_values_examined'] == 0
    assert result['metrics']['exact_restorations'] == 0
