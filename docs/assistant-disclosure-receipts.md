# Assistant disclosure receipts

Read `kavach_verification.receipt` on a successful assistant JSON response. Fetch `public_key` with an authenticated submit credential from `GET /internal/v1/assist/receipt-key`. Pin that key independently. A restored human answer alone cannot reproduce the masked digest. Byte verification needs both original wire bytes and the checked masked reply from a trusted capture. Avoid recording sensitive data for this purpose. A signature authenticates the gateway's record and says nothing about provider retention, model accuracy or completeness of masking.

Assistant dispatch receipts are detached Ed25519 signatures over metadata and digests. They contain no request or answer content and no raw scope identifiers. The scope digest uses a separate HMAC key derived from the vault review key, so predictable tenant or session values cannot be guessed from the receipt.

The gateway derives the signer from `vault.review_key()`:

```python
signer = ReceiptSigner(vault.review_key())
receipt = signer.issue(
    scope=[realm, tenant, matter, session, application, actor, policy, domain, task],
    route=route,
    policy_digest=policy_digest,
    destination=destination,
    request_bytes=serialized_request,
    reply_bytes=checked_masked_answer_utf8,
    state="masked",
)
```

For tool calls, `reply_bytes` is the canonical UTF-8 JSON representation of the checked function object: sorted keys, compact separators, UTF-8, and no non-finite numbers. For text answers it is the checked masked answer encoded as UTF-8. The signer checks UTF-8 validity and hashes the exact bytes supplied; it does not parse or normalize reply content. The signer refuses receipts whose state is not `masked`. A receipt signs the route, policy digest, destination, request digest, reply digest and keyed scope digest. Signatures are deterministic for an identical vault key and payload.

The public key is base64 encoded raw Ed25519 bytes. Pin it from the authenticated local key endpoint or another trusted provisioning channel. Do not trust a public key supplied alongside an untrusted receipt. A verifier can check a receipt without access to the vault:

```sh
python -m kavach_prerouter.receipts verify \
  --receipt receipt.json --public-key "$PINNED_PUBLIC_KEY" \
  --request serialized-request.bin --reply checked-masked-answer.bin
```

Verification checks the signature and that the supplied request and reply bytes match the signed digests. The independent verifier reports only success or failure.
