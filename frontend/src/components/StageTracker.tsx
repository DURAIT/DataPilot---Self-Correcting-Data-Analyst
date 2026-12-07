import { STAGES, type StageName } from "@/lib/api"
import { cn } from "@/lib/utils"

const ORDER = STAGES

type Props = {
  stage: StageName
  status: string
}

export function StageTracker({ stage, status }: Props) {
  const active = Math.max(0, ORDER.indexOf(stage))
  const finished = status === "approved"
  return (
    <ol className="grid grid-cols-6 gap-2" aria-label="Analysis stages">
      {ORDER.map((name, index) => {
        const done = finished || index < active
        const current = !finished && index === active
        return (
          <li key={name} className="min-w-0">
            <div
              className={cn(
                "flex items-center gap-2 rounded-full border bg-card px-2 py-1.5 text-xs",
                done && "border-leaf-300 bg-leaf-50",
                current && "stage-live border-leaf-600",
              )}
            >
              <span
                className={cn(
                  "grid h-5 w-5 shrink-0 place-items-center rounded-full text-[10px] font-semibold",
                  done || current ? "bg-leaf-700 text-white" : "bg-leaf-100 text-leaf-800",
                )}
              >
                {done ? "✓" : index + 1}
              </span>
              <span className="truncate font-medium">{name}</span>
            </div>
          </li>
        )
      })}
    </ol>
  )
}
