# V5 offline comparison with Microsoft Presidio

On 12 December 2026 we ran Presidio Analyzer 2.2.366 with spaCy 3.8.18 in a separate Python 3.12.14 environment on Linux x86-64. This experiment adds no dependencies to Kavach.

## Results

We scored the same [100 synthetic English rows from AI4Privacy](https://datasets-server.huggingface.co/rows?dataset=ai4privacy%2Fpii-masking-200k&config=default&split=train&offset=100&length=100) as the [second V4 sample](assistant-v4-evaluation.md). All 296 annotations across 52 labels enter the denominator. For each row we took the union of every span returned by the default English recognizers at threshold 0. A full result covers every source character of the annotation. Partial means some characters remain visible. Missed means no overlap. We also count unlabeled characters covered as a proxy for excessive masking.

| English model | Fully covered | Partial | Missed | Unlabeled characters covered | Median | p95 | 100 calls |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| en_core_web_sm 3.8.0 | 180/296 (60.8%) | 20 | 96 | 443/12,950 (3.42%) | 9.33 ms | 15.41 ms | 992 ms |
| en_core_web_lg 3.8.0 | 178/296 (60.1%) | 15 | 103 | 420/12,950 (3.24%) | 9.91 ms | 18.40 ms | 1,110 ms |

Both models covered all three SSNs, eight card numbers and eleven email addresses. Both fully covered five of eight phone numbers. The larger model found four additional first names while missing the one password. Any entity type covering the annotated span earns credit, so a password may be covered incidentally. Neither run supports approving unattended cloud release. This is a small diagnostic from a public training split. Some labels may fall outside a site's privacy policy.

Times measure AnalyzerEngine.analyze alone on one pinned virtual CPU (Xeon Platinum 8573C) after five warmups. We measured one sequential pass in dataset order using wall time and nearest-rank p95. These measurements exclude startup, scoring, vault operations, network transport and reply checks. They cannot be compared directly to Kavach gateway overhead. Shared system load affects these numbers.

**Offline deployment caveat.** The first isolated runs showed that the email recognizer's tldextract dependency attempted public suffix list downloads. The network namespace blocked the requests and the dependency used its bundled snapshot. The timed runs below explicitly selected that snapshot inside the benchmark process. Counts by label and aggregate coverage matched the initial runs. Keep network isolation in force during any evaluation.

## Label detail

| Label | Count | Small full | Small partial | Small missed | Large full | Large partial | Large missed |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| ACCOUNTNAME | 4 | 3 | 0 | 1 | 2 | 0 | 2 |
| ACCOUNTNUMBER | 2 | 2 | 0 | 0 | 2 | 0 | 0 |
| AGE | 5 | 3 | 0 | 2 | 3 | 0 | 2 |
| AMOUNT | 4 | 2 | 1 | 1 | 0 | 1 | 3 |
| BIC | 1 | 0 | 0 | 1 | 0 | 0 | 1 |
| BITCOINADDRESS | 8 | 2 | 0 | 6 | 1 | 0 | 7 |
| BUILDINGNUMBER | 8 | 7 | 0 | 1 | 4 | 0 | 4 |
| CITY | 2 | 1 | 0 | 1 | 1 | 0 | 1 |
| COMPANYNAME | 8 | 3 | 5 | 0 | 3 | 5 | 0 |
| COUNTY | 4 | 4 | 0 | 0 | 4 | 0 | 0 |
| CREDITCARDCVV | 3 | 0 | 0 | 3 | 0 | 0 | 3 |
| CREDITCARDISSUER | 4 | 0 | 0 | 4 | 1 | 0 | 3 |
| CREDITCARDNUMBER | 8 | 8 | 0 | 0 | 8 | 0 | 0 |
| CURRENCY | 3 | 1 | 0 | 2 | 1 | 0 | 2 |
| CURRENCYNAME | 2 | 2 | 0 | 0 | 2 | 0 | 0 |
| CURRENCYSYMBOL | 5 | 1 | 0 | 4 | 0 | 0 | 5 |
| DATE | 9 | 9 | 0 | 0 | 9 | 0 | 0 |
| DOB | 8 | 8 | 0 | 0 | 8 | 0 | 0 |
| EMAIL | 11 | 11 | 0 | 0 | 11 | 0 | 0 |
| ETHEREUMADDRESS | 1 | 0 | 0 | 1 | 0 | 0 | 1 |
| EYECOLOR | 4 | 2 | 0 | 2 | 2 | 0 | 2 |
| FIRSTNAME | 26 | 18 | 0 | 8 | 22 | 0 | 4 |
| GENDER | 10 | 2 | 2 | 6 | 5 | 0 | 5 |
| HEIGHT | 2 | 0 | 1 | 1 | 0 | 0 | 2 |
| IBAN | 6 | 6 | 0 | 0 | 6 | 0 | 0 |
| IP | 3 | 3 | 0 | 0 | 3 | 0 | 0 |
| IPV4 | 4 | 4 | 0 | 0 | 4 | 0 | 0 |
| IPV6 | 10 | 10 | 0 | 0 | 10 | 0 | 0 |
| JOBAREA | 8 | 1 | 0 | 7 | 2 | 0 | 6 |
| JOBTITLE | 4 | 0 | 0 | 4 | 2 | 2 | 0 |
| JOBTYPE | 8 | 1 | 0 | 7 | 0 | 0 | 8 |
| LASTNAME | 8 | 8 | 0 | 0 | 8 | 0 | 0 |
| LITECOINADDRESS | 1 | 0 | 0 | 1 | 0 | 0 | 1 |
| MAC | 5 | 5 | 0 | 0 | 5 | 0 | 0 |
| MASKEDNUMBER | 5 | 5 | 0 | 0 | 5 | 0 | 0 |
| MIDDLENAME | 11 | 10 | 0 | 1 | 11 | 0 | 0 |
| NEARBYGPSCOORDINATE | 3 | 0 | 0 | 3 | 0 | 0 | 3 |
| PASSWORD | 1 | 1 | 0 | 0 | 0 | 0 | 1 |
| PHONEIMEI | 1 | 1 | 0 | 0 | 1 | 0 | 0 |
| PHONENUMBER | 8 | 5 | 1 | 2 | 5 | 1 | 2 |
| PREFIX | 8 | 0 | 0 | 8 | 0 | 0 | 8 |
| SECONDARYADDRESS | 7 | 1 | 5 | 1 | 0 | 0 | 7 |
| SEX | 5 | 1 | 0 | 4 | 0 | 0 | 5 |
| SSN | 3 | 3 | 0 | 0 | 3 | 0 | 0 |
| STATE | 10 | 9 | 0 | 1 | 7 | 1 | 2 |
| STREET | 7 | 3 | 0 | 4 | 3 | 0 | 4 |
| TIME | 9 | 4 | 0 | 5 | 5 | 0 | 4 |
| URL | 3 | 3 | 0 | 0 | 3 | 0 | 0 |
| USERAGENT | 5 | 0 | 5 | 0 | 0 | 5 | 0 |
| USERNAME | 3 | 1 | 0 | 2 | 1 | 0 | 2 |
| VEHICLEVRM | 2 | 0 | 0 | 2 | 1 | 0 | 1 |
| ZIPCODE | 6 | 6 | 0 | 0 | 4 | 0 | 2 |

## Reproduction

Run from the Kavach checkout. While connected, save the dataset linked above as /tmp/v4-fresh.json. A changed response fails the SHA-256 check. Save the Python block below as /tmp/v5-presidio-bench.py. The wheel digests come from the [small](https://github.com/explosion/spacy-models/releases/tag/en_core_web_sm-3.8.0) and [large](https://github.com/explosion/spacy-models/releases/tag/en_core_web_lg-3.8.0) model releases. Use any available CPU number in place of 4.

```bash
set -eu
python3.12 -m venv /tmp/v5-presidio
py=/tmp/v5-presidio/bin/python
"$py" -m pip install --only-binary :all: presidio-analyzer==2.2.366 spacy==3.8.18 \
  tldextract==5.4.0 phonenumbers==9.0.45 numpy==2.4.6 regex==2026.12.10
for m in sm lg; do
  name=en_core_web_${m}-3.8.0
  wheel=$name-py3-none-any.whl
  curl -fsSL "https://github.com/explosion/spacy-models/releases/download/$name/$wheel" -o "/tmp/$wheel"
done
sha256sum -c <<'CHECK'
1932429db727d4bff3deed6b34cfc05df17794f4a52eeb26cf8928f7c1a0fb85  /tmp/en_core_web_sm-3.8.0-py3-none-any.whl
293e9547a655b25499198ab15a525b05b9407a75f10255e405e8c3854329ab63  /tmp/en_core_web_lg-3.8.0-py3-none-any.whl
CHECK
"$py" -m pip install --no-deps /tmp/en_core_web_{sm,lg}-3.8.0-py3-none-any.whl
"$py" -m pip check
for m in sm lg; do
  KAVACH_LAB_PYTHON="$py" taskset -c 4 bash evaluation/disconnected.sh \
    /tmp/v5-presidio-bench.py /tmp/v4-fresh.json "en_core_web_$m"
done
```

```python
import json, hashlib, time, sys, statistics
from pathlib import Path
from collections import Counter, defaultdict
import tldextract
tldextract.extract = tldextract.TLDExtract(suffix_list_urls=(), cache_dir=None)
from presidio_analyzer import AnalyzerEngine
from presidio_analyzer.nlp_engine import SpacyNlpEngine

raw = Path(sys.argv[1]).read_bytes()
assert hashlib.sha256(raw).hexdigest() == "0111fbb4d284ee3d748eaf130674423c8328db0e43863f4f5fcf5ca5720114e8"
rows = json.loads(raw)["rows"]
assert len(rows) == 100
engine = AnalyzerEngine(nlp_engine=SpacyNlpEngine(
    models=[{"lang_code": "en", "model_name": sys.argv[2]}]))
def detect(text):
    return engine.analyze(text=text, language="en", score_threshold=0.0)

for _ in range(5):
    detect("Send the agenda to Avery in London next Monday.")
totals, labels = Counter(), defaultdict(Counter)
elapsed = []
for record in rows:
    row = record["row"]
    assert row["language"] == "en" and not record["truncated_cells"]
    text = row["source_text"]
    before = time.perf_counter_ns()
    results = detect(text)
    elapsed.append((time.perf_counter_ns()-before)/1e6)
    hidden = {i for r in results for i in range(r.start, r.end)}
    protected = set()
    for item in row["privacy_mask"]:
        start, end = item["start"], item["end"]
        assert start < end and text[start:end] == item["value"]
        span = set(range(start, end))
        protected |= span
        key = "full" if span <= hidden else "partial" if span & hidden else "missed"
        totals[key] += 1
        labels[item["label"]][key] += 1
    totals["other_chars"] += len(text) - len(protected)
    totals["other_chars_hidden"] += len(hidden - protected)
print(json.dumps(dict(model=sys.argv[2], totals=totals, labels=labels,
                      median_ms=statistics.median(elapsed),
                      p95_ms=sorted(elapsed)[94], total_ms=sum(elapsed))))
```
