"""Measure a local-only monkeypatch of large ASCII validation in full assist paths."""
import argparse
import json
import platform
import statistics
import tempfile
import time
from pathlib import Path

import kavach_prerouter.codex_privacy as privacy
from evaluation.native.prototype import Validator
from kavach_prerouter.revocations import Revocations
from kavach_prerouter.security import Scope, Vault, authenticate, issue_token


def median_cpu_ms(call, samples):
    values = []
    for _ in range(samples):
        start = time.process_time_ns()
        call()
        values.append((time.process_time_ns() - start) / 1e6)
    return statistics.median(values)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('library')
    parser.add_argument('--rounds', type=int, default=7)
    parser.add_argument('--samples', type=int, default=10)
    args = parser.parse_args()
    if args.rounds < 1 or args.samples < 1:
        parser.error('rounds and samples must be positive')
    validator = Validator(args.library)
    if validator.native is None:
        parser.error('Unable to load native library')
    original = privacy.validate_text

    def threshold(text, *, pdf=False):
        if len(text) >= 4096 and text.isascii():
            return validator.validate(text, pdf=pdf)
        return original(text, pdf=pdf)

    results = []
    with tempfile.TemporaryDirectory(prefix='kavach-native-full-') as directory:
        root = Path(directory)
        ledger = Revocations.initialize(root / 'revocations.sqlite')
        try:
            key = b's' * 32
            claims = Scope('synthetic-tenant', 'synthetic-matter', 'synthetic-session', domain='privacy',
                           task='assist', actor='synthetic-actor', application='personal',
                           capabilities=frozenset({'submit', 'reveal'}))
            scope = authenticate(key, 'Bearer ' + issue_token(key, claims, revocations=ledger), ledger)
            vault = Vault(root / 'vault.db', b'v' * 32, revocations=ledger)
            release = 'assist-benchmark'
            for rows in (144, 288):
                for distinct in (False, True):
                    source = '\n'.join(f'Please contact person.{i if distinct else 0:04}@example.invalid about the meeting.'
                                       for i in range(rows))
                    mask = lambda: privacy.mask_prompt(scope, release, source, [], vault, allow_history=True)
                    masked = mask()
                    reply = lambda: privacy.check_reply(scope, release, masked, masked, vault)
                    assert reply()['answer'] == source
                    records = {'control': {'mask': [], 'reply': []}, 'native': {'mask': [], 'reply': []}}
                    for iteration in range(args.rounds):
                        order = ('control', 'native') if iteration % 2 == 0 else ('native', 'control')
                        for kind in order:
                            privacy.validate_text = original if kind == 'control' else threshold
                            assert mask() == masked and reply()['answer'] == source
                            records[kind]['mask'].append(median_cpu_ms(mask, args.samples))
                            records[kind]['reply'].append(median_cpu_ms(reply, args.samples))
                    item = {'source_bytes': len(source.encode()), 'masked_bytes': len(masked.encode()),
                            'occurrences': rows, 'distinct': distinct, 'round_medians_ms': records}
                    for method in ('mask', 'reply'):
                        a = statistics.median(records['control'][method])
                        b = statistics.median(records['native'][method])
                        item[method] = {'control_median_ms': round(a, 3), 'native_median_ms': round(b, 3),
                                        'change_percent': round((b / a - 1) * 100, 1)}
                    results.append(item)
        finally:
            privacy.validate_text = original
            ledger.close()
    print(json.dumps({'python': platform.python_version(), 'rounds': args.rounds, 'samples': args.samples,
                      'method': 'CPU time; warmed same scope; alternate order; median of round medians',
                      'results': results}, indent=2))


if __name__ == '__main__':
    main()
