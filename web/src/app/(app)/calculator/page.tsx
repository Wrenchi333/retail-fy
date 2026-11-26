import { Suspense } from "react";

import { PageHeader } from "@/components/ui";

import { Calculator } from "./Calculator";

export const metadata = { title: "GST calculator" };

export default function CalculatorPage() {
  return (
    <>
      <PageHeader title="GST calculator" subtitle="Calculated on your device as you type. Nothing is saved." />
      <Suspense>
        <Calculator />
      </Suspense>
    </>
  );
}
