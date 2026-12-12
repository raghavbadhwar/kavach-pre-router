# Kavach V5 Privacy Core

**Release decision · 12 December 2026** — Keep sensitive free-form traffic under local review. For low latency, use fixed templates whose private slots cover every variable. For reviewed documents where recall matters most, try GLiNER and check that needed facts remain visible. Use compact BERT where CPU time or overmasking is a concern.

Only traffic sent through Kavach receives its controls. Keep the original task out of a cloud agent's chat. A tool cannot reverse a disclosure the host made before invoking it.

## Fresh English comparison

Kavach runtime `5b83352b9fc613aa34bf19957239dca2f0e440db` and V4 `74ba8d48f5c01f31d0e3b74abcb6033ca768a883` used the same five pages from [AI4Privacy PII Masking 200k](https://huggingface.co/datasets/ai4privacy/pii-masking-200k). Rows 700–1,199 were fetched after the runtime commit. All are synthetic English training records. We cannot exclude earlier model exposure. Treat these results as a public diagnostic.

| Configuration | Full labels | Fully covered records | Exact echoes | Held | Unlabeled characters hidden |
| --- | ---: | ---: | ---: | ---: | ---: |
| V4 with original NER | 876/1,548 (56.6%) | 114/496 | 466/496 | 4 | 2.7% |
| V5 rules only | 771/1,560 (49.4%) | 105/499 | 497/499 | 1 | 1.8% |
| V5 with original NER | 1,023/1,560 (65.6%) | 176/499 | 470/499 | 1 | 2.7% |
| V5 compact | 1,068/1,560 (68.5%) | 186/499 | 467/499 | 1 | 3.3% |
| V5 GLiNER | 1,445/1,560 (92.6%) | 404/499 | 278/499 | 1 | 8.1% |

A full match requires every annotated character to be hidden. Full records require correct coverage of every label. Held records and their labels are excluded from those denominators and reported separately. Unlabeled characters can still be sensitive. Exact echoes compare a masked input sent straight back through the reply checker with the original user text. An exact echo alone says nothing about leakage or the quality of a generated answer.

| Label | V4 original | V5 rules | V5 original | V5 compact | V5 GLiNER |
| --- | ---: | ---: | ---: | ---: | ---: |
| EMAIL | 40/40 | 40/40 | 40/40 | 40/40 | 40/40 |
| PHONENUMBER | 17/36 | 35/36 | 35/36 | 36/36 | 36/36 |
| SSN | 6/21 | 21/21 | 21/21 | 21/21 | 21/21 |
| FIRSTNAME | 155/156 | 134/156 | 155/156 | 154/156 | 156/156 |
| LASTNAME | 49/49 | 25/49 | 49/49 | 49/49 | 49/49 |
| ACCOUNTNUMBER | 10/27 | 14/30 | 14/30 | 14/30 | 26/30 |
| CREDITCARDNUMBER | 38/38 | 38/38 | 38/38 | 38/38 | 38/38 |
| PIN | 5/13 | 5/13 | 5/13 | 6/13 | 12/13 |
| CREDITCARDCVV | 7/15 | 8/15 | 8/15 | 8/15 | 15/15 |
| PASSWORD | 15/33 | 15/33 | 16/33 | 20/33 | 31/33 |
| URL | 0/28 | 28/28 | 28/28 | 28/28 | 28/28 |
| USERAGENT | 0/22 | 19/22 | 19/22 | 19/22 | 19/22 |

Kavach applied the actual local assistant masking code with the encrypted vault. Each row had a separate release. The capture hook inspected protected character offsets. The test did not send customer data, call a live model provider or measure the final policy gate. A miss means a value survived the masking stage. A template, reviewer or outbound check may still stop the request.

## Additional evidence

### Frozen synthetic regression suite

[50,000 generated records](../evaluation/v5-diagnostic.md) combine ten industry labels and five text layouts. The fixed templates were available during development. Repetition makes this a useful regression check and a poor estimate of real-world performance. This uses the default rules with an in-memory stand-in for storage.

| Check | V4 | V5 |
| --- | ---: | ---: |
| Complete coverage among processed spans | 50,834/65,600 | 70,000/70,000 |
| Held records | 2,400 | 0 |
| Public-only records changed | 0/10,000 | 0/10,000 |
| Complete masking, retained controls and exact echo | 36,122/50,000 | 49,360/50,000 |

Of 640 changed echoes, 600 were CSV records. One confirmed cause was a public field name being mistaken for a person's name when reply validation split a quoted field at a token. No bypass was added for echoes. The nine public industry examples scored 7/9 with rules, 7/9 with compact and 3/9 with GLiNER. GLiNER hid all six designated neutral values. On this task the operator needs control over which facts stay visible.

### Development comparison

AI4Privacy rows 200–699 informed the final changes to grouped identifiers and web metadata. The second table uses rows 100–199 from the earlier V4 evaluation.

| Configuration | Full labels | Fully covered records | Exact echoes | Held | Unlabeled characters hidden |
| --- | ---: | ---: | ---: | ---: | ---: |
| V4 with original NER | 894/1,556 (57.5%) | 109/500 | 475/500 | 0 | 2.6% |
| V5 rules only | 764/1,556 (49.1%) | 89/500 | 500/500 | 0 | 1.6% |
| V5 with original NER | 1,026/1,556 (65.9%) | 161/500 | 474/500 | 0 | 2.6% |
| V5 compact | 1,075/1,556 (69.1%) | 183/500 | 460/500 | 0 | 3.1% |
| V5 GLiNER | 1,439/1,556 (92.5%) | 404/500 | 286/500 | 0 | 7.9% |

| Configuration | Full labels | Fully covered records | Exact echoes | Held | Unlabeled characters hidden |
| --- | ---: | ---: | ---: | ---: | ---: |
| V4 with original NER | 177/296 (59.8%) | 29/100 | 95/100 | 0 | 4.2% |
| V5 rules only | 162/296 (54.7%) | 21/100 | 100/100 | 0 | 3.2% |
| V5 with original NER | 200/296 (67.6%) | 39/100 | 97/100 | 0 | 4.3% |
| V5 compact | 225/296 (76.0%) | 50/100 | 94/100 | 0 | 4.3% |
| V5 GLiNER | 280/296 (94.6%) | 87/100 | 55/100 | 0 | 10.5% |

On those same 296 annotations, [PII-Tracer](perplexity-v5.md) alone covered 227, [Presidio](presidio-v5.md) with the small English model covered 180 and [GLiNER](gliner-v5.md) alone at threshold 0.20 covered 245. Standalone detection and integrated masking have different scope. PII-Tracer needed 1.37 seconds at p95 on one CPU. The CPU tests do not establish GPU latency. We kept those alternative experiments outside the runtime dependencies.

## Latency

| V5 setup | Median overhead | p95 overhead | Exact echoes |
| --- | ---: | ---: | ---: |
| V5 rules only | 4.36 ms | 6.10 ms | 100/100 |
| V5 with original NER | 22.57 ms | 25.21 ms | 100/100 |
| V5 compact | 8.24 ms | 12.50 ms | 100/100 |
| V5 GLiNER | 94.52 ms | 110.94 ms | 100/100 |

One short synthetic email prompt, 10 warmup pairs, then 100 alternating gateway/direct HTTP pairs per setup. Overhead is gateway latency minus direct echo latency. These numbers exclude model generation, provider networking, concurrent load and startup. Accuracy reports also include preparation times measured while other tests were running. Use the dedicated timing runs for comparisons.

## Outstanding decisions

The 99.9% general recall and 98% task utility goals remain unproven. Unknown credentials and indirect disclosures are still a concern. Validate reviewed payloads, provider handling, task results, signed installation and recovery on the actual host before production. Changing language or training a new model should depend on profiles and independently annotated, permissioned data. The [Rust experiment](native-benchmark.md) did not establish a consistent end-to-end speedup.
