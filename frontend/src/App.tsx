import { Leaf, Upload } from "lucide-react"
import { useMemo, useState } from "react"
import { AnswerPanel } from "@/components/AnswerPanel"
import { Conversation } from "@/components/Conversation"
import { StageTracker } from "@/components/StageTracker"
import { Badge } from "@/components/ui/badge"
import { Button } from "@/components/ui/button"
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card"
import { Label } from "@/components/ui/label"
import { Textarea } from "@/components/ui/textarea"
import {
  SAMPLE_QUESTION,
  approveRun,
  createRun,
  followUp,
  streamRun,
  uploadFile,
  useSampleDataset,
  type Artifact,
  type ChatMessage,
  type DatasetInfo,
  type StageName,
} from "@/lib/api"

const STAGE_SET = new Set(["Ask", "Plan", "Code", "Run", "Review", "Answer"])

export default function App() {
  const [dataset, setDataset] = useState<DatasetInfo | null>(null)
  const [question, setQuestion] = useState(SAMPLE_QUESTION)
  const [mode, setMode] = useState<"demo" | "live">("demo")
  const [teamMode, setTeamMode] = useState<"round_robin" | "selector">("round_robin")
  const [runId, setRunId] = useState<string | null>(null)
  const [messages, setMessages] = useState<ChatMessage[]>([])
  const [artifacts, setArtifacts] = useState<Artifact[]>([])
  const [stage, setStage] = useState<StageName>("Ask")
  const [status, setStatus] = useState("idle")
  const [answer, setAnswer] = useState("")
  const [suggested, setSuggested] = useState("")
  const [error, setError] = useState("")
  const [followUpText, setFollowUpText] = useState("")
  const [busy, setBusy] = useState(false)

  const running = status === "running"
  const columnText = useMemo(() => dataset?.columns.join(", ") ?? "", [dataset])

  function applyEvent(event: string, data: Record<string, unknown>) {
    if (event === "message") {
      const message = data as unknown as ChatMessage
      setMessages((current) => (current.some((item) => item.seq === message.seq) ? current : [...current, message]))
      if (STAGE_SET.has(message.stage)) setStage(message.stage as StageName)
    } else if (event === "artifact") {
      const artifact = data as unknown as Artifact
      setArtifacts((current) =>
        current.some((item) => item.filename === artifact.filename) ? current : [...current, artifact],
      )
    } else if (event === "status") {
      const next = String(data.status ?? "")
      if (next) setStatus(next)
      const nextStage = String(data.stage ?? "")
      if (STAGE_SET.has(nextStage)) setStage(nextStage as StageName)
      if (typeof data.final_answer === "string" && data.final_answer) setAnswer(data.final_answer)
      if (typeof data.suggested_followup === "string") setSuggested(data.suggested_followup)
      if (typeof data.error === "string" && data.error && next !== "awaiting_approval") setError(data.error)
      if (next === "running") setAnswer("")
    }
  }

  async function listen(id: string) {
    setMessages([])
    setArtifacts([])
    await streamRun(id, applyEvent)
  }

  async function onUpload(file: File | null) {
    if (!file) return
    setError("")
    setBusy(true)
    try {
      setDataset(await uploadFile(file))
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : "Upload failed")
    } finally {
      setBusy(false)
    }
  }

  async function onSample() {
    setError("")
    setBusy(true)
    try {
      setDataset(await useSampleDataset())
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : "Could not load the sample")
    } finally {
      setBusy(false)
    }
  }

  async function onRun() {
    if (!dataset) {
      setError("Upload a CSV or use the sample file first.")
      return
    }
    setError("")
    setBusy(true)
    setStatus("running")
    setStage("Ask")
    setAnswer("")
    setSuggested("")
    try {
      const run = await createRun({
        datasetId: dataset.id,
        question,
        mode,
        teamMode,
      })
      setRunId(run.id)
      await listen(run.id)
    } catch (reason) {
      setStatus("error")
      setError(reason instanceof Error ? reason.message : "The run failed")
    } finally {
      setBusy(false)
    }
  }

  async function onApprove() {
    if (!runId) return
    setBusy(true)
    setError("")
    try {
      await approveRun(runId)
      setStatus("approved")
      setStage("Answer")
      setMessages((current) => [
        ...current,
        {
          seq: (current.at(-1)?.seq ?? 0) + 1,
          agent: "UserProxy",
          kind: "user",
          stage: "Answer",
          content: "Approved by the business owner.",
        },
      ])
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : "Approval failed")
    } finally {
      setBusy(false)
    }
  }

  async function onFollow() {
    if (!runId) return
    setBusy(true)
    setError("")
    setStatus("running")
    setStage("Ask")
    try {
      await followUp(runId, followUpText)
      setFollowUpText("")
      await listen(runId)
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : "Follow-up failed")
    } finally {
      setBusy(false)
    }
  }

  return (
    <div className="mx-auto flex min-h-screen max-w-[1440px] flex-col gap-4 px-4 py-4">
      <header className="flex flex-wrap items-center justify-between gap-3 rounded-2xl bg-leaf-800 px-5 py-4 text-leaf-50 shadow-card">
        <div className="flex items-center gap-3">
          <span className="grid h-11 w-11 place-items-center rounded-xl bg-leaf-600">
            <Leaf className="h-6 w-6" />
          </span>
          <div>
            <p className="font-serif text-2xl leading-none">DataPilot</p>
            <p className="mt-1 text-sm text-leaf-200">Self-correcting data analyst</p>
          </div>
        </div>
        <p className="max-w-md text-sm text-leaf-100">
          Numbers come from pandas in a sandbox. The coder repairs its own errors. You approve the finished answer.
        </p>
      </header>

      <StageTracker stage={stage} status={status} />

      <main className="grid flex-1 gap-4 lg:grid-cols-[300px_minmax(0,1fr)_340px]">
        <Card>
          <CardHeader>
            <CardTitle>Ask</CardTitle>
          </CardHeader>
          <CardContent className="space-y-3">
            <button
              type="button"
              onClick={() => document.getElementById("csv-file")?.click()}
              className="flex w-full flex-col items-center gap-2 rounded-lg border border-dashed border-leaf-300 bg-leaf-50 px-3 py-5 text-sm text-leaf-800 hover:bg-leaf-100"
            >
              <Upload className="h-5 w-5" />
              {dataset ? dataset.filename : "Drop a sales CSV or Excel file"}
            </button>
            <input
              id="csv-file"
              type="file"
              accept=".csv,.xlsx,.xlsm"
              className="hidden"
              onChange={(event) => void onUpload(event.target.files?.[0] ?? null)}
            />
            <Button variant="secondary" className="w-full" onClick={() => void onSample()} disabled={busy} id="use-sample">
              Use sales_2026.csv
            </Button>
            {dataset && (
              <p className="text-xs text-muted-foreground">
                {dataset.row_count.toLocaleString()} rows
                {dataset.sheet_names.length > 0 ? ` · sheets ${dataset.sheet_names.join(", ")}` : ""}
                <br />
                {columnText}
              </p>
            )}
            <div className="space-y-1">
              <Label htmlFor="question">Question</Label>
              <Textarea id="question" value={question} onChange={(event) => setQuestion(event.target.value)} />
            </div>
            <div className="flex flex-wrap gap-2">
              <Badge variant={mode === "demo" ? "fix" : "outline"}>
                <button type="button" onClick={() => setMode("demo")}>
                  Demo
                </button>
              </Badge>
              <Badge variant={mode === "live" ? "fix" : "outline"}>
                <button type="button" onClick={() => setMode("live")}>
                  Live model
                </button>
              </Badge>
              <Badge variant={teamMode === "round_robin" ? "default" : "outline"}>
                <button type="button" onClick={() => setTeamMode("round_robin")}>
                  Round robin
                </button>
              </Badge>
              <Badge variant={teamMode === "selector" ? "default" : "outline"}>
                <button type="button" onClick={() => setTeamMode("selector")}>
                  Selector
                </button>
              </Badge>
            </div>
            <Button className="w-full" size="lg" onClick={() => void onRun()} disabled={busy || running} id="run-analysis">
              {running ? "Running" : "Run analysis"}
            </Button>
            {error && status === "idle" && <p className="text-xs text-red-800">{error}</p>}
          </CardContent>
        </Card>

        <Conversation messages={messages} running={running} />

        <AnswerPanel
          runId={runId}
          answer={answer}
          artifacts={artifacts}
          status={status}
          error={error}
          suggested={suggested}
          followUp={followUpText}
          onFollowUpChange={setFollowUpText}
          onApprove={() => void onApprove()}
          onFollow={() => void onFollow()}
          busy={busy}
        />
      </main>
    </div>
  )
}
