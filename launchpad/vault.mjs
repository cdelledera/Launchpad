import { createCipheriv, createDecipheriv, randomBytes } from "node:crypto";
import { readFileSync } from "node:fs";

try {
  const { operation, key, aad, value } = JSON.parse(readFileSync(0, "utf8"));
  const secret = Buffer.from(key, "base64");
  if (operation === "seal") {
    const iv = randomBytes(12);
    const cipher = createCipheriv("aes-256-gcm", secret, iv);
    cipher.setAAD(Buffer.from(aad));
    const encrypted = Buffer.concat([cipher.update(value, "utf8"), cipher.final()]);
    process.stdout.write(Buffer.concat([iv, encrypted, cipher.getAuthTag()]).toString("base64"));
  } else if (operation === "open") {
    const data = Buffer.from(value, "base64");
    const cipher = createDecipheriv("aes-256-gcm", secret, data.subarray(0,12));
    cipher.setAAD(Buffer.from(aad));
    cipher.setAuthTag(data.subarray(-16));
    process.stdout.write(Buffer.concat([cipher.update(data.subarray(12,-16)), cipher.final()]));
  } else { process.exitCode = 1; }
} catch { process.exitCode = 1; }
