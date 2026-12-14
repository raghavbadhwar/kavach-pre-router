"""Train a small dilated token classifier on the local window_samples output."""
import argparse
from pathlib import Path

import numpy as np
import torch
from torch import nn
from torch.nn import functional as F

from kavach_prerouter.window_tagger import DILATIONS, EMBEDDINGS

WIDTH = sum(width for _, width in EMBEDDINGS)
CLASSES = 7
PADDING = -100


class Tagger(nn.Module):
    def __init__(self):
        super().__init__()
        self.emb = nn.ModuleList(nn.Embedding(size, width) for size, width in EMBEDDINGS)
        self.layers = nn.ModuleList(nn.Linear(3 * WIDTH, WIDTH) for _ in DILATIONS)
        self.out = nn.Linear(WIDTH, CLASSES)
        self.drop = nn.Dropout(0.14)
        for table in self.emb:
            nn.init.normal_(table.weight, std=0.25)

    def forward(self, x, valid):
        h = self.drop(torch.cat([table(x[:, :, i]) for i, table in enumerate(self.emb)], dim=-1))
        for layer, d in zip(self.layers, DILATIONS):
            h = h * valid[:, :, None]
            pad = F.pad(h, (0, 0, d, d))
            context = torch.cat([pad[:, :-2*d], h, pad[:, 2*d:]], dim=-1)
            h = h + self.drop(torch.relu(layer(context)))
        return self.out(h)


def batches(path):
    """Bucket by length to limit padding. Never join unrelated records."""
    with np.load(path, allow_pickle=False) as data:
        rows, sizes = data["tokens"], data["sizes"]
    if len(rows) != sizes.sum() or rows.shape[1] != len(EMBEDDINGS) + 1 or (sizes < 0).any():
        raise ValueError("Invalid token data")
    windows = [(a, min(a+256, b)) for b, n in zip(np.cumsum(sizes), sizes) for a in range(b-n, b, 256)]
    windows.sort(key=lambda pair: pair[1] - pair[0])
    start = 0
    while start < len(windows):
        end = start + 1
        while end < len(windows) and (end-start+1) * (windows[end][1] - windows[end][0]) <= 8192:
            end += 1
        length = windows[end-1][1] - windows[end-1][0]
        batch = np.zeros((end-start, length, rows.shape[1]), np.int32)
        batch[:, :, -1] = PADDING
        for i, (a, b) in enumerate(windows[start:end]):
            batch[i, :b-a] = rows[a:b]
        yield torch.from_numpy(batch)
        start = end


def quantize(net):
    result = {}
    for name, param in net.state_dict().items():
        values = param.numpy()
        if not np.isfinite(values).all():
            raise ValueError("Invalid weights")
        if name.endswith("weight"):
            scale = np.max(np.abs(values)) / 127
            if scale == 0:
                raise ValueError("Empty matrix")
            result[name] = np.rint(values / scale).astype(np.int8)
            result[name + ".scale"] = scale
        else:
            result[name] = values
    return result


@torch.no_grad()
def validate(net, validation):
    """Count tokens per true class, then predictions above three privacy thresholds."""
    net.eval()
    counts = torch.zeros(CLASSES, 4, dtype=torch.int64)
    for batch in validation:
        x, y = batch[:, :, :-1], batch[:, :, -1].long()
        public = net(x, y >= 0).softmax(-1)[:, :, 0]
        for i, threshold in enumerate((1.0, 0.9, 0.5, 0.1)):
            counts[:, i] += torch.bincount(y[(public <= threshold) & (y >= 0)], minlength=CLASSES)
    return counts.tolist()


def train(directory, epochs):
    torch.set_num_threads(1)
    torch.use_deterministic_algorithms(True)
    torch.manual_seed(132)
    net = Tagger()
    training = list(batches(directory / "train.npz"))
    validation = list(batches(directory / "val.npz"))
    optimizer = torch.optim.AdamW(net.parameters(), lr=0.004)
    for epoch in range(epochs):
        if epoch == 3:
            optimizer.param_groups[0]["lr"] = 0.001
        net.train()
        for i in torch.randperm(len(training)):
            batch = training[i]
            x, y = batch[:, :, :-1], batch[:, :, -1].long()
            optimizer.zero_grad(set_to_none=True)
            logits = net(x, y >= 0)
            loss = F.cross_entropy(logits.reshape(-1, CLASSES), y.flatten(), ignore_index=PADDING)
            loss.backward()
            torch.nn.utils.clip_grad_norm_(net.parameters(), 1.0)
            optimizer.step()
        print("epoch", epoch+1, validate(net, validation), flush=True)
        np.savez_compressed(directory / f"window-{epoch+1}.npz", **quantize(net))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("directory", type=Path)
    parser.add_argument("--epochs", type=int, choices=range(1, 6), default=5)
    args = parser.parse_args()
    train(args.directory, args.epochs)
