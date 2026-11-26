import { z } from "zod";

const GSTIN_RE = /^[0-9]{2}[A-Z]{5}[0-9]{4}[A-Z][1-9A-Z]Z[0-9A-Z]$/;
const CHARS = "0123456789ABCDEFGHIJKLMNOPQRSTUVWXYZ";

export function gstinCheckChar(first14: string): string {
  let total = 0;
  for (let i = 0; i < 14; i++) {
    const product = CHARS.indexOf(first14[i]) * (i % 2 ? 2 : 1);
    total += Math.floor(product / 36) + (product % 36);
  }
  return CHARS[(36 - (total % 36)) % 36];
}

export const gstinSchema = z
  .string()
  .transform((v) => v.replace(/[\s-]/g, "").toUpperCase())
  .refine((v) => v === "" || GSTIN_RE.test(v), "GSTIN must be 15 characters like 27ABCDE1234F1Z5")
  .refine((v) => v === "" || gstinCheckChar(v.slice(0, 14)) === v[14], "GSTIN checksum does not match — check for a typo");

export const loginSchema = z.object({
  email: z.string().trim().min(3, "Enter your email"),
  password: z.string().min(1, "Enter your password"),
});

export const signupSchema = z
  .object({
    shop_name: z.string().trim().min(1, "Enter your shop name").max(120),
    state_code: z.string().length(2, "Choose your state"),
    gstin: gstinSchema,
    full_name: z.string().trim().min(1, "Enter your name").max(120),
    email: z.string().trim().email("Enter a valid email"),
    password: z.string().min(8, "Use at least 8 characters").max(128),
  })
  .refine((v) => !v.gstin || v.gstin.startsWith(v.state_code), {
    path: ["gstin"],
    message: "GSTIN does not belong to the selected state",
  });

/** Zod issues → { field: message } (first message per field). */
export function fieldErrors(error: z.ZodError): Record<string, string> {
  const out: Record<string, string> = {};
  for (const issue of error.issues) {
    const key = String(issue.path[0] ?? "form");
    out[key] ??= issue.message;
  }
  return out;
}
