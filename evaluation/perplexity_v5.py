"""Standalone PII-Tracer span coverage on a pinned synthetic English diagnostic."""
import argparse
from collections import Counter, defaultdict
from hashlib import file_digest
import json
from pathlib import Path
from time import perf_counter

import torch
from safetensors.torch import load_file
from tokenizers import Tokenizer
from transformers import Qwen3Config, Qwen3Model


def verified(path, digest):
    with path.open("rb") as stream:
        if file_digest(stream, "sha256").hexdigest() != digest:
            raise ValueError("wrong file digest")
    return path


def decode(logits, transitions, offsets, text):
    # BIOES order in the checkpoint is O, then B/I/E/S per class.
    scores = logits[0].clone()
    scores[2::4] = scores[3::4] = -torch.inf
    back = []
    for token in logits[1:]:
        scores, previous = (scores[:, None] + transitions).max(0)
        back.append(previous)
        scores += token
    scores[1::4] = scores[2::4] = -torch.inf
    path = [int(scores.argmax())]
    for previous in reversed(back):
        path.append(int(previous[path[-1]]))
    covered = set()
    for tag, (left, right) in zip(reversed(path), offsets, strict=True):
        if not tag:
            continue
        if tag % 4 in (1, 0):
            start = left
        if tag % 4 in (3, 0):
            while start < right and text[start].isspace():
                start += 1
            while right > start and text[right - 1].isspace():
                right -= 1
            covered.update(range(start, right))
    return covered


@torch.inference_mode()
def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('directory', type=Path)
    parser.add_argument('page', type=Path)
    args = parser.parse_args()
    root = args.directory
    torch.set_num_threads(1)
    data = verified(args.page, '0111fbb4d284ee3d748eaf130674423c8328db0e43863f4f5fcf5ca5720114e8')
    rows = [item['row'] for item in json.loads(data.read_bytes())['rows']]
    config = verified(root / 'config.json', '7162c30da7009cfb9c9af6204782177ef6f5d88e2653fd87d6514308d97dcaa7')
    cfg = Qwen3Config(**json.loads(config.read_bytes())['backbone'])
    weights = verified(root / 'model.safetensors', 'f6204155ec540c9323f706e284110ee848b462f0325dc1ece5c7263fc517bbd0')
    params = load_file(weights)
    tokenizer = Tokenizer.from_file(str(verified(root / 'tokenizer.json',
        'cae14d1c8dda080f23792355b0692b826bf1f1da3c86ebc1b37548a391cf6526')))
    tokenizer.no_truncation()
    with torch.device('meta'):
        model = Qwen3Model(cfg)
    model.rotary_emb = type(model.rotary_emb)(config=cfg)
    model.load_state_dict({k.removeprefix('backbone.'): v for k, v in params.items()
                           if k.startswith('backbone.')}, assign=True)
    model.eval()
    edges = torch.zeros(37, 37).masked_fill(~params['viterbi.transition_mask'].bool(), -torch.inf)
    edges[:, 1::4] += params['viterbi.b_bias']
    edges[3::4] += params['viterbi.e_bias']

    def predict(text):
        tokens = tokenizer.encode(text, add_special_tokens=False)
        if not 0 < len(tokens.ids) <= 4096:
            raise ValueError('sequence out of bounds')
        hidden = model(torch.tensor([tokens.ids]), attention_mask={'full_attention': None},
                       is_causal=False, use_cache=False).last_hidden_state[0]
        logits = torch.nn.functional.linear(hidden.float(), params['token_cls_head.weight'],
                                            params['token_cls_head.bias'])
        if not logits.isfinite().all():
            raise ValueError('nonfinite logits')
        return decode(logits, edges, tokens.offsets, text)

    sample = "Hi, I'm Daniel Whitfield, you can reach me at daniels@meridiancap.com or 415-555-0123."
    if predict(sample) != set(range(8, 24)) | set(range(46, 69)) | set(range(73, 85)):
        raise ValueError('model card smoke mismatch')
    totals = Counter()
    labels = defaultdict(Counter)
    durations = []
    for row in rows:
        text = row['source_text']
        t = perf_counter()
        hidden = predict(text)
        durations.append((perf_counter() - t) * 1000)
        expected = set()
        for item in row['privacy_mask']:
            a, b = item['start'], item['end']
            if row['language'] != 'en' or text[a:b] != item['value'] or a >= b:
                raise ValueError('invalid reference')
            span = set(range(a, b))
            expected |= span
            key = 'full' if span <= hidden else 'partial' if span & hidden else 'missed'
            totals[key] += 1
            labels[item['label']][key] += 1
        totals['other_chars'] += len(text) - len(expected)
        totals['other_chars_hidden'] += len(hidden - expected)
    print(json.dumps(dict(rows=len(rows), totals=totals, by_label=labels, p95_ms=sorted(durations)[94]), indent=2))


if __name__ == '__main__':
    main()
