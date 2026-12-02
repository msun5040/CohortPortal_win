import { useState } from 'react'
import { api } from '../api/client'
import type { CohortQuery } from '../api/types'
import { Modal } from './Modal'

interface Props {
  query: CohortQuery
  count: number
  onClose: () => void
  onSaved: () => void
}

export function SaveCohortModal({ query, count, onClose, onSaved }: Props) {
  const [name, setName] = useState('')
  const [description, setDescription] = useState('')
  const [error, setError] = useState<string | null>(null)
  const [saving, setSaving] = useState(false)

  const submit = async () => {
    if (!name.trim()) {
      setError('Give the cohort a name so you can find it later.')
      return
    }
    setSaving(true)
    setError(null)
    try {
      await api.saveCohort({ name: name.trim(), description: description.trim(), query })
      onSaved()
      onClose()
    } catch (e) {
      setError(e instanceof Error ? e.message : 'Could not save the cohort.')
      setSaving(false)
    }
  }

  return (
    <Modal
      title="Save cohort"
      onClose={onClose}
      footer={
        <>
          <button className="btn" onClick={onClose}>Cancel</button>
          <button className="btn btn-primary" onClick={submit} disabled={saving}>
            {saving && <span className="spinner" />}
            Save cohort
          </button>
        </>
      }
    >
      <p className="muted" style={{ marginTop: 0, fontSize: 13 }}>
        Saves the current filters, not the {count.toLocaleString()} subjects they
        match today. Reopening it re-runs the query, so the cohort tracks the data.
      </p>

      <div className="field">
        <label htmlFor="cohort-name">Name</label>
        <input
          id="cohort-name"
          className="input"
          value={name}
          onChange={(e) => { setName(e.target.value); setError(null) }}
          onKeyDown={(e) => { if (e.key === 'Enter') submit() }}
          placeholder="Recurrent IDH-wildtype GBM with slides"
        />
        {error && <div className="field-error">{error}</div>}
      </div>

      <div className="field">
        <label htmlFor="cohort-note">Note <span className="dim">(optional)</span></label>
        <textarea
          id="cohort-note"
          className="input"
          rows={3}
          value={description}
          onChange={(e) => setDescription(e.target.value)}
          placeholder="What this cohort is for."
        />
      </div>
    </Modal>
  )
}
