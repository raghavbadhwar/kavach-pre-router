# Recover a qualified vault

SQLite snapshots can be taken from a running gateway. A paired backup holds a write reservation across the vault and review databases while making both copies. Reads can continue during the copy. Stop the gateway for rotation and restore. Keep both storage key files until the rotated vault and restored snapshot have passed verification. Recovery uses the current revocation ledger from its separate private path, so credentials revoked and approvals consumed after a snapshot remain revoked and spent.

## Provision and authorize

Create the two keys and the live ledger once. Give bearer credentials only to their designated local callers. Key and credential outputs are mode `0600`, and a second issue or key generation command for the same path fails.

```sh
python -m kavach_prerouter.operator keygen --output "$state/signing.key"
python -m kavach_prerouter.operator keygen --output "$state/storage.key"
python -m kavach_prerouter.operator init-ledger --revocations "$live_ledger"

python -m kavach_prerouter.operator issue \
  --signing-key "$state/signing.key" --revocations "$live_ledger" \
  --tenant tenant1 --matter matter1 --session session1 --domain banking \
  --task affordability --actor reviewer1 --capability review --ttl 1800 \
  --output "$state/reviewer.token"
python -m kavach_prerouter.operator revoke --revocations "$live_ledger" \
  --credential-id "$credential_id"
```

Use a distinct actor for submission. Grant `reveal` only where the actor is authorized to read original values and `operate` for protected diagnostics. The issue receipt contains the credential ID used for revocation. The application reads the existing ledger through `KAVACH_REVOCATION_DB`; opening a missing or unrelated ledger fails.

## Snapshot the vault and held reviews

Run these examples with `state` as the gateway state directory and `live_ledger` as the absolute path of the current revocation DB. Choose a new path for `snapshots`; the command creates the private directory. Stop the gateway after the snapshot and before the rotation. Keep `vault.db`, `reviews.db`, and `vault.db.pair.json` together. The manifest authenticates the exact files as one snapshot pair.

```sh
python -m kavach_prerouter.operator vault-backup \
  --db "$state/vault.db" --storage-key "$state/storage.key" \
  --revocations "$live_ledger" --backup "$snapshots/vault.db" \
  --reviews "$state/vault.reviews.sqlite" --review-backup "$snapshots/reviews.db"

python -m kavach_prerouter.operator keygen --output "$state/replacement.key"
python -m kavach_prerouter.operator vault-rotate \
  --db "$state/vault.db" --storage-key "$state/storage.key" \
  --revocations "$live_ledger" --new-key "$state/replacement.key"
python -m kavach_prerouter.operator vault-verify \
  --db "$state/vault.db" --storage-key "$state/replacement.key" \
  --revocations "$live_ledger" --reviews "$state/vault.reviews.sqlite"
```

The rotation commits live row re-encryption and the active key generation together. If interrupted, verify with the original and replacement keys to identify which transaction committed before restarting. Configure `KAVACH_STORAGE_KEY_FILE` to the verified active key. The separately wrapped review key remains stable so held reviews survive.

## Restore or roll back

Choose a new path for `recovered`; the command creates it. Keep the gateway stopped while restoring. SQLite staging authenticates both copies before publishing the recovered directory in one rename. If staging or publication fails, the source and existing state stay available. Retry using a new destination. For a paired rollback, verify the recovered vault and review files and select both paths when restarting. `--replace` is available for a verified single-vault restore.

```sh
python -m kavach_prerouter.operator vault-restore \
  --db "$recovered/vault.db" --storage-key "$state/replacement.key" \
  --revocations "$live_ledger" --backup "$snapshots/vault.db" \
  --backup-key "$state/storage.key" --reviews "$recovered/vault.reviews.sqlite" \
  --review-backup "$snapshots/reviews.db"

python -m kavach_prerouter.operator vault-verify \
  --db "$recovered/vault.db" --storage-key "$state/replacement.key" \
  --revocations "$live_ledger" --reviews "$recovered/vault.reviews.sqlite"
```

Restart with the recovered vault and review paths, the verified key and the same live ledger. Confirm an authorized test token restores its synthetic mapping and an expired or foreign scope cannot reveal it. Inspect a held review and verify an approval spent after the snapshot cannot be used again. Compare operator receipts and provider call counts. Receipts contain operation status, credential IDs on issue and verified row counts.

Exercise offline storage and command recovery with `python -m pytest -q tests/test_qualification_vault.py -k recovery`. The tests also kill a rotation process after its first row update and verify that the old key and records still work on reopen. The live ledger is the recovery authority. Direct replacement of that file by a filesystem administrator is outside the vault restore procedure.
