import type { Metadata } from "next";
import Link from "next/link";

import { APP_NAME } from "@/lib/brand";

export const metadata: Metadata = { title: "Privacy and security" };

const SECTIONS: { title: string; points: string[] }[] = [
  {
    title: "What we store",
    points: [
      "Your name, email and a scrambled (Argon2) form of your password. We never store the password itself.",
      "Your shop details, bills, products and assistant chats, kept in this installation's database.",
      "Bill photos and PDFs you upload, kept only to show you the original.",
    ],
  },
  {
    title: "What goes to the AI service",
    points: [
      "When you scan a bill, the image is sent to Google Gemini to read the items and totals.",
      "When you use the assistant, your question and the figures it looks up from your shop are sent to Google Gemini.",
      "Nothing else is shared or sold, and no advertising or tracking scripts are used.",
    ],
  },
  {
    title: "How your account is protected",
    points: [
      "One sign-in cookie that scripts cannot read, valid for 7 days. Signing out ends it.",
      "Repeated wrong passwords are slowed down, and every request only sees your own shop's data.",
      "Pages cannot be embedded in other websites, and on a live site all traffic is encrypted (HTTPS).",
    ],
  },
  {
    title: "Your choices",
    points: [
      "Download your sales and profit as CSV or Excel from Sales & P&L at any time.",
      "To delete your shop and all its data, ask the person who runs this installation of the app.",
      `${APP_NAME} gives general guidance, not professional tax advice. Confirm filings with your CA or on gst.gov.in.`,
    ],
  },
];

export default function PrivacyPage() {
  return (
    <>
      <h1 className="font-display text-3xl">Privacy and security</h1>
      <p className="mb-8 mt-2 text-muted">What {APP_NAME} keeps about your shop, and how it is protected.</p>
      <div className="space-y-6">
        {SECTIONS.map((s) => (
          <section key={s.title}>
            <h2 className="font-semibold">{s.title}</h2>
            <ul className="mt-2 list-disc space-y-1.5 pl-5 text-sm text-muted">
              {s.points.map((p) => (
                <li key={p}>{p}</li>
              ))}
            </ul>
          </section>
        ))}
      </div>
      <p className="mt-8 text-center text-sm text-muted">
        <Link href="/login" className="font-semibold text-accent underline-offset-4 hover:underline">
          Back to sign in
        </Link>
      </p>
    </>
  );
}
