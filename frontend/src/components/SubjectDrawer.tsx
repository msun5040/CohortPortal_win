import { useEffect, useState } from 'react'
import type { FieldSpec, Views } from '../api/types'
import { SubjectReport } from '../pages/SubjectReport'
import { Close, Download } from './Icons'

interface Props {
  subjectId: string
  fields: FieldSpec[]
  views: Views | null
  onClose: () => void
}

/**
 * The patient report, in a side panel so the cohort stays on screen.
 *
 * Printing expands this panel to the full page and hides everything else --
 * see the @media print block in styles.css. That keeps one component serving
 * both the on-screen read and the PDF, rather than maintaining two layouts.
 */
export function SubjectDrawer({ subjectId, fields, views, onClose }: Props) {
  const [ready, setReady] = useState(false)

  useEffect(() => { setReady(false) }, [subjectId])

  useEffect(() => {
    const onKey = (e: KeyboardEvent) => { if (e.key === 'Escape') onClose() }
    document.addEventListener('keydown', onKey)
    return () => document.removeEventListener('keydown', onKey)
  }, [onClose])

  return (
    <>
      <div className="scrim no-print" onClick={onClose} />
      <div className="drawer drawer-wide" role="dialog" aria-modal="true"
        aria-label={`Report for subject ${subjectId}`}>
        <div className="drawer-head no-print">
          <div style={{ flex: 1, minWidth: 0 }}>
            <div className="eyebrow">Patient report</div>
            <div className="display mono" style={{ fontSize: 21 }}>{subjectId}</div>
          </div>
          <button className="btn btn-primary btn-sm" disabled={!ready}
            onClick={() => window.print()}>
            <Download /> Export PDF
          </button>
          <button className="btn btn-ghost btn-sm" onClick={onClose} aria-label="Close">
            <Close />
          </button>
        </div>

        <div className="drawer-body">
          <SubjectReport
            subjectId={subjectId}
            fields={fields}
            views={views}
            onLoaded={(s) => setReady(Boolean(s))}
          />
        </div>
      </div>
    </>
  )
}
