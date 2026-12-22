
import { useState } from 'react'
import '../styles/chat.css'

function ChatComposer({
  onSend,
  disabled,
  category,
  onCategoryChange,
  onAttach,
}) {
  const [question, setQuestion] = useState('')

  const handleSubmit = (event) => {
    event.preventDefault()

    const trimmedQuestion = question.trim()

    if (!trimmedQuestion || disabled) return

    onSend(trimmedQuestion)
    setQuestion('')
  }

  return (
    <div className="composer-container">

      <form className="chat-composer" onSubmit={handleSubmit}>

        <textarea
          value={question}
          onChange={(event) => setQuestion(event.target.value)}
          onKeyDown={(event) => {
            if (event.key === 'Enter' && !event.shiftKey) {
              event.preventDefault()
              event.currentTarget.form.requestSubmit()
            }
          }}
          placeholder="Ask anything about your documents..."
          rows={2}
          disabled={disabled}
        />

        <div className="composer-toolbar">

          <div className="composer-actions">

            <button
              type="button"
              className="attach-button"
              onClick={onAttach}
              title="Attach documents"
              disabled={disabled}
            >
              <span>＋</span> Attach
            </button>

            <select
              value={category}
              onChange={(event) => onCategoryChange(event.target.value)}
              disabled={disabled}
              aria-label="Filter documents by category"
            >
              <option value="">All documents</option>
              <option value="resume">Resumes</option>
              <option value="job_description">Job Descriptions</option>
              <option value="technical_document">Technical Documents</option>
              <option value="project_documentation">Project Documentation</option>
              <option value="other">Other</option>
            </select>

          </div>

          <button
            type="submit"
            className="send-button"
            disabled={!question.trim() || disabled}
            title="Send message"
          >
            ↑
          </button>

        </div>

      </form>

      <p className="composer-disclaimer">
        AI-generated responses may contain inaccuracies. Verify important evidence.
      </p>

    </div>
  )
}

export default ChatComposer
