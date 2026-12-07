import { Download, FileText } from "lucide-react"
import { Badge } from "@/components/ui/badge"
import { Button } from "@/components/ui/button"
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card"
import { Textarea } from "@/components/ui/textarea"
import { artifactUrl, reportUrl, type Artifact } from "@/lib/api"

type Props = {
  runId: string | null
  answer: string
  artifacts: Artifact[]
  status: string
  error: string
  suggested: string
  followUp: string
  onFollowUpChange: (value: string) => void
  onApprove: () => void
  onFollow: () => void
  busy: boolean
}

export function AnswerPanel({
  runId,
  answer,
  artifacts,
  status,
  error,
  suggested,
  followUp,
  onFollowUpChange,
  onApprove,
  onFollow,
  busy,
}: Props) {
  const charts = artifacts.filter((item) => item.kind === "chart")
  const files = artifacts.filter((item) => item.kind !== "chart")
  const waiting = status === "awaiting_approval"
  return (
    <Card className="flex min-h-0 flex-col" id="answer-panel">
      <CardHeader>
        <CardTitle>Final answer</CardTitle>
      </CardHeader>
      <CardContent className="space-y-4 overflow-auto">
        {!answer && !error && (
          <p className="text-sm text-muted-foreground">
            A plain-English answer, with the numbers the script actually printed, shows up here after the reviewer is done.
          </p>
        )}
        {error && (status === "error" || status === "stopped") && (
          <p className="rounded-md border border-red-200 bg-red-50 p-3 text-sm text-red-900">{error}</p>
        )}
        {answer && (
          <blockquote className="rounded-md border border-leaf-200 bg-leaf-50 p-3 text-sm leading-relaxed">{answer}</blockquote>
        )}
        {charts.length > 0 && runId && (
          <div className="space-y-3">
            {charts.map((chart) => (
              <figure key={chart.filename} className="overflow-hidden rounded-md border bg-white">
                <img src={artifactUrl(runId, chart.filename)} alt={chart.filename} className="w-full" />
                <figcaption className="px-2 py-1 text-[11px] text-muted-foreground">{chart.filename}</figcaption>
              </figure>
            ))}
          </div>
        )}
        {files.length > 0 && runId && (
          <div>
            <p className="mb-2 text-xs font-medium uppercase tracking-wide text-muted-foreground">Where it came from</p>
            <ul className="space-y-1">
              {files.map((file) => (
                <li key={file.filename}>
                  <a
                    className="flex items-center gap-2 rounded-md px-2 py-1 text-sm text-leaf-800 hover:bg-leaf-50"
                    href={artifactUrl(runId, file.filename)}
                    download
                  >
                    <Download className="h-3.5 w-3.5" />
                    {file.filename}
                  </a>
                </li>
              ))}
            </ul>
          </div>
        )}
        {answer && runId && (
          <Button variant="outline" size="sm" asChild>
            <a href={reportUrl(runId)}>
              <FileText className="h-4 w-4" />
              One-page PDF
            </a>
          </Button>
        )}
        {status === "approved" && <Badge variant="fix">You approved this answer</Badge>}
        {(waiting || status === "approved") && (
          <div className="space-y-2 rounded-md border border-leaf-200 bg-white p-3" id="human-gate">
            <p className="text-sm font-medium">Your turn</p>
            <p className="text-xs text-muted-foreground">
              Approve the answer, or ask a follow-up. The team fixes code on its own. You only see this when the reviewer is done.
            </p>
            {waiting && (
              <Button onClick={onApprove} disabled={busy} id="approve-button">
                Approve
              </Button>
            )}
            {suggested && (
              <button
                type="button"
                className="block text-left text-xs text-leaf-700 underline"
                onClick={() => onFollowUpChange(suggested)}
              >
                Suggested: {suggested}
              </button>
            )}
            <Textarea
              value={followUp}
              onChange={(event) => onFollowUpChange(event.target.value)}
              placeholder="Ask a follow-up in plain English"
              className="min-h-[72px]"
            />
            <Button variant="secondary" onClick={onFollow} disabled={busy || followUp.trim().length < 8}>
              Send follow-up
            </Button>
          </div>
        )}
      </CardContent>
    </Card>
  )
}
