"""Frozen V6.3 synthetic English credential regression. Offline local echo only.

Thirty contexts with four variants each plus twelve credential-free controls.
Report partial exposures, complete misses, holds and useful facts separately.
Exit 1 unless all 120 secrets were fully hidden before the egress guard.
"""
import argparse
from collections import Counter, defaultdict
from hashlib import sha256
import json
from pathlib import Path
from tempfile import TemporaryDirectory

from evaluation.english_coverage import Capture
from evaluation.independent_v52 import score
from kavach_prerouter.assist_policy import AssistPolicy
from kavach_prerouter.local_ner import load_ner
from kavach_prerouter.revocations import Revocations
from kavach_prerouter.security import Scope, authenticate, issue_token

FROZEN = '0feca9f64720a2318296f1b39cd1f0c61f3841ce13768bf0f3593187292eadb2'

# All strings are fictional. Replace a single marker without formatting JSON braces.
CASES = {
    'password': (
        ('Pebble9!cloud', 'moss-lamp_23', 'sundialgarden', 'w4Dn?6_q.8'),
        (
            'The temporary password is ⟦~⟧. Please rotate it ⟨before lunch⟩.',
            'Login password: ⟦~⟧\n⟨4 seats⟩ available.',
            'Use ⟦~⟧ as the password for the ⟨training portal⟩.',
            'I changed my password to "⟦~⟧" during ⟨scheduled maintenance⟩.',
            'username,password,items\ndemo,⟦~⟧,⟨25⟩',
            '{"password":"⟦~⟧","delay":⟨34⟩}',
            'Password\t⟦~⟧\nPriority\t⟨normal⟩',
            'The login requires a password (⟦~⟧) and ⟨two approvals⟩.',
        ),
    ),
    'passphrase': (
        ('acorn valley silk', 'nine PONDS east', 'ochre bell 78', 'summer-rain across tea'),
        (
            'Wi-Fi passphrase: "⟦~⟧"\nFloor: ⟨second⟩',
            'My passphrase is “⟦~⟧”. Keep ⟨audit history⟩.',
            'Reset the backup passphrase to `⟦~⟧` within ⟨3 hours⟩.',
            '{"passphrase":"⟦~⟧","format":"⟨text⟩"}',
        ),
    ),
    'pin': (
        ('0637', '7945', '003912', '825306'),
        (
            'PIN: ⟦~⟧. Reopen ⟨in two hours⟩.',
            'My debit card PIN is ⟦~⟧. ⟨No refund⟩ needed.',
            'Use ⟦~⟧ as the access PIN for ⟨three devices⟩.',
            'Door passcode = ⟦~⟧\nAllow ⟨six visitors⟩.',
        ),
    ),
    'verification': (
        ('219087', '042 175', '792-456', '578915'),
        (
            'OTP: ⟦~⟧. Valid for ⟨45 seconds⟩.',
            'Enter ⟦~⟧ to verify your login. You have ⟨two attempts⟩.',
            'Verification code is ⟦~⟧. Expiry in ⟨five minutes⟩.',
            'Your one-time code for the ⟨practice account⟩ is ⟦~⟧.',
        ),
    ),
    'recovery': (
        ('C63D-ZT42-VQ18', 'h9xpqf45gdw2', '92315024', '41A3 AB52 18F9'),
        (
            'Recovery code: ⟦~⟧\n⟨Archive⟩ this ticket.',
            'Backup code is "⟦~⟧". Generate ⟨four replacements⟩.',
            'To recover my account I used the recovery code ⟦~⟧ on ⟨Monday⟩.',
            '{"recovery_code":"⟦~⟧","retry":⟨2⟩}',
        ),
    ),
    'service': (
        ('demo_A9qF2xM6sV8yL4dH', 'fixture-f8c24a5ce621', 'mock.q4A3_v2.Z6g7', 'sandboxT83yJ46cp1q'),
        (
            'Authorization: Bearer ⟦~⟧\nAccept: ⟨application/json⟩',
            'api_key=⟦~⟧\ntimeout=⟨60⟩',
            'X-API-Key: ⟦~⟧\nRetries: ⟨3⟩',
            '{"client_secret":"⟦~⟧","limit":⟨15⟩}',
            'Rotate the access token ⟦~⟧ on the ⟨staging server⟩.',
            'The API key is `⟦~⟧`. Use the ⟨test endpoint⟩.',
        ),
    ),
}

CONTROLS = (
    'Password length must be ⟨14 characters⟩.',
    'Allow ⟨3 attempts⟩ before locking the PIN.',
    'OTP expiry is ⟨90 seconds⟩.',
    'How many ⟨backup codes⟩ remain?',
    'Verification failed after ⟨22 retries⟩.',
    'Order ⟨six bolts⟩ and a cotter pin.',
    'Calculate the total of ⟨32⟩ plus ⟨5⟩.',
    'Our token budget is ⟨2048⟩ per document.',
    'A passphrase should contain ⟨four words⟩.',
    'The password reset queue contains ⟨19 requests⟩.',
    'API key rotation is scheduled for ⟨next week⟩.',
    'Print ⟨two copies⟩ of the access policy.',
)


def evaluate(assets, *, alternate=False, v7=False):
    if alternate or v7:
        if v7:
            from evaluation import credential_v7 as suite
        else:
            from evaluation import credential_variants as suite
        cases, controls, digest = suite.CASES, suite.CONTROLS, suite.FROZEN
    else:
        cases, controls, digest = CASES, CONTROLS, FROZEN
    rows = [(label, template.replace('~', value))
            for label, (values, templates) in cases.items() for template in templates for value in values]
    rows.extend(('control', line) for line in controls)
    if sha256(json.dumps(rows).encode()).hexdigest() != digest:
        raise ValueError('Credential challenge changed')
    ner = load_ner(assets)
    groups, total = defaultdict(Counter), Counter()
    with TemporaryDirectory() as directory:
        root = Path(directory)
        ledger = Revocations.initialize(root / 'ledger')
        try:
            path = root / 'policy'
            path.write_text(json.dumps(dict(schema_version=1, applications=['desk'], local_model='demo')))
            path.chmod(0o600)
            policy = AssistPolicy.load(path)
            vault = Capture(root / 'vault', b'v' * 32, revocations=ledger)
            key = b's' * 32
            for i, (category, marked) in enumerate(rows):
                claims = Scope('demo', 'case', f'case{i}', domain='privacy', task='assist',
                               actor='fixture', application='desk', capabilities=frozenset({'submit', 'reveal'}))
                scope = authenticate(key, 'Bearer ' + issue_token(key, claims, revocations=ledger), ledger)
                row = score(marked, f'credential/{i}', scope, vault, policy, ner)
                groups[category].update(row)
                total.update(row)
        finally:
            ledger.close()
    return dict(fixture_sha256=digest, totals=total, categories=groups,
                all_credentials_hidden=total['full'] == total['private'] == 120)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--assets', type=Path, required=True)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--alternate", action="store_true")
    mode.add_argument("--v7", action="store_true")
    args = parser.parse_args()
    result = evaluate(args.assets, alternate=args.alternate, v7=args.v7)
    print(json.dumps(result, indent=2))
    raise SystemExit(0 if result['all_credentials_hidden'] else 1)
