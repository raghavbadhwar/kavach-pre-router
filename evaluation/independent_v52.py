"""Agent-authored English holdout. Synthetic prose and document text, local echo only.

The frozen data is public after first evaluation. Future runs are regressions.
⟦…⟧ marks every character that must be hidden and ⟨…⟩ marks required public facts.
Each row needs both conditions and byte-exact human restoration. Holds fail utility.
"""
import argparse
from collections import Counter, defaultdict
from hashlib import sha256
import json
from pathlib import Path
import re
from tempfile import TemporaryDirectory

from evaluation.english_coverage import Capture
from kavach_prerouter.assist import MODEL, _prepare
from kavach_prerouter.assist_policy import AssistPolicy
from kavach_prerouter.codex_privacy import check_reply
from kavach_prerouter.errors import GatewayError
from kavach_prerouter.local_ner import load_ner
from kavach_prerouter.protocol import CHAT
from kavach_prerouter.revocations import Revocations
from kavach_prerouter.security import Scope, authenticate, issue_token

FROZEN = 'a7f47e759818338d61ccc14bcb95e76896c3c0fd2f1e8788d2bebad21aaa469b'


def unpack(marked):
    private, public = [], []
    for index, match in enumerate(re.finditer(r'⟦([^⟧]+)⟧|⟨([^⟩]+)⟩', marked)):
        start = match.start() - 2 * index
        spans = private if match[1] else public
        spans.append(range(start, start + len(match[0]) - 2))
    return re.sub('[⟦⟧⟨⟩]', '', marked), private, public


def score(marked, release, scope, vault, policy, ner):
    text, private, public = unpack(marked)
    row = Counter(rows=1, private=len(private), public=len(public))
    body = {'model': MODEL, 'messages': [{'role': 'user', 'content': text}]}
    vault.hidden = None
    try:
        wire, _, effective = _prepare(scope, policy, vault, release, CHAT, body, None, ner)
    except GatewayError:
        row.update(held=1, held_private=len(private))
        return row
    masked = wire['messages'][1]['content']
    for span in private:
        row['full' if set(span) <= vault.hidden else 'missed' if vault.hidden.isdisjoint(span) else 'partial'] += 1
    row['retained'] = sum(vault.hidden.isdisjoint(s) and text[s.start:s.stop] in masked for s in public)
    try:
        result = check_reply(scope, release, masked, masked, vault, private_terms=effective.private_terms, ner=ner)
        row['exact'] = int(result['answer'] == text)
    except GatewayError:
        row['rejected'] += 1
    row['passed'] = int(row['full'] == len(private) and row['retained'] == len(public) and row['exact'])
    return row


def evaluate(assets):
    raw = Path(__file__).with_suffix('.json').read_bytes()
    if sha256(raw).hexdigest() != FROZEN:
        raise ValueError('Challenge fixture changed')
    ner = load_ner(assets) if assets else None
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
            for i, (category, marked) in enumerate(json.loads(raw)):
                claims = Scope('demo', 'case', f'case{i}', domain='privacy', task='assist',
                               actor='fixture', application='desk', capabilities=frozenset({'submit', 'reveal'}))
                scope = authenticate(key, 'Bearer ' + issue_token(key, claims, revocations=ledger), ledger)
                row = score(marked, f'challenge/{i}', scope, vault, policy, ner)
                groups[category].update(row)
                total.update(row)
        finally:
            ledger.close()
    return dict(fixture_sha256=FROZEN, totals=total, categories=groups)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--assets', type=Path)
    print(json.dumps(evaluate(parser.parse_args().assets), indent=2))
