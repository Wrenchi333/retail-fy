"use client";

import { LogOut } from "lucide-react";
import { useEffect, useState } from "react";

import { useSession } from "@/components/AppShell";
import { InstallApp } from "@/components/pwa";
import { ThemePicker } from "@/components/ThemeControls";
import { Alert, Button, PageHeader, SelectField, TextField } from "@/components/ui";
import { api, ApiError, type Shop, type State } from "@/lib/api";
import { fieldErrors, gstinSchema } from "@/lib/validation";
import { TwoStep } from "./TwoStep";
import { z } from "zod";

const shopSchema = z
  .object({
    name: z.string().trim().min(1, "Enter your shop name").max(120),
    legal_name: z.string().trim().max(200),
    state_code: z.string().length(2, "Choose your state"),
    gstin: gstinSchema,
    address: z.string().trim().max(500),
    phone: z
      .string()
      .trim()
      .refine((v) => v === "" || /^[0-9+\- ]{6,20}$/.test(v), "Digits, spaces, + and - only"),
  })
  .refine((v) => !v.gstin || v.gstin.startsWith(v.state_code), {
    path: ["gstin"],
    message: "GSTIN does not belong to the selected state",
  });

export default function SettingsPage() {
  const { me, setMe, signOut } = useSession();
  const [states, setStates] = useState<State[]>([]);
  const [errors, setErrors] = useState<Record<string, string>>({});
  const [status, setStatus] = useState<{ tone: "error" | "success"; text: string } | null>(null);
  const [busy, setBusy] = useState(false);
  const isOwner = me.user.role === "owner";

  useEffect(() => {
    api<State[]>("/api/meta/states").then(setStates).catch(() => undefined);
  }, []);

  async function onSubmit(e: React.FormEvent<HTMLFormElement>) {
    e.preventDefault();
    setStatus(null);
    const parsed = shopSchema.safeParse(Object.fromEntries(new FormData(e.currentTarget)));
    if (!parsed.success) return setErrors(fieldErrors(parsed.error));
    setErrors({});
    setBusy(true);
    const d = parsed.data;
    try {
      const shop = await api<Shop>("/api/shop", {
        method: "PATCH",
        json: {
          name: d.name,
          legal_name: d.legal_name || null,
          state_code: d.state_code,
          gstin: d.gstin || null,
          address: d.address || null,
          phone: d.phone || null,
        },
      });
      setMe({ ...me, shop });
      setStatus({ tone: "success", text: "Saved" });
    } catch (err) {
      if (err instanceof ApiError) setErrors(err.fields);
      setStatus({ tone: "error", text: err instanceof Error ? err.message : "Could not save" });
    } finally {
      setBusy(false);
    }
  }

  const s = me.shop;
  return (
    <>
      <PageHeader title="Settings" subtitle="Your shop details are used to tell sales from purchases and CGST/SGST from IGST." />

      <section aria-labelledby="shop-heading" className="max-w-2xl rounded-xl border border-border p-5 sm:p-6">
        <h2 id="shop-heading" className="font-display text-lg">
          Shop profile
        </h2>
        <form onSubmit={onSubmit} noValidate className="mt-4 space-y-4">
          {status && <Alert tone={status.tone}>{status.text}</Alert>}
          <fieldset disabled={!isOwner} className="space-y-4">
            <div className="grid gap-4 sm:grid-cols-2">
              <TextField label="Shop name" name="name" defaultValue={s.name} error={errors.name} />
              <TextField label="Legal name (optional)" name="legal_name" defaultValue={s.legal_name ?? ""} error={errors.legal_name} />
              {states.length > 0 && (
                <SelectField label="State" name="state_code" defaultValue={s.state_code} error={errors.state_code}>
                  {states.map((st) => (
                    <option key={st.code} value={st.code}>
                      {st.name}
                    </option>
                  ))}
                </SelectField>
              )}
              <TextField
                label="GSTIN (optional)"
                name="gstin"
                defaultValue={s.gstin ?? ""}
                autoCapitalize="characters"
                spellCheck={false}
                maxLength={15}
                error={errors.gstin}
              />
              <TextField label="Phone (optional)" name="phone" type="tel" defaultValue={s.phone ?? ""} error={errors.phone} />
            </div>
            <TextField label="Address (optional)" name="address" defaultValue={s.address ?? ""} error={errors.address} />
          </fieldset>
          {isOwner ? (
            <Button type="submit" loading={busy}>
              Save changes
            </Button>
          ) : (
            <p className="text-sm text-muted">Only the shop owner can change these details.</p>
          )}
        </form>
      </section>

      <section aria-labelledby="look-heading" className="mt-6 max-w-2xl rounded-xl border border-border p-5 sm:p-6">
        <h2 id="look-heading" className="font-display text-lg">
          Display
        </h2>
        <div className="mt-4">
          <ThemePicker />
        </div>
        <p className="mt-2 text-sm text-muted">System follows your phone or computer setting.</p>
        <div className="mt-4">
          <InstallApp />
        </div>
      </section>

      <section aria-labelledby="account-heading" className="mt-6 max-w-2xl rounded-xl border border-border p-5 sm:p-6">
        <h2 id="account-heading" className="font-display text-lg">
          Account
        </h2>
        <p className="mt-2 text-muted">
          {me.user.full_name} · {me.user.email}
        </p>
        <Button variant="secondary" className="mt-4" onClick={signOut}>
          <LogOut className="size-4" aria-hidden /> Sign out
        </Button>
      </section>

      <TwoStep />
    </>
  );
}
