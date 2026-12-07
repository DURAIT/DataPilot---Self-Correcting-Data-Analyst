import { useEffect, useRef, useState } from "react"
import { Badge } from "@/components/ui/badge"
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card"
import { ScrollArea } from "@/components/ui/scroll-area"
import type { ChatMessage } from "@/lib/api"
import { cn } from "@/lib/utils"

const TONE: Record<string, string> = {
  Planner: "bg-leaf-700",
  Coder: "bg-[#1d4e89]",
  Executor: "bg-[#8a5a2b]",
  Reviewer: "bg-leaf-600",
  Selector: "bg-[#4d5d45]",
  UserProxy: "bg-leaf-900",
}

type Props = {
  messages: ChatMessage[]
  running: boolean
}

export function Conversation({ messages, running }: Props) {
  const endRef = useRef<HTMLDivElement>(null)
  useEffect(() => {
    endRef.current?.scrollIntoView({ block: "end" })
  }, [messages.length, running])

  return (
    <Card className="flex min-h-0 flex-col" id="conversation">
      <CardHeader className="flex-row items-center justify-between">
        <CardTitle>Agent conversation</CardTitle>
        <span className="text-xs text-muted-foreground">{running ? "Live" : "Transcript"}</span>
      </CardHeader>
      <CardContent className="min-h-0 flex-1 pt-0">
        <ScrollArea className="h-[calc(100vh-16.5rem)] pr-3">
          {messages.length === 0 ? (
            <p className="py-10 text-center text-sm text-muted-foreground">
              The planner, coder, executor, and reviewer will show their work here, including the error and the fix.
            </p>
          ) : (
            <ol className="space-y-3">
              {messages.map((message) => (
                <li key={message.seq} data-kind={message.kind} data-agent={message.agent}>
                  <MessageCard message={message} />
                </li>
              ))}
              {running && <li className="text-xs text-leaf-700">Working in the sandbox…</li>}
              <div ref={endRef} />
            </ol>
          )}
        </ScrollArea>
      </CardContent>
    </Card>
  )
}

function MessageCard({ message }: { message: ChatMessage }) {
  const tone = TONE[message.agent] ?? "bg-leaf-800"
  const error = message.kind === "error"
  const fix = message.kind === "fix"
  return (
    <article
      className={cn(
        "rounded-lg border bg-white/80 p-3",
        error && "border-red-300 bg-red-50/70",
        fix && "border-emerald-300 bg-emerald-50/60",
      )}
    >
      <header className="mb-2 flex items-center gap-2">
        <span className={cn("grid h-7 w-7 place-items-center rounded-full text-xs font-semibold text-white", tone)}>
          {message.agent.slice(0, 1)}
        </span>
        <span className="text-sm font-semibold">{message.agent}</span>
        <Badge variant={error ? "error" : fix ? "fix" : "default"}>{error ? "ERROR" : fix ? "Fixed" : message.stage}</Badge>
      </header>
      <RichText content={readableOutput(message.content)} />
    </article>
  )
}

function readableOutput(content: string): string {
  if (!content.includes("=== DATAPILOT_RESULT ===")) return content
  const kept = content
    .split("\n")
    .filter((line) => line.startsWith("ANSWER:") || line.startsWith("CAUSE:") || line.startsWith("Saved "))
  if (kept.length === 0) return content
  return kept.join("\n")
}

function RichText({ content }: { content: string }) {
  const parts = content.split("```")
  return (
    <div className="space-y-2 text-sm leading-relaxed">
      {parts.map((part, index) => {
        if (index % 2 === 0) {
          const text = part.trim()
          if (!text) return null
          return (
            <p key={index} className="whitespace-pre-wrap">
              {text}
            </p>
          )
        }
        const newline = part.indexOf("\n")
        const code = newline === -1 ? part : part.slice(newline + 1)
        return <CodeBlock key={index} code={code.replace(/\n$/, "")} />
      })}
    </div>
  )
}

function CodeBlock({ code }: { code: string }) {
  const lines = code.split("\n")
  const long = lines.length > 12
  const [open, setOpen] = useState(!long)
  const shown = open ? lines : lines.slice(0, 8)
  return (
    <div className="overflow-hidden rounded-md bg-[#10241c] text-[#d8f3dc]">
      <pre className="overflow-x-auto px-3 py-2 text-xs leading-relaxed">
        <code>{shown.join("\n")}</code>
      </pre>
      {long && (
        <button
          type="button"
          className="w-full border-t border-white/10 px-3 py-1 text-left text-[11px] text-leaf-200 hover:bg-white/5"
          onClick={() => setOpen((value) => !value)}
        >
          {open ? "Hide the full script" : `Show all ${lines.length} lines`}
        </button>
      )}
    </div>
  )
}
