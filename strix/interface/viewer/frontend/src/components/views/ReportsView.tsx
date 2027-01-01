import { Download, Printer } from "lucide-react";
import { ContentSection } from "@/components/vulnerability/ContentSection";
import { EmptyState } from "@/components/ui";
import type { LoadedRun } from "@/data/serverSource";
import { downloadRunJson, downloadRunMarkdown } from "@/lib/download";

export function ReportsView({ run }: { run: LoadedRun }) {
  return (
    <div className="space-y-4">
      <div className="no-print flex flex-wrap justify-end gap-2">
        <button type="button" onClick={() => downloadRunMarkdown(run)} className="btn btn-primary">
          <Download className="h-4 w-4" aria-hidden="true" />
          Download Markdown
        </button>
        <button type="button" onClick={() => downloadRunJson(run)} className="btn btn-secondary">
          <Download className="h-4 w-4" aria-hidden="true" />
          Download JSON
        </button>
        <button type="button" onClick={() => window.print()} className="btn btn-secondary">
          <Printer className="h-4 w-4" aria-hidden="true" />
          Print or save PDF
        </button>
      </div>

      <article className="card py-8">
        {run.reportMarkdown ? (
          <ContentSection content={run.reportMarkdown} />
        ) : (
          <EmptyState
            title="No final report yet"
            body="The report is written when the scan wraps up. Confirmed findings are already under Findings."
          />
        )}
      </article>
    </div>
  );
}
