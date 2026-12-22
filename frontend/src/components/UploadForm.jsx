
import { useRef, useState } from 'react'
import { uploadDocument } from '../services/api'
import '../styles/upload-form.css'

const CATEGORIES = [
  { value: 'resume', label: 'Resume' },
  { value: 'job_description', label: 'Job Description' },
  { value: 'technical_document', label: 'Technical Document' },
  { value: 'project_documentation', label: 'Project Documentation' },
  { value: 'other', label: 'Other' },
]

function UploadForm({ onUploadComplete }) {
  const fileInputRef = useRef(null)

  const [files, setFiles] = useState([])
  const [uploading, setUploading] = useState(false)

  const handleFileSelection = (event) => {
    const selectedFiles = Array.from(event.target.files || [])

    const validFiles = selectedFiles.filter((file) =>
      /\.(pdf|docx)$/i.test(file.name)
    )

    const newFiles = validFiles.map((file) => ({
      id: crypto.randomUUID(),
      file,
      category: 'resume',
      status: 'pending',
      message: '',
    }))

    setFiles((previous) => [...previous, ...newFiles])

    event.target.value = ''
  }

  const updateFile = (id, updates) => {
    setFiles((previous) =>
      previous.map((item) =>
        item.id === id ? { ...item, ...updates } : item
      )
    )
  }

  const removeFile = (id) => {
    setFiles((previous) =>
      previous.filter((item) => item.id !== id)
    )
  }

  const handleUpload = async () => {
    setUploading(true)

    const pendingFiles = files.filter(
      (item) => item.status === 'pending' || item.status === 'error'
    )

    for (const item of pendingFiles) {
      updateFile(item.id, {
        status: 'uploading',
        message: 'Uploading...',
      })

      try {
        const result = await uploadDocument(
          item.file,
          item.category
        )

        updateFile(item.id, {
          status: 'success',
          message: `${result.num_chunks} chunks indexed`,
        })

        onUploadComplete?.(result)

      } catch (error) {
        updateFile(item.id, {
          status: 'error',
          message: error.message || 'Upload failed.',
        })
      }
    }

    setUploading(false)
  }

  const pendingCount = files.filter(
    (item) => item.status === 'pending' || item.status === 'error'
  ).length

  return (
    <section className="upload-panel">

      <div className="upload-panel-header">
        <div>
          <h2>Add documents</h2>
          <p>Upload files to make them searchable with AI.</p>
        </div>

        <span className="upload-file-count">
          {files.length} {files.length === 1 ? 'file' : 'files'}
        </span>
      </div>

      <input
        ref={fileInputRef}
        type="file"
        accept=".pdf,.docx"
        multiple
        hidden
        onChange={handleFileSelection}
      />

      <button
        type="button"
        className="file-picker-button"
        onClick={() => fileInputRef.current?.click()}
        disabled={uploading}
      >
        <span className="file-picker-icon">＋</span>
        <span>
          <strong>Choose documents</strong>
          <small>PDF and DOCX files supported</small>
        </span>
      </button>

      {files.length > 0 && (
        <div className="upload-file-list">

          {files.map((item) => (
            <div className="upload-file-item" key={item.id}>

              <div className="upload-file-info">
                <span className="document-icon">▤</span>

                <div className="upload-file-details">
                  <strong>{item.file.name}</strong>

                  <small>
                    {(item.file.size / (1024 * 1024)).toFixed(2)} MB
                    {' · '}
                    {item.status === 'success'
                      ? 'Uploaded'
                      : item.status === 'uploading'
                        ? 'Uploading'
                        : item.status === 'error'
                          ? 'Failed'
                          : 'Ready'}
                  </small>
                </div>
              </div>

              <div className="upload-file-actions">

                <select
                  value={item.category}
                  disabled={uploading || item.status === 'success'}
                  onChange={(event) =>
                    updateFile(item.id, {
                      category: event.target.value,
                    })
                  }
                  aria-label={`Category for ${item.file.name}`}
                >
                  {CATEGORIES.map((category) => (
                    <option
                      key={category.value}
                      value={category.value}
                    >
                      {category.label}
                    </option>
                  ))}
                </select>

                {item.status !== 'success' && (
                  <button
                    type="button"
                    className="remove-file-button"
                    onClick={() => removeFile(item.id)}
                    disabled={uploading}
                    aria-label={`Remove ${item.file.name}`}
                  >
                    ×
                  </button>
                )}

              </div>

              {item.message && (
                <p className={`upload-status ${item.status}`}>
                  {item.message}
                </p>
              )}

            </div>
          ))}

          <button
            type="button"
            className="upload-submit-button"
            onClick={handleUpload}
            disabled={uploading || pendingCount === 0}
          >
            {uploading
              ? 'Uploading documents...'
              : `Upload ${pendingCount} document${pendingCount !== 1 ? 's' : ''}`}
          </button>

        </div>
      )}

    </section>
  )
}

export default UploadForm
