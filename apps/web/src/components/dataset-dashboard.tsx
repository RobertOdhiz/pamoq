"use client";

import { useState } from "react";
import { AskPanel } from "@/components/ask-panel";
import { DashboardGrid } from "@/components/dashboard-grid";
import { Spinner } from "@/components/ui";
import type { ConnectionDataset } from "@/lib/api";

export function DatasetDashboard({ data, version, onRebuild, showQuestions = true }: {
  data: ConnectionDataset; version: string | number; onRebuild?: () => void; showQuestions?: boolean;
}) {
  const [changes, setChanges] = useState(0);
  return (
    <div className="flex flex-col gap-5">
      {data.improving && (
        <p role="status" className="flex items-center gap-2 text-sm text-muted">
          <Spinner className="h-4 w-4 text-accent" /> pamoq&apos;s AI is refining these charts. You can use them now.
        </p>
      )}
      {showQuestions && <AskPanel floating datasetId={data.id} table={data.table_name}
        starters={data.row_count ? ["How many rows are in this dataset?"] : []}
        onPinned={() => setChanges((value) => value + 1)} />}
      <DashboardGrid datasetId={data.id} version={`${data.updated_at}-${version}-${changes}`}
        onRebuild={onRebuild} empty={<p className="text-sm text-muted">No charts for this table yet.</p>} />
    </div>
  );
}
