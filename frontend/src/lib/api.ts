/** Talks to the FastAPI backend. The dev server proxies `/api`. */

export const STAGES = ["Ask", "Plan", "Code", "Run", "Review", "Answer"] as const
export type StageName = (typeof STAGES)[number]

export type ChatMessage = {
  seq: number
  agent: string
  kind: string
  stage: string
  content: string
}

export type Artifact = {
  filename: string
  kind: string
}

export type DatasetInfo = {
  id: string
  filename: string
  kind: string
  row_count: number
  columns: string[]
  sheet_names: string[]
}

export type RunSnapshot = {
  id: string
  question: string
  status: string
  mode: string
  team_mode: string
  stage: string
  final_answer: string
  suggested_followup: string
  error: string
}

export type StreamHandler = (event: string, data: Record<string, unknown>) => void

const SAMPLE_QUESTION =
  "Which category had the biggest revenue drop in September vs August, and which region caused most of it?"

export { SAMPLE_QUESTION }

async function readError(response: Response): Promise<string> {
  try {
    const body = (await response.json()) as { detail?: string }
    return body.detail || response.statusText
  } catch {
    return response.statusText
  }
}

export async function uploadFile(file: File): Promise<DatasetInfo> {
  const form = new FormData()
  form.append("file", file)
  const response = await fetch("/api/datasets", { method: "POST", body: form })
  if (!response.ok) throw new Error(await readError(response))
  return response.json() as Promise<DatasetInfo>
}

export async function useSampleDataset(): Promise<DatasetInfo> {
  const response = await fetch("/api/datasets/sample", { method: "POST" })
  if (!response.ok) throw new Error(await readError(response))
  return response.json() as Promise<DatasetInfo>
}

export async function createRun(input: {
  datasetId: string
  question: string
  mode: string
  teamMode: string
}): Promise<{ id: string }> {
  const response = await fetch("/api/runs", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({
      dataset_id: input.datasetId,
      question: input.question,
      mode: input.mode,
      team_mode: input.teamMode,
    }),
  })
  if (!response.ok) throw new Error(await readError(response))
  return response.json() as Promise<{ id: string }>
}

export async function approveRun(runId: string): Promise<void> {
  const response = await fetch(`/api/runs/${runId}/approve`, { method: "POST" })
  if (!response.ok) throw new Error(await readError(response))
}

export async function followUp(runId: string, question: string): Promise<void> {
  const response = await fetch(`/api/runs/${runId}/follow-up`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ question }),
  })
  if (!response.ok) throw new Error(await readError(response))
}

/** Read the server-sent event stream until it sends `done`. */
export async function streamRun(runId: string, onEvent: StreamHandler, signal?: AbortSignal): Promise<void> {
  const response = await fetch(`/api/runs/${runId}/stream`, {
    headers: { Accept: "text/event-stream" },
    signal,
  })
  if (!response.ok || !response.body) throw new Error(await readError(response))
  const reader = response.body.getReader()
  const decoder = new TextDecoder()
  let buffer = ""
  while (true) {
    const chunk = await reader.read()
    if (chunk.done) break
    buffer += decoder.decode(chunk.value, { stream: true })
    const frames = buffer.split("\n\n")
    buffer = frames.pop() ?? ""
    for (const frame of frames) {
      let event = "message"
      let data = ""
      for (const line of frame.split("\n")) {
        if (line.startsWith("event:")) event = line.slice(6).trim()
        else if (line.startsWith("data:")) data += line.slice(5).trim()
      }
      if (!data) continue
      const parsed = JSON.parse(data) as Record<string, unknown>
      onEvent(event, parsed)
      if (event === "done") return
    }
  }
}

export function artifactUrl(runId: string, filename: string): string {
  return `/api/runs/${runId}/artifacts/${encodeURIComponent(filename)}`
}

export function reportUrl(runId: string): string {
  return `/api/runs/${runId}/report.pdf`
}
