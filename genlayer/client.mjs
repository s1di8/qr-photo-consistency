// Read/write integration example for PhotoVerdictRegistry on GenLayer.
// Usage: GENLAYER_PRIVATE_KEY=<your key> node genlayer/client.mjs
import { createClient, createAccount } from "genlayer-js";
import { studionet } from "genlayer-js/chains";

const CONTRACT = "0xf607411Fa8998AA23Ee837eE279538630e8A15D3";
const PHOTO_HASH =
  "c9795c8369c2bf88d7b70bb4669dfc8dcd24d73b8f3ccf752d70346d71d30167";
const IMAGE_URL =
  "https://raw.githubusercontent.com/s1di8/qr-photo-consistency/main/test_fixtures/jalan-bogor-narzo-real.jpg";

const pk = process.env.GENLAYER_PRIVATE_KEY;
if (!pk) throw new Error("Set GENLAYER_PRIVATE_KEY in the environment");
const account = createAccount(pk);
const client = createClient({ chain: studionet, account });

async function write(functionName, args) {
  const fees = await client
    .estimateTransactionFeesForWrite({ address: CONTRACT, functionName, args })
    .catch(() => client.estimateTransactionFees());
  const tx = await client.writeContract({
    address: CONTRACT,
    functionName,
    args,
    fees,
  });
  console.log(functionName, "tx", tx);
  await client.waitForTransactionReceipt({
    hash: tx,
    waitUntil: "finalized",
    retries: 60,
    interval: 5000,
  });
  return tx;
}

// 1. Register the verdict produced by the QR app.
await write("register_verdict", [
  PHOTO_HASH,
  "REAL PHOTO",
  10000,
  "Camera photo from realme narzo 50 5G; no AI patterns detected.",
  "realme narzo 50 5G",
]);

// 2. Read it back.
console.log(
  "verdict",
  await client.readContract({
    address: CONTRACT,
    functionName: "get_verdict",
    args: [PHOTO_HASH],
  }),
);

// 3. Challenge it; validators fetch the photo and re-judge it.
await write("challenge_verdict", [
  PHOTO_HASH,
  IMAGE_URL,
  "Registered as REAL PHOTO by QR detector; camera EXIF present.",
]);

// 4. Read the dispute outcome.
console.log(
  "dispute",
  await client.readContract({
    address: CONTRACT,
    functionName: "get_dispute",
    args: [PHOTO_HASH],
  }),
);
