# GenLayer integration — PhotoVerdictRegistry

QR Photo Consistency signs a photo verdict (REAL PHOTO / EDITED /
AI-GENERATED / UNCERTAIN) into a QR code. This folder holds the GenLayer
side: an Intelligent Contract that stores those verdicts on-chain and lets
anyone challenge one. On challenge, GenLayer validators fetch the photo,
check its sha256 against the registered hash, re-judge the image with a
vision model, and record the dispute. The original verdict is never
overwritten.

## Files

- `photo_verdict_registry.py` — the Intelligent Contract source (v7).
- `client.mjs` — read/write integration example using `genlayer-js`:
  register a verdict, read it back, challenge it, read the dispute.

## Deployed (GenLayer Studionet, hosted dev network)

- Contract: `0xf607411Fa8998AA23Ee837eE279538630e8A15D3`
- Register tx: `0x8ff728d39be2793c14c844df61fb05922993896fe1bb9dd390933a7f48368c90`
- Challenge tx: `0xbcfe95e002513757278f7e6c87da3052c44fcd2ef8b95afbdfb9b4fd70dca564`
- Result: dispute judged REAL PHOTO, confidence 93, hash_match true,
  upheld true.

Studionet is GenLayer's hosted development network, not the public
testnet. Public-testnet deploy follows once the Clarke RPC/faucet path
is open.

## How the app uses it

1. The QR app signs a photo and produces a verdict + sha256 of the image.
2. `register_verdict(photo_hash, label, confidence_bp, explanation, device)`
   stores that verdict in the contract.
3. Anyone can call `get_verdict(photo_hash)` to read it, or
   `challenge_verdict(photo_hash, image_url, evidence_summary)` to dispute
   it. Validators fetch the public image URL, verify the hash, and judge
   the photo themselves; `get_dispute(photo_hash)` returns the outcome.

## Run the client example

```bash
npm install genlayer-js
GENLAYER_PRIVATE_KEY=<your key> node genlayer/client.mjs
```

The key is read from the environment only; never commit it.
