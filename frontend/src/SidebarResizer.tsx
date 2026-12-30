import { useRef } from 'react'

export const sidebarMin = 300
export const sidebarMax = 560
export const sidebarLimit = () => Math.max(sidebarMin, Math.min(sidebarMax, Math.floor(window.innerWidth * .45)))
export const clampSidebar = (width: number) => Math.max(sidebarMin, Math.min(sidebarLimit(), Math.round(width)))

export function SidebarResizer({ width, change, commit }: {
  width: number; change: (width: number) => void; commit: (width: number) => void
}) {
  const drag = useRef<{ x: number; width: number; latest: number } | null>(null)
  return <div className="sidebarResizer" role="separator" aria-label="调整助手侧栏宽度"
    aria-orientation="vertical" aria-valuemin={sidebarMin} aria-valuemax={sidebarLimit()} aria-valuenow={clampSidebar(width)}
    tabIndex={0} title="拖动调整宽度，或使用左右方向键"
    onPointerDown={e => {
      if (e.button !== 0) return
      e.preventDefault()
      drag.current = { x: e.clientX, width: clampSidebar(width), latest: clampSidebar(width) }
      e.currentTarget.setPointerCapture(e.pointerId)
    }}
    onPointerMove={e => {
      if (!drag.current) return
      const next = clampSidebar(drag.current.width + drag.current.x - e.clientX)
      drag.current.latest = next
      change(next)
    }}
    onLostPointerCapture={() => {
      if (drag.current) commit(drag.current.latest)
      drag.current = null
    }}
    onKeyDown={e => {
      if (!['ArrowLeft', 'ArrowRight', 'Home', 'End'].includes(e.key)) return
      e.preventDefault()
      const next = e.key === 'Home' ? sidebarMin : e.key === 'End' ? sidebarLimit() :
        clampSidebar(width + (e.key === 'ArrowLeft' ? 20 : -20))
      change(next); commit(next)
    }} />
}
