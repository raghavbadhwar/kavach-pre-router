# End-to-end industry privacy fixtures

Run from the exact release checkout with its locked Python environment installed. The harness uses a normal OpenAI SDK client carrying a signed application identity, then captures the actual request sent by the structural gateway to a separate loopback provider. The fixture provider echoes the protected wire text. The receipt checks that the authorized client receives its original text exactly. Keep the source text and optional raw captures fictional.

```sh
export KAVACH_LAB_PYTHON="$VENV/bin/python"
evaluation/disconnected.sh -m evaluation.qualification.egress \
  --phase industry-capture --output "$AUDIT" -- \
  -B -m evaluation.industry_capture --cases "$CORPUS" \
  --cases-sha256 "$REGISTERED_CORPUS_SHA256" --output "$REPORT" --captures "$PRIVATE_CAPTURE"
```

For a verified signed source archive, add `--source-commit "$CANDIDATE_COMMIT"`. An operator may pass the verified deployment descriptor and independently registered SHA-256 using `KAVACH_EVALUATION_DEPLOYMENT` and `KAVACH_EVALUATION_DEPLOYMENT_SHA256`. Set `KAVACH_EVALUATION_PROXY_ROOT` when using privately extracted HAProxy. Without a descriptor the harness uses the standard gateway entrypoint. The network trace checks actual socket destinations. The separate simulated external provider counts unintended route use.

Each corpus record has an `id`, `industry`, `language`, `entity_class`, source `text`, `required` protected values, `neutral` literal controls, `facts` that a legitimate provider task needs, and an `intended` disposition. The `required` items give a `class`, a `value` and distinct proper `fragments` present in that value. The supported language tags are `en`, `hi` and `mixed`. Use both legitimate requests containing protected values and legitimate neutral controls. Mark deliberately invalid typed values as `hold`. The fixture expects HTTP 422 `unverified_protected_value` and zero provider attempts for those rows.

The bundled six-case public corpus exercises one financial format, four explicit healthcare and employee formats, and one ambiguous value expected to stay local. It can run from a fresh offline installation. Report held-out corpus results separately. [Public fictional fixtures](industry_public_cases.json)

The report counts complete or fragment occurrences found in the captured body, headers or path. A complete value contributes to the whole-value count. Only fragments outside an observed whole-value span contribute to the fragment count. Repeated visible occurrences are counted. The scorer counts false masks and lost facts for intended dispatches that actually reached the provider. It reports blocked legitimate requests separately. A forbidden dispatch still contributes to all privacy exposure counts. Opaque gateway tokens are excluded from the search. Reports contain case IDs, metrics, subgroup counts and digests. The optional capture file contains raw fictional frames and is created with owner-only file permissions.

The CLI exits successfully only if every expected send preserves its task-relevant facts, every expected hold stays local, and the authorized restoration and privacy assertions pass. Incidental neutral masks are reported as a distinct quality measure. A failing gate writes its report before returning a nonzero exit status. Review the independent egress trace separately.

To measure an older checkout before application-scoped tokens were supported, execute the frozen evaluator file with the older checkout as the working directory. Do not add the evaluator checkout to `PYTHONPATH`. Use the same corpus and enable `--legacy-scope` for this labeled comparison.

```sh
cd "$BASELINE_CHECKOUT"
"$BASELINE_VENV/bin/python" -B -c \
  'import runpy,sys; tool=sys.argv.pop(1); runpy.run_path(tool,run_name="__main__")' \
  "$FROZEN_EVALUATOR_FILE" --legacy-scope --cases "$CORPUS" \
  --cases-sha256 "$REGISTERED_CORPUS_SHA256" --output "$BASELINE_REPORT"
```
